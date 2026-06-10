#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Loop de Auto-Reflexão (Self-Reflection)
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Implementa o padrão ReAct com critério de parada:
# após executar o DAG, avalia se o objetivo original foi atingido e,
# caso não, retorna sugestões de re-planejamento.
#
# Integração com o Orquestrador:
#   orq = Orquestrador(config={"reflexao": True, "reflexao_max_ciclos": 2})
#
# O LoopAutoReflexao pode ser usado de forma independente:
#   reflexao = LoopAutoReflexao(modelo=modelo)
#   resultado = reflexao.avaliar(objetivo, resultados)
# =============================================================================

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Prompt do sistema para o avaliador de reflexão
# ---------------------------------------------------------------------------

_SYSTEM_REFLEXAO = """Você é um avaliador rigoroso de resultados de tarefas de IA.
Recebe um objetivo original e os resultados produzidos pelos agentes.
Avalie se o objetivo foi plenamente atingido.

Retorne JSON puro (sem markdown) com esta estrutura:
{
  "satisfeito": true|false,
  "score": 0.0-1.0,
  "avaliacao": "explicação curta (máx 200 chars)",
  "lacunas": ["lacuna1", "lacuna2"],
  "acoes_sugeridas": ["ação1", "ação2"]
}

- "satisfeito": true apenas se o objetivo foi completamente atingido.
- "score": 0.0 = completo fracasso, 1.0 = perfeito.
- "lacunas": o que está faltando ou incompleto.
- "acoes_sugeridas": próximas tarefas que resolveriam as lacunas.
"""

_USER_REFLEXAO = (
    "Objetivo original: {objetivo}\n\n"
    "Resultados dos agentes:\n{resultados}\n\n"
    "Avalie se o objetivo foi atingido:"
)


# ---------------------------------------------------------------------------
# Dataclass de resultado
# ---------------------------------------------------------------------------

@dataclass
class ResultadoReflexao:
    """
    Resultado da avaliação de auto-reflexão.

    Attributes:
        satisfeito: True se o objetivo foi completamente atingido.
        score: Pontuação de 0.0 (falha total) a 1.0 (perfeito).
        avaliacao: Texto curto descrevendo a avaliação.
        lacunas: Lista de aspectos não cobertos pelos resultados.
        acoes_sugeridas: Sub-tarefas sugeridas para cobrir as lacunas.
        ciclo: Número do ciclo de reflexão (começa em 1).
        usou_llm: True se a avaliação foi feita pelo LLM.
    """
    satisfeito: bool = False
    score: float = 0.0
    avaliacao: str = ""
    lacunas: List[str] = field(default_factory=list)
    acoes_sugeridas: List[str] = field(default_factory=list)
    ciclo: int = 1
    usou_llm: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "satisfeito": self.satisfeito,
            "score": self.score,
            "avaliacao": self.avaliacao,
            "lacunas": self.lacunas,
            "acoes_sugeridas": self.acoes_sugeridas,
            "ciclo": self.ciclo,
            "usou_llm": self.usou_llm,
        }


# ---------------------------------------------------------------------------
# Implementação principal
# ---------------------------------------------------------------------------

class LoopAutoReflexao:
    """
    Avalia se o objetivo de uma tarefa foi atingido após a execução do DAG.

    Utiliza um LLM para avaliar a qualidade dos resultados em relação ao
    objetivo original. Sem LLM, aplica heurísticas simples baseadas na
    taxa de sucesso.

    Exemplo::

        reflexao = LoopAutoReflexao(modelo=modelo, max_ciclos=2)
        res = reflexao.avaliar(
            objetivo="Pesquise e resuma Python",
            resultados={"pesquisa": {...}, "sintese": {...}},
            ciclo=1,
        )
        if not res.satisfeito and ciclo < max_ciclos:
            # re-planejar com res.acoes_sugeridas
            ...
    """

    def __init__(
        self,
        modelo: Optional[Any] = None,
        max_ciclos: int = 2,
        score_minimo: float = 0.7,
    ) -> None:
        self._modelo = modelo
        self.max_ciclos = max_ciclos
        self.score_minimo = score_minimo

    # -----------------------------------------------------------------------
    # Interface pública
    # -----------------------------------------------------------------------

    def avaliar(
        self,
        objetivo: str,
        resultados: Dict[str, Any],
        ciclo: int = 1,
    ) -> ResultadoReflexao:
        """
        Avalia se ``objetivo`` foi atingido dado ``resultados``.

        Args:
            objetivo: Descrição original da tarefa do usuário.
            resultados: Dicionário de resultados por agente/sub-tarefa.
            ciclo: Número do ciclo atual (para logging e metadados).

        Returns:
            :class:`ResultadoReflexao` com score, avaliação e sugestões.
        """
        if self._modelo is not None:
            try:
                return self._avaliar_com_llm(objetivo, resultados, ciclo)
            except Exception as e:
                log.warning("LoopAutoReflexao: erro ao chamar LLM (%s), usando heurística", e)

        return self._avaliar_heuristica(objetivo, resultados, ciclo)

    def precisa_replanejar(self, resultado: ResultadoReflexao) -> bool:
        """
        True se o ciclo atual não atingiu o score mínimo e ainda há ciclos
        disponíveis.
        """
        return (
            not resultado.satisfeito
            and resultado.score < self.score_minimo
            and resultado.ciclo < self.max_ciclos
        )

    # -----------------------------------------------------------------------
    # Internos
    # -----------------------------------------------------------------------

    def _avaliar_com_llm(
        self,
        objetivo: str,
        resultados: Dict[str, Any],
        ciclo: int,
    ) -> ResultadoReflexao:
        """Avalia usando o LLM e parseia o JSON de retorno."""
        resultados_str = self._formatar_resultados(resultados)

        mensagens = [
            {"role": "system", "content": _SYSTEM_REFLEXAO},
            {
                "role": "user",
                "content": _USER_REFLEXAO.format(
                    objetivo=objetivo,
                    resultados=resultados_str,
                ),
            },
        ]

        resposta = self._modelo.completar(mensagens)
        texto = resposta.get("conteudo", "").strip()

        dados = self._parsear_resposta(texto)

        return ResultadoReflexao(
            satisfeito=bool(dados.get("satisfeito", False)),
            score=float(dados.get("score", 0.0)),
            avaliacao=str(dados.get("avaliacao", ""))[:500],
            lacunas=list(dados.get("lacunas", [])),
            acoes_sugeridas=list(dados.get("acoes_sugeridas", [])),
            ciclo=ciclo,
            usou_llm=True,
        )

    def _avaliar_heuristica(
        self,
        objetivo: str,
        resultados: Dict[str, Any],
        ciclo: int,
    ) -> ResultadoReflexao:
        """
        Avaliação heurística sem LLM.

        Baseia o score na proporção de agentes/sub-tarefas com sucesso.
        """
        if not resultados:
            return ResultadoReflexao(
                satisfeito=False,
                score=0.0,
                avaliacao="Nenhum resultado disponível para avaliar.",
                ciclo=ciclo,
                usou_llm=False,
            )

        sucessos = 0
        total = len(resultados)

        for valor in resultados.values():
            if isinstance(valor, dict):
                if valor.get("sucesso", False):
                    sucessos += 1
            elif valor is not None:
                sucessos += 1

        score = sucessos / total if total > 0 else 0.0
        satisfeito = score >= self.score_minimo

        avaliacao = (
            f"{sucessos}/{total} sub-tarefas concluídas com sucesso. "
            f"Score: {score:.0%}."
        )

        lacunas: List[str] = []
        for nome, valor in resultados.items():
            if isinstance(valor, dict) and not valor.get("sucesso", True):
                erro = valor.get("erro", "falha desconhecida")
                lacunas.append(f"{nome}: {erro}")

        return ResultadoReflexao(
            satisfeito=satisfeito,
            score=score,
            avaliacao=avaliacao,
            lacunas=lacunas,
            acoes_sugeridas=[f"Reexecutar: {l.split(':')[0]}" for l in lacunas],
            ciclo=ciclo,
            usou_llm=False,
        )

    @staticmethod
    def _formatar_resultados(resultados: Dict[str, Any]) -> str:
        """Serializa resultados para o prompt do LLM."""
        partes = []
        for nome, valor in resultados.items():
            if isinstance(valor, dict):
                resumo = json.dumps(valor, ensure_ascii=False, default=str)[:400]
            else:
                resumo = str(valor)[:400]
            partes.append(f"[{nome}]: {resumo}")
        return "\n".join(partes)

    @staticmethod
    def _parsear_resposta(texto: str) -> Dict[str, Any]:
        """Extrai JSON da resposta do LLM com fallback."""
        import re

        try:
            return json.loads(texto)
        except json.JSONDecodeError:
            pass

        # Remover markdown
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", texto, re.DOTALL)
        if match:
            return json.loads(match.group(1))

        match = re.search(r"(\{.*\})", texto, re.DOTALL)
        if match:
            return json.loads(match.group(1))

        raise ValueError(f"Não foi possível parsear resposta de reflexão: {texto[:200]!r}")
