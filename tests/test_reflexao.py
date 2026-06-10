"""
Testes — dm_orchestrator.execution.reflexao
"""
import pytest
from unittest.mock import MagicMock

from dm_orchestrator.execution.reflexao import LoopAutoReflexao, ResultadoReflexao


# ===========================================================================
# Fixtures
# ===========================================================================

def _modelo_mock(resposta_json: str):
    modelo = MagicMock()
    modelo.completar.return_value = {"conteudo": resposta_json}
    return modelo


RESULTADOS_SUCESSO = {
    "pesquisa": {"sucesso": True, "dados": "resultado da pesquisa"},
    "sintese": {"sucesso": True, "dados": "texto sintetizado"},
}

RESULTADOS_FALHA = {
    "pesquisa": {"sucesso": False, "erro": "timeout na busca"},
    "sintese": {"sucesso": False, "erro": "sem dados para sintetizar"},
}

RESULTADOS_PARCIAL = {
    "pesquisa": {"sucesso": True, "dados": "resultado da pesquisa"},
    "sintese": {"sucesso": False, "erro": "modelo fora do ar"},
}


# ===========================================================================
# ResultadoReflexao
# ===========================================================================

class TestResultadoReflexao:

    def test_to_dict(self):
        res = ResultadoReflexao(
            satisfeito=True,
            score=0.9,
            avaliacao="Objetivo atingido",
            lacunas=[],
            acoes_sugeridas=[],
            ciclo=1,
            usou_llm=False,
        )
        d = res.to_dict()
        assert d["satisfeito"] is True
        assert d["score"] == 0.9
        assert d["ciclo"] == 1
        assert "avaliacao" in d


# ===========================================================================
# LoopAutoReflexao — heurística (sem LLM)
# ===========================================================================

class TestLoopAutoReflexaoHeuristica:

    @pytest.fixture
    def loop(self):
        return LoopAutoReflexao(modelo=None, max_ciclos=2, score_minimo=0.7)

    def test_todos_sucesso(self, loop):
        res = loop.avaliar("objetivo qualquer", RESULTADOS_SUCESSO)
        assert res.score == pytest.approx(1.0)
        assert res.satisfeito is True
        assert res.usou_llm is False

    def test_todos_falha(self, loop):
        res = loop.avaliar("objetivo qualquer", RESULTADOS_FALHA)
        assert res.score == pytest.approx(0.0)
        assert res.satisfeito is False
        assert len(res.lacunas) == 2

    def test_parcial(self, loop):
        res = loop.avaliar("objetivo qualquer", RESULTADOS_PARCIAL)
        assert res.score == pytest.approx(0.5)
        assert res.satisfeito is False  # score_minimo=0.7

    def test_vazio(self, loop):
        res = loop.avaliar("objetivo", {})
        assert res.score == pytest.approx(0.0)
        assert res.satisfeito is False

    def test_ciclo_registrado(self, loop):
        res = loop.avaliar("objetivo", RESULTADOS_SUCESSO, ciclo=3)
        assert res.ciclo == 3

    def test_lacunas_geram_acoes(self, loop):
        res = loop.avaliar("objetivo", RESULTADOS_FALHA)
        assert len(res.acoes_sugeridas) == len(res.lacunas)

    def test_precisa_replanejar_true(self, loop):
        """Deve replanejar quando score < minimo e ciclo < max."""
        res = ResultadoReflexao(
            satisfeito=False, score=0.3, ciclo=1,
            acoes_sugeridas=["ação 1"]
        )
        assert loop.precisa_replanejar(res) is True

    def test_precisa_replanejar_false_satisfeito(self, loop):
        """Não deve replanejar quando satisfeito."""
        res = ResultadoReflexao(satisfeito=True, score=1.0, ciclo=1)
        assert loop.precisa_replanejar(res) is False

    def test_precisa_replanejar_false_ultimo_ciclo(self, loop):
        """Não deve replanejar quando atingiu max_ciclos."""
        res = ResultadoReflexao(
            satisfeito=False, score=0.3, ciclo=2,
            acoes_sugeridas=["ação 1"]
        )
        assert loop.precisa_replanejar(res) is False

    def test_precisa_replanejar_false_score_ok(self, loop):
        """Não deve replanejar quando score >= score_minimo."""
        res = ResultadoReflexao(
            satisfeito=False, score=0.8, ciclo=1,
            acoes_sugeridas=["ação 1"]
        )
        assert loop.precisa_replanejar(res) is False


# ===========================================================================
# LoopAutoReflexao — com LLM mock
# ===========================================================================

class TestLoopAutoReflexaoComLLM:

    def test_avaliacao_satisfeita(self):
        json_resp = """{
            "satisfeito": true,
            "score": 0.95,
            "avaliacao": "Objetivo plenamente atingido",
            "lacunas": [],
            "acoes_sugeridas": []
        }"""
        loop = LoopAutoReflexao(modelo=_modelo_mock(json_resp))
        res = loop.avaliar("objetivo", RESULTADOS_SUCESSO)
        assert res.satisfeito is True
        assert res.score == pytest.approx(0.95)
        assert res.usou_llm is True

    def test_avaliacao_insatisfeita_com_lacunas(self):
        json_resp = """{
            "satisfeito": false,
            "score": 0.4,
            "avaliacao": "Faltou análise quantitativa",
            "lacunas": ["análise quantitativa", "comparação"],
            "acoes_sugeridas": ["Analisar números", "Comparar resultados"]
        }"""
        loop = LoopAutoReflexao(modelo=_modelo_mock(json_resp))
        res = loop.avaliar("objetivo", RESULTADOS_PARCIAL)
        assert res.satisfeito is False
        assert len(res.lacunas) == 2
        assert len(res.acoes_sugeridas) == 2

    def test_json_em_markdown_llm(self):
        """JSON em bloco markdown deve ser extraído."""
        json_resp = """Aqui está a avaliação:\n```json\n{
            "satisfeito": true,
            "score": 0.8,
            "avaliacao": "Ok",
            "lacunas": [],
            "acoes_sugeridas": []
        }\n```"""
        loop = LoopAutoReflexao(modelo=_modelo_mock(json_resp))
        res = loop.avaliar("objetivo", RESULTADOS_SUCESSO)
        assert res.satisfeito is True

    def test_llm_falha_usa_heuristica(self):
        """Falha no LLM deve usar fallback heurístico."""
        modelo = MagicMock()
        modelo.completar.side_effect = ConnectionError("LLM down")

        loop = LoopAutoReflexao(modelo=modelo)
        res = loop.avaliar("objetivo", RESULTADOS_SUCESSO)
        assert res.usou_llm is False
        assert res.score == pytest.approx(1.0)

    def test_llm_json_invalido_usa_heuristica(self):
        """JSON inválido do LLM deve usar heurística."""
        loop = LoopAutoReflexao(modelo=_modelo_mock("Não sou JSON"))
        res = loop.avaliar("objetivo", RESULTADOS_SUCESSO)
        assert res.usou_llm is False
