#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Agente GitHub
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Agente especializado em interagir com o GitHub via API REST.
#
# Operações suportadas (via contexto["operacao"]):
#   - listar_repos       : lista repositórios do usuário/org
#   - criar_issue        : cria uma issue (requer repo, titulo, corpo)
#   - listar_issues      : lista issues de um repositório
#   - criar_pr           : cria um pull request (requer repo, titulo, head, base, corpo)
#   - listar_prs         : lista pull requests de um repositório
#   - buscar_codigo      : busca código no GitHub (requer query)
#   - info_repo          : retorna informações de um repositório (requer repo)
#   - criar_comentario   : comenta em uma issue/pr (requer repo, numero, corpo)
#
# Autenticação: variável de ambiente GITHUB_TOKEN
# Dono padrão: variável de ambiente GITHUB_OWNER
# =============================================================================

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import ResultadoExecucao, Tarefa, TipoAgente
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

_API_BASE = "https://api.github.com"

# Operações que necessitam de campo "repo" no contexto
_REQUER_REPO = {
    "criar_issue", "listar_issues", "criar_pr", "listar_prs",
    "info_repo", "criar_comentario",
}


class GitHubAgent(AgenteBase):
    """
    Agente especializado em operações GitHub via API REST.

    Não requer instalação de bibliotecas externas além de ``requests``
    (já dependência obrigatória do projeto).

    Configuração::

        # .env ou variáveis de ambiente
        GITHUB_TOKEN=ghp_xxxx
        GITHUB_OWNER=minha-org          # dono padrão para repos sem owner/ prefixo

    Exemplos de uso::

        tarefa = Tarefa(
            descricao="Criar issue de bug",
            contexto={
                "operacao": "criar_issue",
                "repo": "minha-org/meu-repo",
                "titulo": "Bug: falha no login",
                "corpo": "Descrição detalhada do bug...",
                "labels": ["bug", "priority:high"],
            }
        )
    """

    tipo = TipoAgente.ESPECIALISTA
    capacidades = [
        "github", "issues", "pull_requests", "code_review",
        "repositorios", "git",
    ]

    def __init__(
        self,
        nome: str = "github_agent",
        token: Optional[str] = None,
        owner_padrao: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(nome=nome, **kwargs)
        self._token = token or os.environ.get("GITHUB_TOKEN", "")
        self._owner_padrao = owner_padrao or os.environ.get("GITHUB_OWNER", "")

    # -----------------------------------------------------------------------
    # Interface do agente
    # -----------------------------------------------------------------------

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        operacao = tarefa.contexto.get("operacao", "info_repo")

        if operacao in _REQUER_REPO and not tarefa.contexto.get("repo"):
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Operação '{operacao}' requer contexto['repo'] = 'owner/nome'",
                agente=self.nome,
            )

        handler = {
            "listar_repos": self._listar_repos,
            "criar_issue": self._criar_issue,
            "listar_issues": self._listar_issues,
            "criar_pr": self._criar_pr,
            "listar_prs": self._listar_prs,
            "buscar_codigo": self._buscar_codigo,
            "info_repo": self._info_repo,
            "criar_comentario": self._criar_comentario,
        }.get(operacao)

        if handler is None:
            return ResultadoExecucao(
                sucesso=False,
                erro=(
                    f"Operação desconhecida: '{operacao}'. "
                    f"Disponíveis: {sorted(_REQUER_REPO | {'listar_repos', 'buscar_codigo'})}"
                ),
                agente=self.nome,
            )

        try:
            dados = handler(tarefa.contexto)
            self._adicionar_memoria(f"GitHub {operacao}: {str(dados)[:100]}")
            return ResultadoExecucao(sucesso=True, dados=dados, agente=self.nome)
        except _GitHubErro as e:
            return ResultadoExecucao(sucesso=False, erro=str(e), agente=self.nome)

    # -----------------------------------------------------------------------
    # Operações
    # -----------------------------------------------------------------------

    def _listar_repos(self, ctx: Dict[str, Any]) -> List[Dict]:
        """Lista repositórios do usuário/organização autenticado."""
        owner = ctx.get("owner") or self._owner_padrao
        if owner:
            url = f"{_API_BASE}/orgs/{owner}/repos"
        else:
            url = f"{_API_BASE}/user/repos"

        params = {
            "per_page": ctx.get("per_page", 30),
            "sort": ctx.get("sort", "updated"),
        }
        items = self._get(url, params=params)
        return [
            {
                "nome": r["full_name"],
                "descricao": r.get("description") or "",
                "privado": r.get("private", False),
                "stars": r.get("stargazers_count", 0),
                "url": r.get("html_url", ""),
                "linguagem": r.get("language") or "",
                "atualizado_em": r.get("updated_at", ""),
            }
            for r in items
        ]

    def _info_repo(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """Retorna informações detalhadas de um repositório."""
        owner, nome = self._resolver_repo(ctx["repo"])
        data = self._get(f"{_API_BASE}/repos/{owner}/{nome}")
        return {
            "nome_completo": data.get("full_name"),
            "descricao": data.get("description") or "",
            "stars": data.get("stargazers_count", 0),
            "forks": data.get("forks_count", 0),
            "issues_abertas": data.get("open_issues_count", 0),
            "linguagem_principal": data.get("language") or "",
            "visibilidade": "privado" if data.get("private") else "público",
            "url": data.get("html_url", ""),
            "clone_url": data.get("clone_url", ""),
            "branch_padrao": data.get("default_branch", "main"),
        }

    def _criar_issue(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """Cria uma issue no repositório."""
        owner, nome = self._resolver_repo(ctx["repo"])
        titulo = ctx.get("titulo") or ctx.get("title", "")
        if not titulo:
            raise _GitHubErro("criar_issue requer contexto['titulo']")

        payload: Dict[str, Any] = {
            "title": titulo,
            "body": ctx.get("corpo") or ctx.get("body", ""),
        }
        if ctx.get("labels"):
            payload["labels"] = ctx["labels"]
        if ctx.get("assignees"):
            payload["assignees"] = ctx["assignees"]
        if ctx.get("milestone"):
            payload["milestone"] = ctx["milestone"]

        data = self._post(f"{_API_BASE}/repos/{owner}/{nome}/issues", payload)
        return {
            "numero": data.get("number"),
            "url": data.get("html_url", ""),
            "titulo": data.get("title", ""),
            "estado": data.get("state", ""),
            "criado_em": data.get("created_at", ""),
        }

    def _listar_issues(self, ctx: Dict[str, Any]) -> List[Dict]:
        """Lista issues de um repositório."""
        owner, nome = self._resolver_repo(ctx["repo"])
        params = {
            "state": ctx.get("state", "open"),
            "per_page": ctx.get("per_page", 20),
            "labels": ",".join(ctx["labels"]) if ctx.get("labels") else None,
        }
        # Remover parâmetros None
        params = {k: v for k, v in params.items() if v is not None}
        items = self._get(f"{_API_BASE}/repos/{owner}/{nome}/issues", params=params)
        return [
            {
                "numero": i.get("number"),
                "titulo": i.get("title", ""),
                "estado": i.get("state", ""),
                "autor": i.get("user", {}).get("login", ""),
                "labels": [lbl["name"] for lbl in i.get("labels", [])],
                "url": i.get("html_url", ""),
                "criado_em": i.get("created_at", ""),
            }
            for i in items
            if not i.get("pull_request")  # Excluir PRs listados como issues
        ]

    def _criar_pr(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """Cria um pull request."""
        owner, nome = self._resolver_repo(ctx["repo"])
        titulo = ctx.get("titulo") or ctx.get("title", "")
        head = ctx.get("head", "")
        base = ctx.get("base", "main")

        if not titulo:
            raise _GitHubErro("criar_pr requer contexto['titulo']")
        if not head:
            raise _GitHubErro("criar_pr requer contexto['head'] (branch de origem)")

        payload: Dict[str, Any] = {
            "title": titulo,
            "body": ctx.get("corpo") or ctx.get("body", ""),
            "head": head,
            "base": base,
            "draft": ctx.get("draft", False),
        }
        data = self._post(f"{_API_BASE}/repos/{owner}/{nome}/pulls", payload)
        return {
            "numero": data.get("number"),
            "url": data.get("html_url", ""),
            "titulo": data.get("title", ""),
            "estado": data.get("state", ""),
            "draft": data.get("draft", False),
            "head": data.get("head", {}).get("ref", ""),
            "base": data.get("base", {}).get("ref", ""),
            "criado_em": data.get("created_at", ""),
        }

    def _listar_prs(self, ctx: Dict[str, Any]) -> List[Dict]:
        """Lista pull requests de um repositório."""
        owner, nome = self._resolver_repo(ctx["repo"])
        params = {
            "state": ctx.get("state", "open"),
            "per_page": ctx.get("per_page", 20),
        }
        items = self._get(f"{_API_BASE}/repos/{owner}/{nome}/pulls", params=params)
        return [
            {
                "numero": pr.get("number"),
                "titulo": pr.get("title", ""),
                "estado": pr.get("state", ""),
                "autor": pr.get("user", {}).get("login", ""),
                "draft": pr.get("draft", False),
                "head": pr.get("head", {}).get("ref", ""),
                "base": pr.get("base", {}).get("ref", ""),
                "url": pr.get("html_url", ""),
                "criado_em": pr.get("created_at", ""),
            }
            for pr in items
        ]

    def _buscar_codigo(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """Busca código no GitHub via search API."""
        query = ctx.get("query", "")
        if not query:
            raise _GitHubErro("buscar_codigo requer contexto['query']")

        params = {
            "q": query,
            "per_page": ctx.get("per_page", 10),
        }
        data = self._get(f"{_API_BASE}/search/code", params=params)
        items = data.get("items", []) if isinstance(data, dict) else data
        return {
            "total": data.get("total_count", len(items)) if isinstance(data, dict) else len(items),
            "resultados": [
                {
                    "repo": item.get("repository", {}).get("full_name", ""),
                    "caminho": item.get("path", ""),
                    "url": item.get("html_url", ""),
                    "score": item.get("score", 0),
                }
                for item in items
            ],
        }

    def _criar_comentario(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """Cria um comentário em uma issue ou PR."""
        owner, nome = self._resolver_repo(ctx["repo"])
        numero = ctx.get("numero")
        corpo = ctx.get("corpo") or ctx.get("body", "")

        if not numero:
            raise _GitHubErro("criar_comentario requer contexto['numero']")
        if not corpo:
            raise _GitHubErro("criar_comentario requer contexto['corpo']")

        data = self._post(
            f"{_API_BASE}/repos/{owner}/{nome}/issues/{numero}/comments",
            {"body": corpo},
        )
        return {
            "id": data.get("id"),
            "url": data.get("html_url", ""),
            "criado_em": data.get("created_at", ""),
        }

    # -----------------------------------------------------------------------
    # HTTP helpers
    # -----------------------------------------------------------------------

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _get(self, url: str, params: Optional[Dict] = None) -> Any:
        import requests
        resp = requests.get(url, headers=self._headers(), params=params, timeout=30)
        self._checar_resposta(resp)
        return resp.json()

    def _post(self, url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        import requests
        resp = requests.post(url, headers=self._headers(), json=payload, timeout=30)
        self._checar_resposta(resp)
        return resp.json()

    @staticmethod
    def _checar_resposta(resp: Any) -> None:
        if resp.status_code >= 400:
            try:
                msg = resp.json().get("message", resp.text[:200])
            except Exception:
                msg = resp.text[:200]
            raise _GitHubErro(
                f"GitHub API erro {resp.status_code}: {msg}"
            )

    def _resolver_repo(self, repo: str) -> tuple[str, str]:
        """
        Resolve 'owner/nome' ou 'nome' (usa owner_padrao).

        Returns:
            Tupla (owner, nome).

        Raises:
            _GitHubErro: se não for possível determinar o owner.
        """
        if "/" in repo:
            partes = repo.split("/", 1)
            return partes[0], partes[1]
        if self._owner_padrao:
            return self._owner_padrao, repo
        raise _GitHubErro(
            f"Não foi possível determinar o owner para o repositório '{repo}'. "
            "Forneça 'owner/repo' ou defina GITHUB_OWNER no ambiente."
        )


# ---------------------------------------------------------------------------
# Exceção interna
# ---------------------------------------------------------------------------

class _GitHubErro(Exception):
    """Erro ao chamar a API do GitHub."""
