#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Planejador e Roteador de Tarefas
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# "Planejar: dividir o impossível em pedaços possíveis.
#  Todo problema grande é só um monte de problemas pequenos disfarçados."
# =============================================================================

import json
import time
import re
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass, field

import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent.parent.parent))

from dm_orchestrator.core.types import (
    Tarefa, StatusTarefa, PrioridadeTarefa,
    ResultadoExecucao, DefinicaoFerramenta, ConfiguracaoModelo
)


@dataclass
class PlanoExecucao:
    """
    Plano de execução gerado pelo planejador.
    
    Contém a lista de sub-tarefas organizadas em um DAG
    (Directed Acyclic Graph) com dependências explícitas.
    
    "Plano: o mapa antes da viagem. Sem mapa, você anda em círculos.
     Com mapa, você anda em linha reta (na maioria das vezes)."
    """
    tarefa_original: Tarefa
    sub_tarefas: List[Tarefa] = field(default_factory=list)
    ordem_execucao: List[List[str]] = field(default_factory=list)  # Camadas paralelas
    estimativa_tempo: float = 0.0
    estrategia: str = "sequencial"  # sequencial, paralelo, hibrido
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def total_sub_tarefas(self) -> int:
        return len(self.sub_tarefas)
    
    @property
    def profundidade(self) -> int:
        """Número de camadas de execução (profundidade do DAG)."""
        return len(self.ordem_execucao)


class DecompositorTarefas:
    """
    Decompõe tarefas complexas em sub-tarefas atômicas.
    
    Usa análise de padrões e heurísticas para identificar
    a melhor estratégia de decomposição.
    
    "Decomposição: a arte de quebrar problemas.
     Se não dá pra resolver inteiro, resolve em pedaços."
    """
    
    # Padrões de tarefas conhecidos e suas decomposições
    PADROES_DECOMPOSICAO = {
        "pesquisar_e_resumir": {
            "padrao": r"(pesquis|busc|encontr|procur).*(resum|sintetiz|compil)",
            "sub_tarefas": ["pesquisar", "filtrar_resultados", "resumir"],
            "estrategia": "sequencial"
        },
        "analisar_dados": {
            "padrao": r"(analis|process|calcul).*(dados|data|csv|tabela)",
            "sub_tarefas": ["carregar_dados", "processar", "analisar", "gerar_relatorio"],
            "estrategia": "sequencial"
        },
        "criar_conteudo": {
            "padrao": r"(cri|escrev|gera|produz).*(texto|artigo|relatorio|documento)",
            "sub_tarefas": ["pesquisar_tema", "estruturar", "redigir", "revisar"],
            "estrategia": "sequencial"
        },
        "codigo": {
            "padrao": r"(cod|program|implement|desenvolv|script)",
            "sub_tarefas": ["analisar_requisitos", "implementar", "testar"],
            "estrategia": "sequencial"
        },
        "multi_etapa": {
            "padrao": r"(primeiro|depois|em seguida|por fim|etapa|passo)",
            "sub_tarefas": [],  # Extraído do texto
            "estrategia": "sequencial"
        }
    }
    
    def __init__(self):
        # "Inicializar o decompositor: preparar os padrões de reconhecimento.
        #  Tipo aquecer antes do treino."
        self._cache_decomposicoes: Dict[str, PlanoExecucao] = {}
    
    def decompor(self, tarefa: Tarefa,
                 ferramentas_disponiveis: Optional[List[DefinicaoFerramenta]] = None
                 ) -> PlanoExecucao:
        """
        Decompõe uma tarefa em sub-tarefas com dependências.
        
        Processo:
        1. Classificar a tarefa por padrão
        2. Gerar sub-tarefas baseado no padrão
        3. Definir dependências entre sub-tarefas
        4. Calcular ordem de execução (topological sort)
        
        "Decompor: olhar pro problema e dizer 'isso aqui são N problemas'.
         Depois resolver cada um. Divide et impera."
        """
        # Tentar identificar padrão
        padrao_id, padrao = self._identificar_padrao(tarefa.descricao)
        
        if padrao_id == "multi_etapa":
            sub_tarefas = self._extrair_etapas_do_texto(tarefa)
        elif padrao:
            sub_tarefas = self._gerar_sub_tarefas_padrao(
                tarefa, padrao, ferramentas_disponiveis
            )
        else:
            # Tarefa atômica — não decompor
            sub_tarefas = [tarefa]
        
        # Definir dependências
        self._definir_dependencias(sub_tarefas)
        
        # Calcular ordem de execução
        ordem = self._ordenacao_topologica(sub_tarefas)
        
        # Estimar tempo
        estimativa = len(sub_tarefas) * 30.0  # 30s por sub-tarefa (heurística)
        
        plano = PlanoExecucao(
            tarefa_original=tarefa,
            sub_tarefas=sub_tarefas,
            ordem_execucao=ordem,
            estimativa_tempo=estimativa,
            estrategia=padrao.get("estrategia", "sequencial") if padrao else "sequencial",
            metadata={"padrao_identificado": padrao_id or "atomico"}
        )
        
        return plano
    
    def _identificar_padrao(self, descricao: str) -> Tuple[Optional[str], Optional[Dict]]:
        """Identifica qual padrão de decomposição se aplica."""
        descricao_lower = descricao.lower()
        
        for padrao_id, padrao in self.PADROES_DECOMPOSICAO.items():
            if re.search(padrao["padrao"], descricao_lower):
                return padrao_id, padrao
        
        return None, None
    
    def _gerar_sub_tarefas_padrao(self, tarefa_pai: Tarefa,
                                   padrao: Dict,
                                   ferramentas: Optional[List[DefinicaoFerramenta]]
                                   ) -> List[Tarefa]:
        """Gera sub-tarefas baseado em um padrão conhecido."""
        sub_tarefas = []
        
        for i, nome_etapa in enumerate(padrao["sub_tarefas"]):
            sub = Tarefa(
                descricao=f"{nome_etapa}: {tarefa_pai.descricao}",
                tipo=nome_etapa,
                prioridade=tarefa_pai.prioridade,
                tarefa_pai=tarefa_pai.id,
                contexto=tarefa_pai.contexto.copy(),
                timeout_segundos=tarefa_pai.timeout_segundos / len(padrao["sub_tarefas"])
            )
            sub_tarefas.append(sub)
            tarefa_pai.sub_tarefas.append(sub.id)
        
        return sub_tarefas
    
    def _extrair_etapas_do_texto(self, tarefa: Tarefa) -> List[Tarefa]:
        """
        Extrai etapas explícitas do texto da tarefa.
        
        Reconhece padrões como:
        - "1. fazer X  2. fazer Y  3. fazer Z"
        - "primeiro X, depois Y, por fim Z"
        """
        texto = tarefa.descricao
        
        # Tentar extrair por numeração
        etapas = re.findall(r'\d+[.)]\s*([^.;\n]+)', texto)
        
        if not etapas:
            # Tentar por conectores
            partes = re.split(
                r'(?:primeiro|depois|em seguida|então|por fim|finalmente)[,:]?\s*',
                texto, flags=re.IGNORECASE
            )
            etapas = [p.strip() for p in partes if p.strip()]
        
        if not etapas:
            return [tarefa]
        
        sub_tarefas = []
        for i, etapa in enumerate(etapas):
            sub = Tarefa(
                descricao=etapa,
                tipo=f"etapa_{i+1}",
                prioridade=tarefa.prioridade,
                tarefa_pai=tarefa.id,
                contexto=tarefa.contexto.copy()
            )
            sub_tarefas.append(sub)
            tarefa.sub_tarefas.append(sub.id)
        
        return sub_tarefas
    
    def _definir_dependencias(self, sub_tarefas: List[Tarefa]) -> None:
        """
        Define dependências entre sub-tarefas.
        
        Estratégia padrão: sequencial (cada tarefa depende da anterior).
        """
        for i in range(1, len(sub_tarefas)):
            sub_tarefas[i].dependencias.append(sub_tarefas[i-1].id)
    
    def _ordenacao_topologica(self, tarefas: List[Tarefa]) -> List[List[str]]:
        """
        Ordena tarefas em camadas de execução paralela.
        
        Retorna lista de camadas, onde cada camada contém IDs de
        tarefas que podem ser executadas em paralelo.
        
        "Ordenação topológica: descobrir a ordem certa de fazer as coisas.
         Não dá pra pintar a parede antes de construir."
        """
        # Mapear IDs para tarefas
        mapa = {t.id: t for t in tarefas}
        ids_validos = set(mapa.keys())
        
        # Grau de entrada (número de dependências)
        grau_entrada = {}
        for t in tarefas:
            deps_validas = [d for d in t.dependencias if d in ids_validos]
            grau_entrada[t.id] = len(deps_validas)
        
        # BFS por camadas (algoritmo de Kahn)
        camadas = []
        restantes = set(mapa.keys())
        
        while restantes:
            # Encontrar tarefas sem dependências pendentes
            camada = [tid for tid in restantes if grau_entrada.get(tid, 0) == 0]
            
            if not camada:
                # Ciclo detectado — forçar execução das restantes
                camada = list(restantes)
            
            camadas.append(camada)
            
            # Remover da fila e atualizar graus
            for tid in camada:
                restantes.discard(tid)
                # Reduzir grau das tarefas que dependem desta
                for t in tarefas:
                    if tid in t.dependencias and t.id in restantes:
                        grau_entrada[t.id] = max(0, grau_entrada[t.id] - 1)
        
        return camadas


class Roteador:
    """
    Roteador inteligente de tarefas para agentes.
    
    Decide qual agente é o mais adequado para executar cada tarefa,
    baseado em capacidades, histórico e carga atual.
    
    "Roteador: o despachante. Sabe quem faz o quê melhor.
     Tipo um gerente de projeto que realmente entende o time."
    """
    
    def __init__(self):
        # Registro de agentes e suas capacidades
        self._agentes: Dict[str, Dict[str, Any]] = {}
        # Histórico de performance por agente
        self._performance: Dict[str, List[float]] = {}
        # Carga atual (tarefas em execução por agente)
        self._carga: Dict[str, int] = {}
    
    def registrar_agente(self, nome: str, capacidades: List[str],
                         max_concorrencia: int = 5,
                         metadata: Optional[Dict] = None) -> None:
        """
        Registra um agente no roteador.
        
        "Registrar: dizer pro roteador 'esse agente existe e sabe fazer X'.
         Sem registro, o agente é invisível."
        """
        self._agentes[nome] = {
            "capacidades": set(capacidades),
            "max_concorrencia": max_concorrencia,
            "metadata": metadata or {},
            "ativo": True
        }
        self._performance[nome] = []
        self._carga[nome] = 0
    
    def rotear(self, tarefa: Tarefa) -> Optional[str]:
        """
        Decide qual agente deve executar a tarefa.
        
        Algoritmo de roteamento:
        1. Filtrar agentes com capacidades compatíveis
        2. Filtrar agentes com capacidade de carga
        3. Ordenar por score (performance + carga)
        4. Retornar o melhor
        
        "Rotear: encontrar o agente certo pro trabalho certo.
         Não adianta mandar o estagiário fazer cirurgia."
        """
        candidatos = []
        
        for nome, info in self._agentes.items():
            if not info["ativo"]:
                continue
            
            # Verificar carga
            if self._carga.get(nome, 0) >= info["max_concorrencia"]:
                continue
            
            # Calcular score de compatibilidade
            score = self._calcular_score(nome, tarefa)
            if score > 0:
                candidatos.append((nome, score))
        
        if not candidatos:
            # Fallback: retornar qualquer agente ativo com menor carga
            ativos = [(n, self._carga.get(n, 0))
                      for n, info in self._agentes.items() if info["ativo"]]
            if ativos:
                ativos.sort(key=lambda x: x[1])
                return ativos[0][0]
            return None
        
        # Ordenar por score (maior = melhor)
        candidatos.sort(key=lambda x: -x[1])
        return candidatos[0][0]
    
    def _calcular_score(self, agente: str, tarefa: Tarefa) -> float:
        """
        Calcula score de adequação do agente para a tarefa.
        
        Score = (compatibilidade_capacidades * 0.4 +
                 performance_historica * 0.3 +
                 disponibilidade * 0.3)
        """
        info = self._agentes[agente]
        
        # Compatibilidade de capacidades
        capacidades_necessarias = set(tarefa.ferramentas_necessarias)
        if capacidades_necessarias:
            match = len(capacidades_necessarias & info["capacidades"])
            compat = match / len(capacidades_necessarias)
        else:
            compat = 0.5  # Sem requisitos específicos
        
        # Performance histórica (média dos últimos scores)
        historico = self._performance.get(agente, [])
        if historico:
            perf = sum(historico[-20:]) / len(historico[-20:])
        else:
            perf = 0.5  # Sem histórico
        
        # Disponibilidade (inverso da carga)
        max_conc = info["max_concorrencia"]
        carga_atual = self._carga.get(agente, 0)
        disponibilidade = 1.0 - (carga_atual / max_conc)
        
        return compat * 0.4 + perf * 0.3 + disponibilidade * 0.3
    
    def registrar_resultado(self, agente: str, sucesso: bool,
                            tempo: float = 0.0) -> None:
        """Registra resultado de execução para atualizar performance."""
        score = 1.0 if sucesso else 0.0
        # Penalizar por tempo excessivo
        if tempo > 60:
            score *= max(0.5, 1.0 - (tempo - 60) / 300)
        
        if agente in self._performance:
            self._performance[agente].append(score)
            # Manter apenas últimos 100
            if len(self._performance[agente]) > 100:
                self._performance[agente] = self._performance[agente][-100:]
    
    def ocupar(self, agente: str) -> None:
        """Incrementa carga do agente."""
        self._carga[agente] = self._carga.get(agente, 0) + 1
    
    def liberar(self, agente: str) -> None:
        """Decrementa carga do agente."""
        self._carga[agente] = max(0, self._carga.get(agente, 0) - 1)
    
    def status_agentes(self) -> Dict[str, Dict]:
        """Retorna status de todos os agentes."""
        status = {}
        for nome, info in self._agentes.items():
            perf = self._performance.get(nome, [])
            status[nome] = {
                "ativo": info["ativo"],
                "capacidades": list(info["capacidades"]),
                "carga": f"{self._carga.get(nome, 0)}/{info['max_concorrencia']}",
                "taxa_sucesso": (sum(perf[-20:]) / len(perf[-20:])
                                 if perf else 0.0),
                "total_execucoes": len(perf)
            }
        return status
