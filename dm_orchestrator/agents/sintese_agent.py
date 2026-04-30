#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Agente de Síntese
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Agente especializado em agregar e sintetizar resultados
# de múltiplos agentes numa resposta coesa e completa.
# =============================================================================

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao, TipoAgente
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)


class SintesisAgent(AgenteBase):
    """
    Agente de síntese multi-fonte.

    Recebe resultados de múltiplos agentes e os combina em:
    - Uma resposta narrativa coesa
    - Uma tabela comparativa (quando aplicável)
    - Um plano de ação derivado dos insights
    - Uma pontuação de confiança agregada

    É o agente final no pipeline de execução paralela,
    responsável por transformar múltiplas saídas especializadas
    numa resposta unificada e acionável.
    """

    tipo = TipoAgente.ESPECIALISTA
    capacidades = [
        "sintese", "agregacao", "resumo", "consolidacao",
        "relatorio", "conclusao",
    ]

    SISTEMA_PROMPT = """Você é um especialista em síntese de informações.
Recebe saídas de múltiplos agentes especializados e as combina
numa resposta unificada, coesa e acionável.

Diretrizes:
- Elimine redundâncias mantendo as informações mais completas
- Destaque contradições entre fontes, se houver
- Organize de forma lógica e fluida
- Cite a fonte de cada informação importante
- Produza uma conclusão clara e objetiva
"""

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        resultados_raw = tarefa.contexto.get("resultados_agentes", {})
        pergunta_original = tarefa.contexto.get("pergunta_original", tarefa.descricao)
        formato = tarefa.contexto.get("formato", "narrativo")

        if not resultados_raw:
            return ResultadoExecucao(
                sucesso=False,
                erro="Nenhum resultado de agente fornecido no contexto['resultados_agentes']",
                agente=self.nome,
            )

        # Estruturar resultados
        saidas = self._estruturar_saidas(resultados_raw)

        # Sintetizar com LLM
        sintese = self._sintetizar(pergunta_original, saidas, formato)

        # Calcular confiança agregada
        confianca = self._calcular_confianca(resultados_raw)

        self._adicionar_memoria(
            f"Síntese de {len(saidas)} agentes para: {pergunta_original[:60]}"
        )

        return ResultadoExecucao(
            sucesso=True,
            dados={
                "pergunta": pergunta_original,
                "sintese": sintese,
                "confianca": confianca,
                "fontes": [s["agente"] for s in saidas],
                "formato": formato,
            },
            agente=self.nome,
        )

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def _estruturar_saidas(
        self, resultados: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Normaliza saídas de diferentes agentes."""
        saidas = []

        for agente, resultado in resultados.items():
            if isinstance(resultado, dict):
                dados = resultado.get("dados", resultado)
                sucesso = resultado.get("sucesso", True)
                erro = resultado.get("erro", None)
            else:
                dados = str(resultado)
                sucesso = True
                erro = None

            saidas.append({
                "agente": agente,
                "sucesso": sucesso,
                "dados": dados,
                "erro": erro,
            })

        return saidas

    def _sintetizar(
        self,
        pergunta: str,
        saidas: List[Dict[str, Any]],
        formato: str,
    ) -> str:
        """Gera síntese usando o modelo de linguagem."""
        if not self.modelo:
            return self._sintese_simples(saidas)

        conteudo = self._formatar_saidas_para_prompt(saidas)

        if formato == "tabela":
            instrucao = "Organize as informações em formato de tabela Markdown comparativa."
        elif formato == "plano":
            instrucao = "Transforme os insights em um plano de ação numerado com responsáveis e próximos passos."
        elif formato == "relatorio":
            instrucao = "Produza um relatório executivo formal com seções: Sumário, Achados, Conclusões."
        else:
            instrucao = "Produza uma resposta narrativa coesa e completa."

        return self._consultar_modelo(
            prompt=(
                f"Pergunta original: {pergunta}\n\n"
                f"Resultados dos agentes:\n{conteudo}\n\n"
                f"Instrução: {instrucao}"
            ),
            sistema=self.SISTEMA_PROMPT,
        )

    def _formatar_saidas_para_prompt(self, saidas: List[Dict]) -> str:
        """Formata saídas dos agentes para o prompt."""
        partes = []
        for s in saidas:
            agente = s["agente"]
            status = "✓" if s["sucesso"] else "✗"
            if s["sucesso"] and s["dados"]:
                dados_str = (
                    json.dumps(s["dados"], ensure_ascii=False, default=str)[:800]
                    if isinstance(s["dados"], dict)
                    else str(s["dados"])[:800]
                )
                partes.append(f"[{status} {agente}]\n{dados_str}")
            elif s["erro"]:
                partes.append(f"[{status} {agente}] Erro: {s['erro'][:100]}")
        return "\n\n".join(partes)

    def _sintese_simples(self, saidas: List[Dict]) -> str:
        """Síntese sem LLM — concatenação estruturada."""
        linhas = ["## Resultados Consolidados\n"]
        for s in saidas:
            agente = s["agente"]
            status = "✓" if s["sucesso"] else "✗"
            linhas.append(f"### {status} {agente}")
            if s["dados"]:
                if isinstance(s["dados"], dict):
                    linhas.append(
                        json.dumps(s["dados"], ensure_ascii=False, indent=2,
                                   default=str)[:500]
                    )
                else:
                    linhas.append(str(s["dados"])[:500])
            elif s["erro"]:
                linhas.append(f"Erro: {s['erro']}")
        return "\n\n".join(linhas)

    @staticmethod
    def _calcular_confianca(resultados: Dict[str, Any]) -> float:
        """
        Calcula pontuação de confiança agregada (0.0 a 1.0).

        Baseado na proporção de agentes com sucesso.
        """
        if not resultados:
            return 0.0
        sucessos = sum(
            1 for r in resultados.values()
            if (isinstance(r, dict) and r.get("sucesso", False))
            or (not isinstance(r, dict))
        )
        return sucessos / len(resultados)
