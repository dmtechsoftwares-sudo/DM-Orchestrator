#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Executor DAG e Orquestrador Principal
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# "O executor é o coração do sistema. Ele pega o plano e transforma
#  em ação. Sem executor, plano é só papel."
#
# Implementa:
# - Executor DAG com paralelismo controlado
# - Orquestrador principal que integra todos os componentes
# - Loop de agente com raciocínio e ação (ReAct pattern)
# =============================================================================

import time
import json
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed, Future
from typing import Any, Dict, List, Optional, Callable, Tuple
from dataclasses import dataclass, field

import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent.parent.parent))

from dm_orchestrator.core.types import (
    Tarefa, StatusTarefa, PrioridadeTarefa,
    ResultadoExecucao, DefinicaoFerramenta,
    ConfiguracaoModelo, ConfiguracaoMCP,
    Mensagem, DependenciaCicloErro, TarefaTimeoutErro
)
from dm_orchestrator.memory.gerenciador_memoria import GerenciadorMemoria
from dm_orchestrator.planning.planejador import (
    DecompositorTarefas, Roteador, PlanoExecucao
)
from dm_orchestrator.tools.registro_ferramentas import (
    RegistroFerramentas, AdaptadorModelo
)
from dm_orchestrator.mcp.cliente_mcp import ClienteMCP


class ExecutorDAG:
    """
    Executor de tarefas organizadas em DAG (Directed Acyclic Graph).
    
    Executa tarefas respeitando dependências, com paralelismo
    controlado por camadas. Tarefas na mesma camada sem dependências
    mútuas são executadas em paralelo.
    
    "DAG Executor: o gerente de projetos perfeito.
     Sabe a ordem certa, paraleliza o que pode, e nunca perde o controle."
    """
    
    def __init__(self, max_workers: int = 10):
        self.max_workers = max_workers
        self._tarefas: Dict[str, Tarefa] = {}
        self._resultados: Dict[str, ResultadoExecucao] = {}
        self._handlers: Dict[str, Callable] = {}
        self._lock = threading.Lock()
        self._executor_pool: Optional[ThreadPoolExecutor] = None
    
    def executar_plano(self, plano: PlanoExecucao,
                       handler_tarefa: Callable[[Tarefa], ResultadoExecucao],
                       callback_progresso: Callable[[str, float], None] = None
                       ) -> Dict[str, ResultadoExecucao]:
        """
        Executa um plano de execução completo.
        
        Processa camada por camada:
        1. Para cada camada, executa todas as tarefas em paralelo
        2. Aguarda conclusão de todas as tarefas da camada
        3. Propaga resultados para a próxima camada
        4. Repete até concluir todas as camadas
        
        "Executar plano: transformar teoria em prática.
         Camada por camada, tarefa por tarefa, até o fim."
        """
        # Registrar todas as tarefas
        for tarefa in plano.sub_tarefas:
            self._tarefas[tarefa.id] = tarefa
        
        total_tarefas = len(plano.sub_tarefas)
        tarefas_concluidas = 0
        
        self._executor_pool = ThreadPoolExecutor(max_workers=self.max_workers)
        
        try:
            for idx_camada, camada in enumerate(plano.ordem_execucao):
                # Executar todas as tarefas desta camada em paralelo
                futures: Dict[Future, str] = {}
                
                for tarefa_id in camada:
                    if tarefa_id not in self._tarefas:
                        continue
                    
                    tarefa = self._tarefas[tarefa_id]
                    tarefa.status = StatusTarefa.EXECUTANDO
                    tarefa.iniciado_em = time.time()
                    
                    # Injetar resultados das dependências no contexto
                    self._injetar_contexto_dependencias(tarefa)
                    
                    future = self._executor_pool.submit(
                        self._executar_com_timeout, handler_tarefa, tarefa
                    )
                    futures[future] = tarefa_id
                
                # Aguardar conclusão de todas as tarefas da camada
                for future in as_completed(futures):
                    tarefa_id = futures[future]
                    tarefa = self._tarefas[tarefa_id]
                    
                    try:
                        resultado = future.result()
                        
                        with self._lock:
                            self._resultados[tarefa_id] = resultado
                        
                        if resultado.sucesso:
                            tarefa.status = StatusTarefa.CONCLUIDA
                            tarefa.saida = resultado.dados
                        else:
                            tarefa.status = StatusTarefa.FALHA
                            tarefa.erro = resultado.erro
                        
                    except Exception as e:
                        tarefa.status = StatusTarefa.FALHA
                        tarefa.erro = str(e)
                        
                        with self._lock:
                            self._resultados[tarefa_id] = ResultadoExecucao(
                                sucesso=False, erro=str(e)
                            )
                    
                    tarefa.concluido_em = time.time()
                    tarefas_concluidas += 1
                    
                    # Callback de progresso
                    if callback_progresso:
                        progresso = tarefas_concluidas / total_tarefas
                        callback_progresso(tarefa_id, progresso)
        
        finally:
            self._executor_pool.shutdown(wait=False)
        
        return self._resultados.copy()
    
    def _executar_com_timeout(self, handler: Callable,
                               tarefa: Tarefa) -> ResultadoExecucao:
        """Executa tarefa com controle de timeout."""
        inicio = time.time()
        
        try:
            resultado = handler(tarefa)
            return resultado
            
        except Exception as e:
            tempo = time.time() - inicio
            if tempo >= tarefa.timeout_segundos:
                return ResultadoExecucao(
                    sucesso=False,
                    erro=f"Timeout após {tempo:.1f}s",
                    tempo_execucao=tempo
                )
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Erro na execução: {str(e)}",
                tempo_execucao=tempo
            )
    
    def _injetar_contexto_dependencias(self, tarefa: Tarefa) -> None:
        """Injeta resultados das dependências no contexto da tarefa."""
        for dep_id in tarefa.dependencias:
            if dep_id in self._resultados:
                resultado_dep = self._resultados[dep_id]
                tarefa.contexto[f"resultado_{dep_id}"] = {
                    "sucesso": resultado_dep.sucesso,
                    "dados": resultado_dep.dados,
                    "erro": resultado_dep.erro
                }


class Orquestrador:
    """
    Orquestrador principal do DM-Orchestrator.
    
    Integra todos os componentes:
    - Planejador (decomposição de tarefas)
    - Roteador (seleção de agentes)
    - Executor DAG (execução paralela)
    - Registro de ferramentas
    - Clientes MCP
    - Adaptadores de modelos
    - Gerenciador de memória
    
    Implementa o loop ReAct (Reasoning + Acting):
    1. Recebe tarefa
    2. Planeja (decomposição)
    3. Para cada sub-tarefa: Pensa → Age → Observa
    4. Agrega resultados
    5. Retorna resposta final
    
    "O orquestrador é o maestro. Não toca nenhum instrumento,
     mas sem ele, a orquestra é só barulho.
     Ele sabe quando cada um deve entrar, e quando deve parar."
    """
    
    def __init__(self, config: Dict[str, Any] = None):
        """
        Inicializa o orquestrador com todos os componentes.
        
        "Inicializar: montar a orquestra. Cada músico no seu lugar,
         cada instrumento afinado, tudo pronto pra tocar."
        """
        config = config or {}
        
        # Componentes principais
        self.memoria = GerenciadorMemoria(
            diretorio_dados=config.get("diretorio_dados", "./dm_orch_data")
        )
        self.planejador = DecompositorTarefas()
        self.roteador = Roteador()
        self.registro = RegistroFerramentas()
        self.executor = ExecutorDAG(
            max_workers=config.get("max_workers", 10)
        )
        
        # Clientes MCP
        self._clientes_mcp: Dict[str, ClienteMCP] = {}
        
        # Modelo padrão
        self.modelo = AdaptadorModelo(
            nome=config.get("modelo", "gpt-4.1-mini"),
            temperatura=config.get("temperatura", 0.7)
        )
        
        # Agentes registrados e seus handlers
        self._agentes: Dict[str, Callable] = {}
        
        # Configuração
        self._config = config
        
        # Registrar ferramentas built-in
        self._registrar_ferramentas_builtin()
        
        # Registrar agente padrão
        self.roteador.registrar_agente(
            "agente_geral",
            capacidades=["texto", "codigo", "analise", "pesquisa"],
            max_concorrencia=5
        )
    
    def _registrar_ferramentas_builtin(self) -> None:
        """
        Registra ferramentas built-in do sistema.
        
        "Built-in: as ferramentas que vêm de fábrica.
         O básico que todo orquestrador precisa."
        """
        from dm_orchestrator.core.types import TipoFerramenta
        
        # Ferramenta: executar shell
        self.registro.registrar(
            nome="executar_shell",
            descricao="Executa um comando no terminal do sistema",
            handler=lambda comando, timeout=30: self.registro._executar_shell(
                {"comando": comando, "timeout": timeout}
            ),
            tipo=TipoFerramenta.SHELL,
            parametros={
                "comando": {"type": "string", "description": "Comando a executar"},
                "timeout": {"type": "integer", "description": "Timeout em segundos"}
            }
        )
        
        # Ferramenta: ler arquivo
        def ler_arquivo(caminho: str) -> str:
            """Lê o conteúdo de um arquivo."""
            try:
                with open(caminho, 'r', encoding='utf-8') as f:
                    return f.read()
            except Exception as e:
                return f"Erro ao ler arquivo: {e}"
        
        self.registro.registrar(
            nome="ler_arquivo",
            descricao="Lê o conteúdo de um arquivo do sistema",
            handler=ler_arquivo,
            parametros={
                "caminho": {"type": "string", "description": "Caminho do arquivo"}
            }
        )
        
        # Ferramenta: escrever arquivo
        def escrever_arquivo(caminho: str, conteudo: str) -> str:
            """Escreve conteúdo em um arquivo."""
            try:
                from pathlib import Path
                Path(caminho).parent.mkdir(parents=True, exist_ok=True)
                with open(caminho, 'w', encoding='utf-8') as f:
                    f.write(conteudo)
                return f"Arquivo escrito: {caminho}"
            except Exception as e:
                return f"Erro ao escrever: {e}"
        
        self.registro.registrar(
            nome="escrever_arquivo",
            descricao="Escreve conteúdo em um arquivo",
            handler=escrever_arquivo,
            parametros={
                "caminho": {"type": "string", "description": "Caminho do arquivo"},
                "conteudo": {"type": "string", "description": "Conteúdo a escrever"}
            }
        )
        
        # Ferramenta: consultar modelo
        def consultar_modelo(prompt: str, sistema: str = None) -> str:
            """Consulta o modelo de linguagem."""
            return self.modelo.completar_simples(prompt, sistema)
        
        self.registro.registrar(
            nome="consultar_modelo",
            descricao="Consulta o modelo de linguagem para raciocínio",
            handler=consultar_modelo,
            parametros={
                "prompt": {"type": "string", "description": "Prompt para o modelo"},
                "sistema": {"type": "string", "description": "Instrução de sistema"}
            }
        )
    
    def conectar_mcp(self, nome: str, config: ConfiguracaoMCP) -> bool:
        """
        Conecta a um servidor MCP e registra suas ferramentas.
        
        "Conectar MCP: estender os braços do orquestrador.
         Cada servidor MCP é um novo conjunto de habilidades."
        """
        from dm_orchestrator.mcp.cliente_mcp import (
            TransporteSTDIO, TransporteHTTP
        )
        
        # Criar transporte
        if config.comando:
            transporte = TransporteSTDIO(
                comando=config.comando,
                args=config.args,
                env=config.env,
                timeout=config.timeout
            )
        elif config.url:
            transporte = TransporteHTTP(
                url=config.url,
                headers=config.headers,
                timeout=config.timeout
            )
        else:
            return False
        
        # Criar e inicializar cliente
        cliente = ClienteMCP(nome=nome, transporte=transporte)
        
        if not cliente.inicializar():
            return False
        
        self._clientes_mcp[nome] = cliente
        
        # Registrar ferramentas do servidor MCP no registro central
        ferramentas = cliente.listar_ferramentas()
        for f in ferramentas:
            from dm_orchestrator.core.types import TipoFerramenta
            self.registro.registrar(
                nome=f"mcp:{nome}:{f.nome}",
                descricao=f"[MCP:{nome}] {f.descricao}",
                handler=lambda args, _n=nome, _f=f.nome: (
                    self._clientes_mcp[_n].chamar_ferramenta(_f, args)
                ),
                tipo=TipoFerramenta.MCP,
                parametros=f.schema_entrada.get("properties", {}),
                metadata={"mcp_server": nome, "mcp_tool": f.nome}
            )
        
        return True
    
    def executar(self, descricao: str,
                 contexto: Dict[str, Any] = None,
                 modo: str = "auto") -> ResultadoExecucao:
        """
        Executa uma tarefa descrita em linguagem natural.
        
        Modos:
        - "auto": decide automaticamente se decompor ou executar direto
        - "direto": executa sem decomposição
        - "planejado": sempre decompõe em sub-tarefas
        
        "Executar: o método principal. Recebe uma descrição,
         e faz acontecer. Simples por fora, complexo por dentro."
        """
        inicio = time.time()
        
        # Criar tarefa
        tarefa = Tarefa(
            descricao=descricao,
            contexto=contexto or {}
        )
        
        # Registrar na memória
        self.memoria.curto_prazo.adicionar(
            f"Nova tarefa: {descricao}", tipo="tarefa", origem="usuario"
        )
        
        try:
            if modo == "direto":
                resultado = self._executar_direto(tarefa)
            elif modo == "planejado":
                resultado = self._executar_planejado(tarefa)
            else:
                # Auto: decidir baseado na complexidade
                if self._tarefa_e_complexa(descricao):
                    resultado = self._executar_planejado(tarefa)
                else:
                    resultado = self._executar_direto(tarefa)
            
            tempo_total = time.time() - inicio
            resultado.tempo_execucao = tempo_total
            
            # Registrar na memória episódica
            self.memoria.episodica.registrar(
                tarefa_id=tarefa.id,
                descricao=descricao,
                agente=resultado.agente or "orquestrador",
                ferramentas=[resultado.ferramenta] if resultado.ferramenta else [],
                sucesso=resultado.sucesso,
                resultado=resultado.dados,
                duracao=tempo_total,
                erro=resultado.erro
            )
            
            # Salvar memória
            self.memoria.salvar_tudo()
            
            return resultado
            
        except Exception as e:
            tempo_total = time.time() - inicio
            
            self.memoria.episodica.registrar(
                tarefa_id=tarefa.id,
                descricao=descricao,
                agente="orquestrador",
                ferramentas=[],
                sucesso=False,
                erro=str(e),
                duracao=tempo_total
            )
            
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Erro no orquestrador: {str(e)}",
                tempo_execucao=tempo_total,
                agente="orquestrador"
            )
    
    def _tarefa_e_complexa(self, descricao: str) -> bool:
        """
        Heurística para decidir se uma tarefa precisa de decomposição.
        
        "Decidir complexidade: se tem muitas etapas, é complexa.
         Se é uma coisa só, é simples. Não precisa de PhD pra isso."
        """
        indicadores_complexidade = [
            "e depois", "em seguida", "primeiro", "por fim",
            "etapa", "passo", "1.", "2.", "3.",
            "pesquisar e", "analisar e", "criar e",
            "múltiplos", "vários", "diversos"
        ]
        
        descricao_lower = descricao.lower()
        score = sum(1 for ind in indicadores_complexidade
                    if ind in descricao_lower)
        
        # Também considerar tamanho da descrição
        if len(descricao) > 200:
            score += 1
        
        return score >= 2
    
    def _executar_direto(self, tarefa: Tarefa) -> ResultadoExecucao:
        """
        Executa tarefa diretamente usando o loop ReAct.
        
        ReAct: Reasoning + Acting
        1. Pensar: o que preciso fazer?
        2. Agir: usar uma ferramenta
        3. Observar: ver o resultado
        4. Repetir até concluir
        """
        # Montar contexto
        contexto_memoria = self.memoria.contexto_completo(tarefa.descricao)
        ferramentas_disponiveis = self.registro.schema_para_llm()
        
        # Prompt do sistema
        sistema = self._montar_prompt_sistema(contexto_memoria)
        
        mensagens = [
            {"role": "system", "content": sistema},
            {"role": "user", "content": tarefa.descricao}
        ]
        
        # Loop ReAct (máximo 10 iterações)
        max_iteracoes = 10
        resultado_final = None
        
        for iteracao in range(max_iteracoes):
            # Chamar modelo com ferramentas
            resposta = self.modelo.completar(
                mensagens, ferramentas=ferramentas_disponiveis
            )
            
            if "erro" in resposta and resposta.get("finish_reason") == "error":
                return ResultadoExecucao(
                    sucesso=False,
                    erro=resposta["erro"],
                    agente="orquestrador"
                )
            
            # Se o modelo quer usar ferramentas
            if "tool_calls" in resposta:
                # Adicionar resposta do assistente
                mensagens.append({
                    "role": "assistant",
                    "content": resposta.get("conteudo", ""),
                    "tool_calls": [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {
                                "name": tc["nome"],
                                "arguments": json.dumps(tc["argumentos"])
                            }
                        }
                        for tc in resposta["tool_calls"]
                    ]
                })
                
                # Executar cada ferramenta
                for tc in resposta["tool_calls"]:
                    resultado_tool = self.registro.executar(
                        tc["nome"], tc["argumentos"]
                    )
                    
                    # Adicionar resultado como mensagem de tool
                    mensagens.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(
                            resultado_tool.dados if resultado_tool.sucesso
                            else {"erro": resultado_tool.erro},
                            ensure_ascii=False, default=str
                        )
                    })
                    
                    self.memoria.curto_prazo.adicionar(
                        f"Ferramenta {tc['nome']}: {'sucesso' if resultado_tool.sucesso else 'falha'}",
                        tipo="ferramenta", origem="executor"
                    )
            
            else:
                # Modelo retornou resposta final (sem tool calls)
                resultado_final = resposta.get("conteudo", "")
                break
        
        if resultado_final is None:
            resultado_final = "Limite de iterações atingido"
        
        return ResultadoExecucao(
            sucesso=True,
            dados=resultado_final,
            agente="orquestrador",
            metadata={"iteracoes": iteracao + 1}
        )
    
    def _executar_planejado(self, tarefa: Tarefa) -> ResultadoExecucao:
        """
        Executa tarefa com decomposição e execução DAG.
        
        "Planejado: quando a tarefa é grande demais pra um agente só.
         Divide, conquista, e junta os pedaços."
        """
        # Decompor tarefa
        plano = self.planejador.decompor(tarefa)
        
        self.memoria.curto_prazo.adicionar(
            f"Plano criado: {plano.total_sub_tarefas} sub-tarefas, "
            f"{plano.profundidade} camadas",
            tipo="planejamento", origem="planejador"
        )
        
        # Executar plano via DAG
        resultados = self.executor.executar_plano(
            plano,
            handler_tarefa=lambda t: self._executar_direto(t),
            callback_progresso=self._callback_progresso
        )
        
        # Agregar resultados
        return self._agregar_resultados(plano, resultados)
    
    def _agregar_resultados(self, plano: PlanoExecucao,
                            resultados: Dict[str, ResultadoExecucao]
                            ) -> ResultadoExecucao:
        """
        Agrega resultados de múltiplas sub-tarefas em um resultado final.
        
        "Agregar: juntar os pedaços num todo coerente.
         A soma é maior que as partes (se tudo der certo)."
        """
        sucessos = sum(1 for r in resultados.values() if r.sucesso)
        total = len(resultados)
        
        dados_agregados = {
            "sub_tarefas": total,
            "sucessos": sucessos,
            "falhas": total - sucessos,
            "resultados": {}
        }
        
        for tarefa_id, resultado in resultados.items():
            tarefa = self.executor._tarefas.get(tarefa_id)
            dados_agregados["resultados"][tarefa_id] = {
                "descricao": tarefa.descricao if tarefa else "?",
                "sucesso": resultado.sucesso,
                "dados": resultado.dados,
                "erro": resultado.erro,
                "tempo": resultado.tempo_execucao
            }
        
        return ResultadoExecucao(
            sucesso=sucessos == total,
            dados=dados_agregados,
            agente="orquestrador",
            metadata={
                "estrategia": plano.estrategia,
                "camadas": plano.profundidade,
                "taxa_sucesso": sucessos / total if total > 0 else 0
            }
        )
    
    def _montar_prompt_sistema(self, contexto: Dict) -> str:
        """Monta o prompt de sistema para o modelo."""
        ferramentas_lista = "\n".join(
            f"- {f.nome}: {f.descricao}"
            for f in self.registro.listar()
        )
        
        prompt = f"""Você é o DM-Orchestrator, um sistema de orquestração de IA
desenvolvido por Eduardo Muniz Alves na DM Technology.

Sua função é executar tarefas usando as ferramentas disponíveis.
Pense passo a passo, use as ferramentas quando necessário,
e forneça uma resposta completa ao final.

Ferramentas disponíveis:
{ferramentas_lista}

Taxa de sucesso histórica: {contexto.get('taxa_sucesso_geral', 0):.0%}
"""
        
        # Adicionar episódios similares se houver
        episodios = contexto.get("episodios_similares", [])
        if episodios:
            prompt += "\nExperiências anteriores similares:\n"
            for ep in episodios[:3]:
                status = "sucesso" if ep["sucesso"] else "falha"
                prompt += f"- {ep['descricao'][:100]} → {status}\n"
        
        return prompt
    
    def _callback_progresso(self, tarefa_id: str, progresso: float) -> None:
        """Callback de progresso da execução."""
        self.memoria.curto_prazo.adicionar(
            f"Progresso: {progresso:.0%} (tarefa {tarefa_id[:8]})",
            tipo="progresso", origem="executor"
        )
    
    def status(self) -> Dict[str, Any]:
        """Retorna status completo do orquestrador."""
        return {
            "versao": "1.0.0",
            "memoria": self.memoria.estatisticas(),
            "agentes": self.roteador.status_agentes(),
            "ferramentas": len(self.registro.listar()),
            "mcp_servers": {
                nome: cliente.info()
                for nome, cliente in self._clientes_mcp.items()
            },
            "estatisticas_ferramentas": self.registro.estatisticas()
        }
    
    def encerrar(self) -> None:
        """Encerra todos os componentes."""
        for cliente in self._clientes_mcp.values():
            cliente.encerrar()
        self.memoria.salvar_tudo()
