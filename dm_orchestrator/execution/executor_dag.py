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
from concurrent.futures import ThreadPoolExecutor, as_completed, Future, wait, FIRST_COMPLETED
from typing import Any, Dict, List, Optional, Callable, Tuple
from dataclasses import dataclass, field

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
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

# Imports opcionais dos novos componentes (evitam circular imports ao usar lazy)
def _get_planejador_llm():
    from dm_orchestrator.planning.planejador_llm import PlanejadorLLM
    return PlanejadorLLM

def _get_loop_reflexao():
    from dm_orchestrator.execution.reflexao import LoopAutoReflexao
    return LoopAutoReflexao


class ExecutorDAG:
    """
    Executor de tarefas organizadas em DAG (Directed Acyclic Graph).

    Executa tarefas respeitando dependências, com paralelismo
    controlado por camadas. Tarefas na mesma camada são executadas
    em paralelo via um ThreadPoolExecutor persistente.

    Timeout real: cada tarefa é submetida com prazo; se exceder,
    o Future é cancelado (se ainda não iniciado) e o resultado
    é marcado como TarefaTimeoutErro.
    """

    def __init__(self, max_workers: int = 10):
        self.max_workers = max_workers
        self._tarefas: Dict[str, Tarefa] = {}
        self._resultados: Dict[str, ResultadoExecucao] = {}
        self._lock = threading.Lock()
        # Pool persistente — criado uma vez, reutilizado entre execuções
        self._executor_pool = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="dm_dag_worker",
        )

    def executar_plano(self, plano: PlanoExecucao,
                       handler_tarefa: Callable[[Tarefa], ResultadoExecucao],
                       callback_progresso: Callable[[str, float], None] = None
                       ) -> Dict[str, ResultadoExecucao]:
        """
        Executa um plano de execução completo, camada por camada.

        Cada camada é executada em paralelo. O timeout por tarefa é
        aplicado via `Future.result(timeout=...)`, garantindo que tarefas
        travadas não bloqueiem o executor indefinidamente.
        """
        for tarefa in plano.sub_tarefas:
            self._tarefas[tarefa.id] = tarefa

        total_tarefas = len(plano.sub_tarefas)
        tarefas_concluidas = 0

        log.info(
            "Iniciando execução do plano: %d sub-tarefas, %d camadas",
            total_tarefas, plano.profundidade,
        )

        for idx_camada, camada in enumerate(plano.ordem_execucao):
            futures: Dict[Future, str] = {}

            for tarefa_id in camada:
                if tarefa_id not in self._tarefas:
                    continue

                tarefa = self._tarefas[tarefa_id]
                tarefa.status = StatusTarefa.EXECUTANDO
                tarefa.iniciado_em = time.time()

                self._injetar_contexto_dependencias(tarefa)

                future = self._executor_pool.submit(handler_tarefa, tarefa)
                futures[future] = tarefa_id
                log.debug("Tarefa '%s' submetida (camada %d)", tarefa_id[:8], idx_camada)

            # Aguardar cada future com timeout real
            for future, tarefa_id in futures.items():
                tarefa = self._tarefas[tarefa_id]
                try:
                    resultado = future.result(timeout=tarefa.timeout_segundos)

                    with self._lock:
                        self._resultados[tarefa_id] = resultado

                    if resultado.sucesso:
                        tarefa.status = StatusTarefa.CONCLUIDA
                        tarefa.saida = resultado.dados
                    else:
                        tarefa.status = StatusTarefa.FALHA
                        tarefa.erro = resultado.erro
                        log.warning("Tarefa '%s' falhou: %s", tarefa_id[:8], resultado.erro)

                except TimeoutError:
                    future.cancel()
                    tarefa.status = StatusTarefa.TIMEOUT
                    tarefa.erro = f"Timeout após {tarefa.timeout_segundos}s"
                    log.error("Tarefa '%s' excedeu timeout de %.1fs",
                              tarefa_id[:8], tarefa.timeout_segundos)
                    with self._lock:
                        self._resultados[tarefa_id] = ResultadoExecucao(
                            sucesso=False,
                            erro=tarefa.erro,
                            tempo_execucao=tarefa.timeout_segundos,
                        )

                except Exception as e:
                    tarefa.status = StatusTarefa.FALHA
                    tarefa.erro = str(e)
                    log.error("Tarefa '%s' levantou exceção: %s", tarefa_id[:8], e,
                              exc_info=True)
                    with self._lock:
                        self._resultados[tarefa_id] = ResultadoExecucao(
                            sucesso=False, erro=str(e)
                        )

                tarefa.concluido_em = time.time()
                tarefas_concluidas += 1

                if callback_progresso:
                    progresso = tarefas_concluidas / total_tarefas
                    callback_progresso(tarefa_id, progresso)

        return self._resultados.copy()

    def shutdown(self, wait: bool = True) -> None:
        """Encerra o pool de threads."""
        self._executor_pool.shutdown(wait=wait)
    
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
        config = config or {}

        # Componentes principais
        self.memoria = GerenciadorMemoria(
            diretorio_dados=config.get("diretorio_dados", "./dm_orch_data")
        )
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

        # Planejador: LLM ou regex (padrão)
        usar_llm_planner = config.get("usar_llm_planner", False)
        if usar_llm_planner:
            PlanejadorLLM = _get_planejador_llm()
            self.planejador = PlanejadorLLM(
                modelo=self.modelo,
                temperatura=config.get("temperatura_planejador", 0.2),
            )
            log.info("Planejador LLM ativado")
        else:
            self.planejador = DecompositorTarefas()

        # Loop de auto-reflexão (opcional)
        self._reflexao = None
        if config.get("reflexao", False):
            LoopAutoReflexao = _get_loop_reflexao()
            self._reflexao = LoopAutoReflexao(
                modelo=self.modelo,
                max_ciclos=config.get("reflexao_max_ciclos", 2),
                score_minimo=config.get("reflexao_score_minimo", 0.7),
            )
            log.info(
                "Loop de auto-reflexão ativado (max_ciclos=%d)",
                config.get("reflexao_max_ciclos", 2),
            )

        # Registrar ferramentas built-in
        self._registrar_ferramentas_builtin()

        # Registrar agente padrão
        self.roteador.registrar_agente(
            "agente_geral",
            capacidades=["texto", "codigo", "analise", "pesquisa"],
            max_concorrencia=5
        )
        log.info("DM-Orchestrator v3.0.0 inicializado. Modelo: %s",
                 config.get("modelo", "gpt-4.1-mini"))
    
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

        Quando o loop de auto-reflexão está ativo, avalia se o objetivo
        foi atingido após a execução e re-planeja se necessário.

        "Planejado: quando a tarefa é grande demais pra um agente só.
         Divide, conquista, e junta os pedaços."
        """
        ciclo = 1
        descricao_atual = tarefa.descricao
        resultado_final: Optional[ResultadoExecucao] = None

        while True:
            # Decompor tarefa (LLM ou regex, dependendo da config)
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

            resultado_final = self._agregar_resultados(plano, resultados)

            # --- Auto-reflexão (se habilitada) ---
            if self._reflexao is not None:
                resultados_dict = {
                    tid: {
                        "sucesso": r.sucesso,
                        "dados": r.dados,
                        "erro": r.erro,
                    }
                    for tid, r in resultados.items()
                }
                avaliacao = self._reflexao.avaliar(
                    objetivo=descricao_atual,
                    resultados=resultados_dict,
                    ciclo=ciclo,
                )

                log.info(
                    "Reflexão ciclo %d: satisfeito=%s, score=%.2f",
                    ciclo, avaliacao.satisfeito, avaliacao.score,
                )

                # Registrar avaliação nos metadados do resultado
                resultado_final.metadata["reflexao"] = avaliacao.to_dict()

                if self._reflexao.precisa_replanejar(avaliacao) and avaliacao.acoes_sugeridas:
                    # Re-planejar combinando lacunas identificadas
                    nova_descricao = (
                        f"{descricao_atual} — atenção às lacunas: "
                        + "; ".join(avaliacao.lacunas[:3])
                    )
                    tarefa = Tarefa(
                        descricao=nova_descricao,
                        contexto=tarefa.contexto.copy(),
                    )
                    ciclo += 1
                    self.memoria.curto_prazo.adicionar(
                        f"Re-planejamento ciclo {ciclo}: {nova_descricao[:80]}",
                        tipo="reflexao", origem="reflexao"
                    )
                    continue

            break

        return resultado_final
    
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

        historico = contexto.get("historico_formatado", "")
        historico_section = (
            f"\nHistórico recente:\n{historico}\n"
            if historico else ""
        )

        prompt = f"""Você é o DM-Orchestrator, um sistema de orquestração de IA
desenvolvido por Eduardo Muniz Alves na DM Technology.

Sua função é executar tarefas usando as ferramentas disponíveis.
Pense passo a passo, use as ferramentas quando necessário,
e forneça uma resposta completa ao final.

Ferramentas disponíveis:
{ferramentas_lista}
{historico_section}
Taxa de sucesso histórica: {contexto.get('taxa_sucesso_geral', 0):.0%}
"""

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
        """Encerra todos os componentes graciosamente."""
        log.info("Encerrando DM-Orchestrator...")
        for nome, cliente in self._clientes_mcp.items():
            try:
                cliente.encerrar()
                log.debug("Cliente MCP '%s' encerrado", nome)
            except Exception as e:
                log.warning("Erro ao encerrar cliente MCP '%s': %s", nome, e)
        self.memoria.salvar_tudo()
        self.executor.shutdown(wait=True)
        log.info("DM-Orchestrator encerrado.")
