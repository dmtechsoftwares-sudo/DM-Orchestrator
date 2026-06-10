#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Agente Obsidian
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Agente especializado em interagir com o Obsidian via REST API
# (plugin Obsidian Local REST API) e indexar o vault no ChromaDB
# para memória semântica persistente do conhecimento pessoal.
#
# Capacidades:
#   - Criar, editar e ler notas Markdown
#   - Busca semântica no vault
#   - Listar e gerenciar tags
#   - Criar links entre notas (graph memory)
#   - Indexação completa do vault no banco vetorial
#   - Síntese automática de conhecimento
# =============================================================================

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime

from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao, TipoAgente
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

try:
    import requests as _requests
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False


class ObsidianClient:
    """
    Cliente HTTP para a API REST do plugin Obsidian Local REST API.

    Docs: https://github.com/coddingtonbear/obsidian-local-rest-api

    Configure no Obsidian:
        Settings → Community Plugins → Local REST API → Enable
        Copie a API Key gerada.
    """

    def __init__(self, host: str = "https://127.0.0.1:27124",
                 api_key: str = "", verify_ssl: bool = False):
        self.host = host.rstrip("/")
        self.api_key = api_key
        self.verify_ssl = verify_ssl
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    def _req(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        if not TEM_REQUESTS:
            raise RuntimeError("requests não instalado")
        url = f"{self.host}{path}"
        resp = _requests.request(
            method, url, headers=self._headers,
            verify=self.verify_ssl, timeout=15, **kwargs
        )
        if resp.status_code == 404:
            return {"error": "not_found", "status": 404}
        resp.raise_for_status()
        if resp.content:
            try:
                return resp.json()
            except Exception:
                return {"content": resp.text}
        return {"status": resp.status_code}

    # ---- Notas ----

    def ler_nota(self, caminho: str) -> Optional[str]:
        """Lê o conteúdo de uma nota pelo caminho no vault."""
        try:
            resp = _requests.get(
                f"{self.host}/vault/{caminho}",
                headers={**self._headers, "Accept": "text/markdown"},
                verify=self.verify_ssl, timeout=15,
            )
            if resp.status_code == 200:
                return resp.text
            return None
        except Exception as e:
            log.warning("Erro ao ler nota '%s': %s", caminho, e)
            return None

    def criar_nota(self, caminho: str, conteudo: str) -> bool:
        """Cria uma nova nota. Retorna True em sucesso."""
        try:
            resp = _requests.put(
                f"{self.host}/vault/{caminho}",
                headers={**self._headers, "Content-Type": "text/markdown"},
                data=conteudo.encode("utf-8"),
                verify=self.verify_ssl, timeout=15,
            )
            return resp.status_code in (200, 201, 204)
        except Exception as e:
            log.error("Erro ao criar nota '%s': %s", caminho, e)
            return False

    def atualizar_nota(self, caminho: str, conteudo: str) -> bool:
        """Atualiza conteúdo de uma nota existente."""
        return self.criar_nota(caminho, conteudo)

    def adicionar_ao_fim(self, caminho: str, texto: str) -> bool:
        """Acrescenta texto ao final de uma nota."""
        try:
            resp = _requests.post(
                f"{self.host}/vault/{caminho}",
                headers={**self._headers, "Content-Type": "text/markdown"},
                data=("\n" + texto).encode("utf-8"),
                verify=self.verify_ssl, timeout=15,
            )
            return resp.status_code in (200, 201, 204)
        except Exception as e:
            log.error("Erro ao adicionar à nota '%s': %s", caminho, e)
            return False

    def deletar_nota(self, caminho: str) -> bool:
        """Remove uma nota do vault."""
        try:
            resp = _requests.delete(
                f"{self.host}/vault/{caminho}",
                headers=self._headers,
                verify=self.verify_ssl, timeout=15,
            )
            return resp.status_code in (200, 204)
        except Exception as e:
            log.error("Erro ao deletar nota '%s': %s", caminho, e)
            return False

    # ---- Busca ----

    def buscar(self, query: str, context_length: int = 200) -> List[Dict[str, Any]]:
        """Busca notas usando a API de busca do Obsidian."""
        try:
            resp = _requests.post(
                f"{self.host}/search/simple/",
                headers=self._headers,
                params={"query": query, "contextLength": context_length},
                verify=self.verify_ssl, timeout=15,
            )
            if resp.status_code == 200:
                return resp.json()
            return []
        except Exception as e:
            log.warning("Erro na busca Obsidian: %s", e)
            return []

    # ---- Listagem ----

    def listar_vault(self, pasta: str = "") -> List[str]:
        """Lista arquivos do vault (ou de uma pasta específica)."""
        try:
            path = f"/vault/{pasta}" if pasta else "/vault/"
            resp = _requests.get(
                f"{self.host}{path}",
                headers=self._headers,
                verify=self.verify_ssl, timeout=15,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data.get("files", [])
            return []
        except Exception as e:
            log.warning("Erro ao listar vault: %s", e)
            return []

    def ping(self) -> bool:
        """Verifica se o servidor Obsidian está ativo."""
        try:
            resp = _requests.get(
                f"{self.host}/",
                headers=self._headers,
                verify=self.verify_ssl, timeout=5,
            )
            return resp.status_code == 200
        except Exception:
            return False


class ObsidianAgent(AgenteBase):
    """
    Agente especializado em interação com o vault do Obsidian.

    Integra com a API REST do Obsidian e indexa o conteúdo do vault
    no ChromaDB para busca semântica persistente.

    Configuração (via config dict):
        obsidian_host   : URL da API (default: https://127.0.0.1:27124)
        obsidian_key    : API key do plugin Local REST API
        vault_pasta     : Pasta raiz do vault (default: "")
        auto_indexar    : Indexar vault ao inicializar (default: False)
        verify_ssl      : Verificar SSL (default: False para localhost)
    """

    tipo = TipoAgente.ESPECIALISTA
    capacidades = [
        "obsidian", "notas", "vault", "markdown",
        "conhecimento", "pesquisa", "escrita",
    ]

    SISTEMA_PROMPT = """Você é o DM-Orchestrator Obsidian Agent.
Você gerencia e explora um vault de conhecimento no Obsidian.
Pode criar, editar, buscar e conectar notas.

Diretrizes:
- Use formato Markdown limpo para todas as notas
- Crie links [[wikilink]] entre notas relacionadas
- Adicione tags relevantes (#tag) no frontmatter YAML
- Organize pelo princípio Zettelkasten quando possível
- Resuma informações de forma densa e útil
"""

    def __init__(self, nome: str = "obsidian_agent", **kwargs):
        super().__init__(nome, **kwargs)
        self._client: Optional[ObsidianClient] = None

    def inicializar(self) -> bool:
        host = self.config.get("obsidian_host", "https://127.0.0.1:27124")
        key = self.config.get("obsidian_key", "")
        verify = self.config.get("verify_ssl", False)

        self._client = ObsidianClient(host=host, api_key=key, verify_ssl=verify)

        if not self._client.ping():
            log.warning(
                "Obsidian Local REST API não acessível em '%s'. "
                "O agente funcionará em modo offline (sem acesso ao vault).", host
            )
            # Não bloqueia a inicialização — permite uso offline
        else:
            log.info("Obsidian API conectada: %s", host)

            if self.config.get("auto_indexar", False):
                self._indexar_vault()

        return super().inicializar()

    # -----------------------------------------------------------------------
    # Implementação principal
    # -----------------------------------------------------------------------

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        """
        Loop ReAct para tarefas Obsidian.

        Detecta automaticamente a intenção:
        - buscar / pesquisar → busca no vault
        - criar / escrever   → cria nota nova
        - editar / atualizar → atualiza nota existente
        - listar             → lista arquivos
        - indexar            → indexa vault no vetor DB
        - ler                → lê conteúdo de uma nota
        - conectar / link    → cria conexões entre notas
        """
        descricao = tarefa.descricao.lower()
        contexto = tarefa.contexto

        if any(k in descricao for k in ("indexar", "reindexar")):
            return self._acao_indexar()

        if any(k in descricao for k in ("listar", "lista", "arquivos")):
            return self._acao_listar(contexto)

        if any(k in descricao for k in ("ler", "abrir", "ver nota")):
            return self._acao_ler(tarefa)

        if any(k in descricao for k in ("criar", "nova nota", "escrever nota", "criar nota")):
            return self._acao_criar(tarefa)

        if any(k in descricao for k in ("editar", "atualizar", "modificar")):
            return self._acao_editar(tarefa)

        if any(k in descricao for k in ("buscar", "pesquisar", "encontrar")):
            return self._acao_buscar(tarefa)

        if any(k in descricao for k in ("conectar", "link", "relacionar")):
            return self._acao_criar_links(tarefa)

        # Fallback: usar modelo para decidir
        return self._acao_generica(tarefa)

    # -----------------------------------------------------------------------
    # Ações específicas
    # -----------------------------------------------------------------------

    def _acao_buscar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Busca notas relevantes no vault — semântica (vetorial) primeiro."""
        query = tarefa.contexto.get("query", tarefa.descricao)

        resultados: List[Dict[str, Any]] = []

        # 1. Busca semântica via memória vetorial
        if self.memoria and self.memoria.vetorial:
            try:
                resultados_vetoriais = self.memoria.vetorial.buscar(
                    query, colecao="vault", top_k=5
                )
                resultados.extend([
                    {
                        "fonte": "semantica",
                        "score": r["score"],
                        "caminho": r["metadata"].get("caminho", "?"),
                        "trecho": r["texto"][:300],
                    }
                    for r in resultados_vetoriais
                ])
            except Exception as e:
                log.debug("Busca vetorial vault: %s", e)

        # 2. Busca direta na API Obsidian
        if self._client:
            try:
                api_results = self._client.buscar(query)
                for r in api_results[:5]:
                    resultados.append({
                        "fonte": "obsidian_api",
                        "caminho": r.get("filename", "?"),
                        "trecho": r.get("context", ""),
                        "score": r.get("score", 0),
                    })
            except Exception as e:
                log.debug("Busca API Obsidian: %s", e)

        if not resultados:
            return ResultadoExecucao(
                sucesso=True,
                dados={"query": query, "resultados": [], "mensagem": "Nenhum resultado encontrado"},
                agente=self.nome,
            )

        # Sintetizar resultados com LLM
        if self.modelo:
            trechos = "\n\n".join(
                f"[{r['caminho']}] {r['trecho']}"
                for r in resultados[:5]
            )
            sintese = self._consultar_modelo(
                prompt=f"Baseando-se nos trechos do vault abaixo, responda: {tarefa.descricao}\n\n{trechos}",
                sistema=self.SISTEMA_PROMPT,
            )
        else:
            sintese = f"Encontrados {len(resultados)} resultados para '{query}'"

        self._adicionar_memoria(f"Busca vault: '{query}' → {len(resultados)} resultados")

        return ResultadoExecucao(
            sucesso=True,
            dados={
                "query": query,
                "resultados": resultados,
                "sintese": sintese,
            },
            agente=self.nome,
        )

    def _acao_criar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Cria uma nova nota no vault."""
        titulo = tarefa.contexto.get("titulo", "")
        conteudo = tarefa.contexto.get("conteudo", "")
        pasta = tarefa.contexto.get("pasta", "")
        tags = tarefa.contexto.get("tags", [])

        # Gerar conteúdo via LLM se não fornecido
        if not conteudo and self.modelo:
            conteudo = self._consultar_modelo(
                prompt=tarefa.descricao,
                sistema=self.SISTEMA_PROMPT,
            )

        if not titulo:
            # Extrair título da primeira linha do conteúdo
            linhas = conteudo.split("\n")
            for linha in linhas:
                limpa = linha.strip().lstrip("#").strip()
                if limpa:
                    titulo = limpa[:60]
                    break
            if not titulo:
                titulo = f"Nota_{int(time.time())}"

        # Sanitizar nome do arquivo
        titulo_arquivo = re.sub(r'[<>:"/\\|?*]', "_", titulo)
        caminho = f"{pasta}/{titulo_arquivo}.md" if pasta else f"{titulo_arquivo}.md"

        # Frontmatter YAML
        data_hoje = datetime.now().strftime("%Y-%m-%d")
        tags_yaml = ", ".join(f'"{t}"' for t in tags) if tags else ""
        frontmatter = f"""---
title: "{titulo}"
date: {data_hoje}
tags: [{tags_yaml}]
created_by: dm-orchestrator
---

"""
        conteudo_final = frontmatter + conteudo

        sucesso = False
        if self._client:
            sucesso = self._client.criar_nota(caminho, conteudo_final)

        # Indexar no vetor DB
        if sucesso and self.memoria and self.memoria.vetorial:
            try:
                self.memoria.vetorial.adicionar(
                    texto=conteudo_final,
                    colecao="vault",
                    metadata={"caminho": caminho, "titulo": titulo},
                    origem=self.nome,
                    id_externo=caminho.replace("/", "_").replace(".", "_"),
                )
            except Exception as e:
                log.debug("Erro ao indexar nota criada: %s", e)

        self._adicionar_memoria(f"Nota criada: {caminho}")
        return ResultadoExecucao(
            sucesso=sucesso,
            dados={"caminho": caminho, "titulo": titulo, "conteudo": conteudo_final},
            agente=self.nome,
            erro=None if sucesso else "Falha ao criar nota (Obsidian API indisponível)",
        )

    def _acao_ler(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Lê o conteúdo de uma nota."""
        caminho = tarefa.contexto.get("caminho", "")
        if not caminho:
            # Tentar extrair do texto da tarefa
            match = re.search(r'"([^"]+\.md)"', tarefa.descricao)
            if match:
                caminho = match.group(1)

        if not caminho:
            return ResultadoExecucao(
                sucesso=False,
                erro="Caminho da nota não especificado",
                agente=self.nome,
            )

        conteudo = None
        if self._client:
            conteudo = self._client.ler_nota(caminho)

        if conteudo is None:
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Nota '{caminho}' não encontrada",
                agente=self.nome,
            )

        return ResultadoExecucao(
            sucesso=True,
            dados={"caminho": caminho, "conteudo": conteudo},
            agente=self.nome,
        )

    def _acao_editar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Edita uma nota existente."""
        caminho = tarefa.contexto.get("caminho", "")
        novo_conteudo = tarefa.contexto.get("conteudo", "")
        modo = tarefa.contexto.get("modo", "substituir")  # substituir | adicionar

        if not caminho or not novo_conteudo:
            return ResultadoExecucao(
                sucesso=False,
                erro="'caminho' e 'conteudo' são obrigatórios para editar",
                agente=self.nome,
            )

        sucesso = False
        if self._client:
            if modo == "adicionar":
                sucesso = self._client.adicionar_ao_fim(caminho, novo_conteudo)
            else:
                sucesso = self._client.atualizar_nota(caminho, novo_conteudo)

        # Re-indexar no vetor DB
        if sucesso and self.memoria and self.memoria.vetorial:
            try:
                self.memoria.vetorial.adicionar(
                    texto=novo_conteudo,
                    colecao="vault",
                    metadata={"caminho": caminho},
                    origem=self.nome,
                    id_externo=caminho.replace("/", "_").replace(".", "_"),
                )
            except Exception:
                pass

        return ResultadoExecucao(
            sucesso=sucesso,
            dados={"caminho": caminho, "modo": modo},
            agente=self.nome,
        )

    def _acao_listar(self, contexto: Dict[str, Any]) -> ResultadoExecucao:
        """Lista arquivos do vault."""
        pasta = contexto.get("pasta", "")
        arquivos: List[str] = []

        if self._client:
            arquivos = self._client.listar_vault(pasta)

        return ResultadoExecucao(
            sucesso=True,
            dados={
                "pasta": pasta or "/",
                "total": len(arquivos),
                "arquivos": arquivos[:100],  # Limitar resposta
            },
            agente=self.nome,
        )

    def _acao_criar_links(self, tarefa: Tarefa) -> ResultadoExecucao:
        """
        Cria links entre notas relacionadas.

        Usa busca semântica para identificar notas com conteúdo similar
        e adiciona links [[wikilink]] às notas fonte.
        """
        nota_origem = tarefa.contexto.get("nota_origem", "")
        if not nota_origem:
            return ResultadoExecucao(
                sucesso=False,
                erro="'nota_origem' não especificado",
                agente=self.nome,
            )

        # Ler nota de origem
        conteudo_origem = None
        if self._client:
            conteudo_origem = self._client.ler_nota(nota_origem)

        if not conteudo_origem:
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Não foi possível ler '{nota_origem}'",
                agente=self.nome,
            )

        # Buscar notas relacionadas
        notas_relacionadas: List[str] = []
        if self.memoria and self.memoria.vetorial:
            resultados = self.memoria.vetorial.buscar(
                conteudo_origem[:500], colecao="vault", top_k=5
            )
            notas_relacionadas = [
                r["metadata"].get("caminho", "")
                for r in resultados
                if r["metadata"].get("caminho", "") != nota_origem
                and r["score"] > 0.5
            ]

        if not notas_relacionadas:
            return ResultadoExecucao(
                sucesso=True,
                dados={"nota_origem": nota_origem, "links_criados": 0},
                agente=self.nome,
            )

        # Adicionar links ao final da nota
        nomes_notas = [
            Path(n).stem for n in notas_relacionadas if n
        ]
        secao_links = "\n\n## Notas Relacionadas\n" + "\n".join(
            f"- [[{nome}]]" for nome in nomes_notas
        )

        sucesso = False
        if self._client:
            sucesso = self._client.adicionar_ao_fim(nota_origem, secao_links)

        return ResultadoExecucao(
            sucesso=sucesso,
            dados={
                "nota_origem": nota_origem,
                "links_criados": len(nomes_notas),
                "notas_linkadas": nomes_notas,
            },
            agente=self.nome,
        )

    def _acao_indexar(self) -> ResultadoExecucao:
        """Indexa todas as notas do vault no banco vetorial."""
        if not self._client:
            return ResultadoExecucao(
                sucesso=False,
                erro="Obsidian API não disponível",
                agente=self.nome,
            )
        return ResultadoExecucao(
            sucesso=True,
            dados={"indexadas": self._indexar_vault()},
            agente=self.nome,
        )

    def _acao_generica(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Usa o modelo para decidir o que fazer."""
        if not self.modelo:
            return ResultadoExecucao(
                sucesso=False,
                erro="Modelo não configurado para ação genérica",
                agente=self.nome,
            )

        resposta = self._consultar_modelo(
            prompt=tarefa.descricao,
            sistema=self.SISTEMA_PROMPT,
        )
        self._adicionar_memoria(f"Obsidian ação genérica: {tarefa.descricao[:60]}")
        return ResultadoExecucao(
            sucesso=True,
            dados={"resposta": resposta},
            agente=self.nome,
        )

    # -----------------------------------------------------------------------
    # Indexação do vault
    # -----------------------------------------------------------------------

    def _indexar_vault(self, pasta: str = "") -> int:
        """
        Indexa todas as notas Markdown do vault no banco vetorial.

        Retorna o número de notas indexadas.
        """
        if not self._client or not (self.memoria and self.memoria.vetorial):
            log.warning("Indexação impossível: API ou memória vetorial indisponível")
            return 0

        arquivos = [
            f for f in self._client.listar_vault(pasta)
            if f.endswith(".md")
        ]
        log.info("Iniciando indexação do vault: %d notas .md encontradas", len(arquivos))

        indexadas = 0
        for caminho in arquivos:
            try:
                conteudo = self._client.ler_nota(caminho)
                if not conteudo:
                    continue

                titulo = Path(caminho).stem
                self.memoria.vetorial.adicionar(
                    texto=conteudo[:4000],
                    colecao="vault",
                    metadata={"caminho": caminho, "titulo": titulo},
                    origem="vault_indexer",
                    id_externo=caminho.replace("/", "_").replace(".", "_"),
                )
                indexadas += 1

            except Exception as e:
                log.debug("Erro ao indexar '%s': %s", caminho, e)

        log.info("Vault indexado: %d/%d notas", indexadas, len(arquivos))
        return indexadas
