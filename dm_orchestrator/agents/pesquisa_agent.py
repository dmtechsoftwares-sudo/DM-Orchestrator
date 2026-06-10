#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Agente de Pesquisa
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Agente especializado em pesquisa na web e síntese de informações.
# Integra com APIs de busca (Brave Search, DuckDuckGo, SerpAPI)
# e produz resumos estruturados com citações.
# =============================================================================

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao, TipoAgente
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

try:
    import requests as _requests
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False


class PesquisaAgent(AgenteBase):
    """
    Agente de pesquisa na web com síntese automática.

    Suporta múltiplos backends de busca:
    - Brave Search API (recomendado — requer BRAVE_API_KEY)
    - SerpAPI (requer SERPAPI_KEY)
    - DuckDuckGo Instant Answers (sem chave, limitado)

    Fluxo:
        1. Recebe query de pesquisa
        2. Executa buscas em paralelo nos backends disponíveis
        3. Agrega e deduplica resultados
        4. Sintetiza com LLM gerando resumo com citações
        5. Opcionalmente indexa na memória vetorial
    """

    tipo = TipoAgente.ESPECIALISTA
    capacidades = [
        "pesquisa", "web_search", "síntese", "citações",
        "noticias", "artigos", "fatos",
    ]

    SISTEMA_PROMPT = """Você é um assistente de pesquisa especializado.
Com base nos resultados de busca fornecidos, produza uma síntese clara e objetiva.

Formato de resposta:
## Resumo
[2-3 parágrafos resumindo as principais descobertas]

## Pontos Principais
- [ponto 1]
- [ponto 2]
- [ponto N]

## Fontes
[Lista das URLs mais relevantes]

Seja preciso, cite as fontes, e destaque contradições ou incertezas quando relevante.
"""

    def __init__(self, nome: str = "pesquisa_agent", **kwargs):
        super().__init__(nome, **kwargs)
        self._brave_key = self.config.get("brave_api_key", "")
        self._serpapi_key = self.config.get("serpapi_key", "")
        self._max_resultados = self.config.get("max_resultados", 10)
        self._indexar_resultados = self.config.get("indexar_resultados", True)

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        query = tarefa.contexto.get("query", tarefa.descricao)
        max_r = tarefa.contexto.get("max_resultados", self._max_resultados)

        log.info("PesquisaAgent: buscando '%s'", query[:80])

        resultados: List[Dict[str, Any]] = []

        # Tentar backends em ordem de preferência
        if self._brave_key:
            resultados.extend(self._buscar_brave(query, max_r))

        if not resultados and self._serpapi_key:
            resultados.extend(self._buscar_serpapi(query, max_r))

        if not resultados:
            resultados.extend(self._buscar_duckduckgo(query, max_r))

        if not resultados:
            return ResultadoExecucao(
                sucesso=False,
                erro="Nenhum resultado de busca obtido. Configure BRAVE_API_KEY ou SERPAPI_KEY.",
                agente=self.nome,
            )

        # Sintetizar com LLM
        sintese = self._sintetizar(query, resultados)

        # Indexar na memória vetorial
        if self._indexar_resultados and self.memoria and self.memoria.vetorial:
            self._indexar(query, sintese, resultados)

        self._adicionar_memoria(f"Pesquisa: '{query}' → {len(resultados)} resultados")

        return ResultadoExecucao(
            sucesso=True,
            dados={
                "query": query,
                "total_resultados": len(resultados),
                "resultados": resultados[:max_r],
                "sintese": sintese,
            },
            agente=self.nome,
        )

    # -----------------------------------------------------------------------
    # Backends de busca
    # -----------------------------------------------------------------------

    def _buscar_brave(self, query: str, limit: int) -> List[Dict[str, Any]]:
        """Brave Search API — https://api.search.brave.com/"""
        if not TEM_REQUESTS:
            return []
        try:
            resp = _requests.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers={
                    "Accept": "application/json",
                    "Accept-Encoding": "gzip",
                    "X-Subscription-Token": self._brave_key,
                },
                params={"q": query, "count": min(limit, 20)},
                timeout=10,
            )
            if resp.status_code != 200:
                return []
            data = resp.json()
            return [
                {
                    "titulo": r.get("title", ""),
                    "url": r.get("url", ""),
                    "trecho": r.get("description", ""),
                    "fonte": "brave",
                }
                for r in data.get("web", {}).get("results", [])
            ]
        except Exception as e:
            log.debug("Brave Search error: %s", e)
            return []

    def _buscar_serpapi(self, query: str, limit: int) -> List[Dict[str, Any]]:
        """SerpAPI — https://serpapi.com/"""
        if not TEM_REQUESTS:
            return []
        try:
            resp = _requests.get(
                "https://serpapi.com/search",
                params={
                    "q": query,
                    "api_key": self._serpapi_key,
                    "num": min(limit, 10),
                    "engine": "google",
                },
                timeout=15,
            )
            if resp.status_code != 200:
                return []
            data = resp.json()
            return [
                {
                    "titulo": r.get("title", ""),
                    "url": r.get("link", ""),
                    "trecho": r.get("snippet", ""),
                    "fonte": "serpapi",
                }
                for r in data.get("organic_results", [])
            ]
        except Exception as e:
            log.debug("SerpAPI error: %s", e)
            return []

    def _buscar_duckduckgo(self, query: str, limit: int) -> List[Dict[str, Any]]:
        """DuckDuckGo Instant Answers API (sem auth, limitado a snippets)."""
        if not TEM_REQUESTS:
            return []
        try:
            resp = _requests.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
                headers={"User-Agent": "DM-Orchestrator/2.0"},
                timeout=8,
            )
            if resp.status_code != 200:
                return []
            data = resp.json()
            resultados = []

            # Abstract
            if data.get("Abstract"):
                resultados.append({
                    "titulo": data.get("Heading", query),
                    "url": data.get("AbstractURL", ""),
                    "trecho": data.get("Abstract", ""),
                    "fonte": "duckduckgo_abstract",
                })

            # Related topics
            for topic in data.get("RelatedTopics", [])[:limit - 1]:
                if isinstance(topic, dict) and "Text" in topic:
                    resultados.append({
                        "titulo": topic.get("Text", "")[:80],
                        "url": topic.get("FirstURL", ""),
                        "trecho": topic.get("Text", ""),
                        "fonte": "duckduckgo_related",
                    })

            return resultados
        except Exception as e:
            log.debug("DuckDuckGo error: %s", e)
            return []

    # -----------------------------------------------------------------------
    # Síntese
    # -----------------------------------------------------------------------

    def _sintetizar(self, query: str, resultados: List[Dict]) -> str:
        """Sintetiza resultados de busca com o LLM."""
        if not self.modelo:
            return "\n".join(
                f"- {r.get('titulo', '')}: {r.get('trecho', '')[:150]}"
                for r in resultados[:5]
            )

        conteudo_busca = "\n\n".join(
            f"[{i+1}] {r.get('titulo', '')}\nURL: {r.get('url', '')}\n{r.get('trecho', '')}"
            for i, r in enumerate(resultados[:10])
        )

        return self._consultar_modelo(
            prompt=f"Pesquisa: {query}\n\nResultados:\n{conteudo_busca}",
            sistema=self.SISTEMA_PROMPT,
        )

    def _indexar(self, query: str, sintese: str,
                 resultados: List[Dict]) -> None:
        """Indexa a síntese de pesquisa na memória vetorial."""
        try:
            conteudo = f"Pesquisa: {query}\n\n{sintese}"
            self.memoria.vetorial.adicionar(
                texto=conteudo,
                colecao="conhecimento",
                metadata={
                    "tipo": "pesquisa",
                    "query": query[:200],
                    "fontes": json.dumps([r.get("url", "") for r in resultados[:5]]),
                },
                origem=self.nome,
            )
        except Exception as e:
            log.debug("Erro ao indexar pesquisa: %s", e)
