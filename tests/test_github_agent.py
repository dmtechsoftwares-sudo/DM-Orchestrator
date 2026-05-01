"""
Testes — dm_orchestrator.agents.github_agent
"""
import pytest
from unittest.mock import MagicMock, patch

from dm_orchestrator.core.types import Tarefa
from dm_orchestrator.agents.github_agent import GitHubAgent


# ===========================================================================
# Fixtures
# ===========================================================================

@pytest.fixture
def agent():
    """Agente GitHub com token de teste."""
    return GitHubAgent(nome="github_test", token="ghp_test_token", owner_padrao="test-org")


# ===========================================================================
# Inicialização e metadados
# ===========================================================================

class TestGitHubAgentInit:

    def test_capacidades(self, agent):
        assert "github" in agent.capacidades
        assert "issues" in agent.capacidades
        assert "pull_requests" in agent.capacidades

    def test_inicializar(self, agent):
        assert agent.inicializar() is True

    def test_token_de_env(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_from_env")
        a = GitHubAgent(nome="env_agent")
        assert a._token == "ghp_from_env"

    def test_owner_de_env(self, monkeypatch):
        monkeypatch.setenv("GITHUB_OWNER", "env-org")
        a = GitHubAgent(nome="env_agent")
        assert a._owner_padrao == "env-org"


# ===========================================================================
# _resolver_repo
# ===========================================================================

class TestResolverRepo:

    def test_owner_barra_nome(self, agent):
        owner, nome = agent._resolver_repo("minha-org/meu-repo")
        assert owner == "minha-org"
        assert nome == "meu-repo"

    def test_apenas_nome_usa_owner_padrao(self, agent):
        owner, nome = agent._resolver_repo("meu-repo")
        assert owner == "test-org"
        assert nome == "meu-repo"

    def test_sem_owner_lanca_erro(self):
        a = GitHubAgent(nome="sem_owner", owner_padrao="")
        from dm_orchestrator.agents.github_agent import _GitHubErro
        with pytest.raises(_GitHubErro, match="owner"):
            a._resolver_repo("meu-repo")


# ===========================================================================
# Operação desconhecida
# ===========================================================================

class TestOperacaoDesconhecida:

    def test_operacao_invalida(self, agent):
        agent.inicializar()
        tarefa = Tarefa(
            descricao="Operação inválida",
            contexto={"operacao": "nao_existe"}
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is False
        assert "desconhecida" in resultado.erro.lower()


# ===========================================================================
# Operações que requerem "repo"
# ===========================================================================

class TestRequerRepo:

    @pytest.mark.parametrize("operacao", [
        "criar_issue", "listar_issues", "criar_pr",
        "listar_prs", "info_repo", "criar_comentario",
    ])
    def test_sem_repo_retorna_erro(self, agent, operacao):
        agent.inicializar()
        tarefa = Tarefa(
            descricao="Teste",
            contexto={"operacao": operacao}  # sem "repo"
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is False
        assert "repo" in resultado.erro.lower()


# ===========================================================================
# criar_issue — mock HTTP
# ===========================================================================

class TestCriarIssue:

    def _mock_post(self, agent, resposta: dict):
        agent._post = MagicMock(return_value=resposta)

    def test_criar_issue_sucesso(self, agent):
        agent.inicializar()
        self._mock_post(agent, {
            "number": 42,
            "html_url": "https://github.com/test-org/repo/issues/42",
            "title": "Bug: falha",
            "state": "open",
            "created_at": "2024-01-01T00:00:00Z",
        })

        tarefa = Tarefa(
            descricao="Criar issue",
            contexto={
                "operacao": "criar_issue",
                "repo": "test-org/test-repo",
                "titulo": "Bug: falha",
                "corpo": "Descrição do bug",
            }
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is True
        assert resultado.dados["numero"] == 42
        assert "html_url" not in resultado.dados or resultado.dados.get("url")

    def test_criar_issue_sem_titulo(self, agent):
        agent.inicializar()
        tarefa = Tarefa(
            descricao="Criar issue sem titulo",
            contexto={
                "operacao": "criar_issue",
                "repo": "test-org/test-repo",
                # sem "titulo"
            }
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is False
        assert "titulo" in resultado.erro.lower()

    def test_criar_issue_api_error(self, agent):
        agent.inicializar()
        from dm_orchestrator.agents.github_agent import _GitHubErro

        def mock_post(*args, **kwargs):
            raise _GitHubErro("GitHub API erro 422: Validation Failed")

        agent._post = mock_post

        tarefa = Tarefa(
            descricao="Criar issue",
            contexto={
                "operacao": "criar_issue",
                "repo": "test-org/test-repo",
                "titulo": "Bug",
            }
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is False
        assert "422" in resultado.erro


# ===========================================================================
# listar_issues — mock HTTP
# ===========================================================================

class TestListarIssues:

    def test_listar_issues(self, agent):
        agent.inicializar()
        agent._get = MagicMock(return_value=[
            {
                "number": 1,
                "title": "Issue 1",
                "state": "open",
                "user": {"login": "user1"},
                "labels": [{"name": "bug"}],
                "html_url": "https://github.com/...",
                "created_at": "2024-01-01T00:00:00Z",
            }
        ])

        tarefa = Tarefa(
            descricao="Listar issues",
            contexto={"operacao": "listar_issues", "repo": "test-org/test-repo"}
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is True
        assert len(resultado.dados) == 1
        assert resultado.dados[0]["numero"] == 1


# ===========================================================================
# buscar_codigo
# ===========================================================================

class TestBuscarCodigo:

    def test_buscar_sem_query(self, agent):
        agent.inicializar()
        tarefa = Tarefa(
            descricao="Buscar código",
            contexto={"operacao": "buscar_codigo"}  # sem query
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is False
        assert "query" in resultado.erro.lower()

    def test_buscar_com_query(self, agent):
        agent.inicializar()
        agent._get = MagicMock(return_value={
            "total_count": 2,
            "items": [
                {
                    "repository": {"full_name": "org/repo"},
                    "path": "src/main.py",
                    "html_url": "https://github.com/...",
                    "score": 1.0,
                }
            ]
        })

        tarefa = Tarefa(
            descricao="Buscar código",
            contexto={"operacao": "buscar_codigo", "query": "def executar language:python"}
        )
        resultado = agent.executar(tarefa)
        assert resultado.sucesso is True
        assert resultado.dados["total"] == 2
        assert len(resultado.dados["resultados"]) == 1


# ===========================================================================
# _checar_resposta
# ===========================================================================

class TestChecarResposta:

    def test_resposta_200_ok(self):
        resp = MagicMock()
        resp.status_code = 200
        GitHubAgent._checar_resposta(resp)  # Não deve lançar

    def test_resposta_404_lanca_erro(self):
        from dm_orchestrator.agents.github_agent import _GitHubErro
        resp = MagicMock()
        resp.status_code = 404
        resp.json.return_value = {"message": "Not Found"}
        resp.text = "Not Found"
        with pytest.raises(_GitHubErro, match="404"):
            GitHubAgent._checar_resposta(resp)

    def test_resposta_401_lanca_erro(self):
        from dm_orchestrator.agents.github_agent import _GitHubErro
        resp = MagicMock()
        resp.status_code = 401
        resp.json.return_value = {"message": "Bad credentials"}
        resp.text = "Bad credentials"
        with pytest.raises(_GitHubErro, match="401"):
            GitHubAgent._checar_resposta(resp)
