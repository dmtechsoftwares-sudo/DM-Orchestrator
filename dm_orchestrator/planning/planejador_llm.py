#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Planejador Orientado a LLM
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Substitui o planejador baseado em regex por um planejador orientado a LLM:
# o modelo recebe a descrição da tarefa e retorna um DAG estruturado de
# sub-tarefas em JSON, com dependências explícitas.
#
# Fallback automático para o DecompositorTarefas (regex) se o LLM falhar
# ou não estiver configurado.
# =============================================================================

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from dm_orchestrator.core.types import (
    Tarefa,
    DefinicaoFerramenta,
    DependenciaCicloErro,
)
from dm_orchestrator.planning.planejador import (
    DecompositorTarefas,
    PlanoExecucao,
    Roteador,
)
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Prompt do sistema para o planejador
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """Você é um planejador de tarefas para um sistema de orquestração de IA.
Recebe uma descrição de tarefa em linguagem natural e decompõe em sub-tarefas atômicas.

Regras:
1. Decomponha apenas quando houver etapas distintas e sequenciais ou paralelas.
2. Retorne JSON puro (sem markdown, sem comentários).
3. Cada sub-tarefa deve ter: id, descricao, tipo, dependencias (lista de ids).
4. IDs são strings curtas: "t1", "t2", ...
5. Se a tarefa for atômica, retorne um único elemento.
6. Máximo de 8 sub-tarefas.

Exemplo de saída:
[
  {"id": "t1", "descricao": "Pesquisar sobre o tema", "tipo": "pesquisa", "dependencias": []},
  {"id": "t2", "descricao": "Resumir os resultados", "tipo": "resumo", "dependencias": ["t1"]}
]
"""

_USER_TEMPLATE = "Tarefa: {descricao}\nContexto: {contexto}\n\nDecomponha em sub-tarefas JSON:"


class PlanejadorLLM:
    """
    Planejador orientado a LLM que decompõe tarefas em sub-tarefas JSON.

    Usa um modelo de linguagem para gerar dinamicamente o DAG de sub-tarefas,
    tornando o planejamento robusto para qualquer tipo de tarefa — sem
    depender de padrões regex fixos.

    Em caso de falha (LLM indisponível, JSON inválido, ciclo detectado),
    faz fallback automático para o :class:`DecompositorTarefas` baseado
    em regex.

    Exemplo::

        from dm_orchestrator.planning.planejador_llm import PlanejadorLLM
        from dm_orchestrator.tools.registro_ferramentas import AdaptadorModelo

        modelo = AdaptadorModelo("gpt-4.1-mini")
        planejador = PlanejadorLLM(modelo=modelo)
        plano = planejador.decompor(tarefa)
    """

    def __init__(
        self,
        modelo: Optional[Any] = None,
        fallback: Optional[DecompositorTarefas] = None,
        temperatura: float = 0.2,
    ) -> None:
        self._modelo = modelo
        self._fallback = fallback or DecompositorTarefas()
        self._temperatura = temperatura
        # Reaproveitamos a ordenação topológica do decompositor base
        self._topo = DecompositorTarefas()

    # -----------------------------------------------------------------------
    # Interface pública
    # -----------------------------------------------------------------------

    def decompor(
        self,
        tarefa: Tarefa,
        ferramentas_disponiveis: Optional[List[DefinicaoFerramenta]] = None,
    ) -> PlanoExecucao:
        """
        Decompõe ``tarefa`` usando o LLM.

        Se o LLM não estiver configurado ou retornar JSON inválido, delega
        ao :class:`DecompositorTarefas` (fallback).
        """
        if self._modelo is None:
            log.debug("PlanejadorLLM: modelo não configurado, usando fallback regex")
            return self._fallback.decompor(tarefa, ferramentas_disponiveis)

        try:
            sub_tarefas = self._decompor_com_llm(tarefa)
            if not sub_tarefas:
                log.debug("PlanejadorLLM: LLM retornou lista vazia, usando fallback")
                return self._fallback.decompor(tarefa, ferramentas_disponiveis)

            # Ordenação topológica (pode lançar DependenciaCicloErro)
            ordem = self._topo._ordenacao_topologica(sub_tarefas)

            estimativa = len(sub_tarefas) * 30.0

            return PlanoExecucao(
                tarefa_original=tarefa,
                sub_tarefas=sub_tarefas,
                ordem_execucao=ordem,
                estimativa_tempo=estimativa,
                estrategia="llm",
                metadata={
                    "planejador": "llm",
                    "modelo": getattr(self._modelo, "nome", "desconhecido"),
                    "total_sub_tarefas": len(sub_tarefas),
                },
            )

        except DependenciaCicloErro:
            log.warning("PlanejadorLLM: ciclo no DAG gerado pelo LLM, usando fallback")
            return self._fallback.decompor(tarefa, ferramentas_disponiveis)

        except Exception as e:
            log.warning("PlanejadorLLM: erro inesperado (%s), usando fallback", e)
            return self._fallback.decompor(tarefa, ferramentas_disponiveis)

    # -----------------------------------------------------------------------
    # Internos
    # -----------------------------------------------------------------------

    def _decompor_com_llm(self, tarefa: Tarefa) -> List[Tarefa]:
        """Chama o modelo e parseia a resposta JSON."""
        contexto_str = json.dumps(tarefa.contexto, ensure_ascii=False)[:400]
        prompt = _USER_TEMPLATE.format(
            descricao=tarefa.descricao,
            contexto=contexto_str,
        )

        mensagens = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]

        resposta = self._modelo.completar(mensagens)
        texto = resposta.get("conteudo", "").strip()

        if not texto:
            raise ValueError("LLM retornou resposta vazia")

        itens = self._parsear_json(texto)
        return self._montar_tarefas(tarefa, itens)

    @staticmethod
    def _parsear_json(texto: str) -> List[Dict[str, Any]]:
        """
        Extrai e parseia JSON da resposta do LLM.

        Tenta parsear diretamente; se falhar, extrai o bloco JSON
        usando regex (o LLM às vezes envolve em markdown).
        """
        # Tentativa direta
        try:
            return json.loads(texto)
        except json.JSONDecodeError:
            pass

        # Extrair bloco ```json ... ``` ou [ ... ]
        match = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", texto, re.DOTALL)
        if match:
            return json.loads(match.group(1))

        # Procurar array JSON solto no texto
        match = re.search(r"(\[.*\])", texto, re.DOTALL)
        if match:
            return json.loads(match.group(1))

        raise ValueError(f"Não foi possível extrair JSON da resposta: {texto[:200]!r}")

    @staticmethod
    def _montar_tarefas(tarefa_pai: Tarefa, itens: List[Dict[str, Any]]) -> List[Tarefa]:
        """Converte a lista de dicts do LLM em objetos :class:`Tarefa`."""
        if not isinstance(itens, list) or not itens:
            raise ValueError("JSON não é uma lista válida")

        # Mapa id_llm → Tarefa real (para resolver dependências)
        mapa_id: Dict[str, str] = {}
        tarefas: List[Tarefa] = []

        for item in itens:
            if not isinstance(item, dict):
                continue
            descricao = str(item.get("descricao", "sub-tarefa"))
            tipo = str(item.get("tipo", "geral"))
            id_llm = str(item.get("id", f"t{len(tarefas)+1}"))

            sub = Tarefa(
                descricao=descricao,
                tipo=tipo,
                prioridade=tarefa_pai.prioridade,
                tarefa_pai=tarefa_pai.id,
                contexto=tarefa_pai.contexto.copy(),
                timeout_segundos=tarefa_pai.timeout_segundos / max(len(itens), 1),
            )
            mapa_id[id_llm] = sub.id
            tarefas.append(sub)
            tarefa_pai.sub_tarefas.append(sub.id)

        # Segunda passagem: resolver dependências com ids reais
        for i, item in enumerate(itens):
            if i >= len(tarefas):
                break
            deps_llm: List[str] = item.get("dependencias", []) or []
            tarefas[i].dependencias = [
                mapa_id[d] for d in deps_llm if d in mapa_id
            ]

        return tarefas
