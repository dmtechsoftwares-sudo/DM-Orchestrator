"""
Testes — dm_orchestrator.planning.planejador_llm
"""
import pytest
from unittest.mock import MagicMock

from dm_orchestrator.core.types import Tarefa, DependenciaCicloErro
from dm_orchestrator.planning.planejador import DecompositorTarefas, PlanoExecucao
from dm_orchestrator.planning.planejador_llm import PlanejadorLLM


# ===========================================================================
# Fixtures
# ===========================================================================

def _modelo_mock(resposta_json: str):
    """Cria um AdaptadorModelo falso que retorna JSON fixo."""
    modelo = MagicMock()
    modelo.nome = "mock-model"
    modelo.completar.return_value = {"conteudo": resposta_json}
    return modelo


# ===========================================================================
# PlanejadorLLM — sem modelo (fallback)
# ===========================================================================

class TestPlanejadorLLMSemModelo:

    def test_sem_modelo_usa_fallback(self):
        """Sem modelo configurado, deve usar DecompositorTarefas."""
        planejador = PlanejadorLLM(modelo=None)
        tarefa = Tarefa(descricao="Pesquise e resuma Python")
        plano = planejador.decompor(tarefa)
        assert isinstance(plano, PlanoExecucao)
        assert plano.total_sub_tarefas >= 1

    def test_fallback_customizado(self):
        """Deve aceitar um fallback customizado."""
        fallback = DecompositorTarefas()
        planejador = PlanejadorLLM(modelo=None, fallback=fallback)
        tarefa = Tarefa(descricao="Tarefa simples")
        plano = planejador.decompor(tarefa)
        assert plano is not None


# ===========================================================================
# PlanejadorLLM — com modelo mock
# ===========================================================================

class TestPlanejadorLLMComModelo:

    def test_decompor_json_valido(self):
        """JSON válido retornado pelo LLM deve gerar plano correto."""
        json_resp = """[
            {"id": "t1", "descricao": "Pesquisar Python", "tipo": "pesquisa", "dependencias": []},
            {"id": "t2", "descricao": "Resumir resultados", "tipo": "resumo", "dependencias": ["t1"]}
        ]"""
        modelo = _modelo_mock(json_resp)
        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Pesquise e resuma Python")

        plano = planejador.decompor(tarefa)

        assert plano.total_sub_tarefas == 2
        assert plano.estrategia == "llm"
        assert plano.metadata["planejador"] == "llm"

    def test_decompor_json_em_markdown(self):
        """JSON dentro de bloco markdown deve ser extraído corretamente."""
        json_resp = """Claro! Aqui está o plano:\n```json\n[
            {"id": "t1", "descricao": "Etapa 1", "tipo": "geral", "dependencias": []}
        ]\n```"""
        modelo = _modelo_mock(json_resp)
        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Fazer algo")

        plano = planejador.decompor(tarefa)
        assert plano.total_sub_tarefas == 1

    def test_decompor_json_invalido_usa_fallback(self):
        """JSON inválido deve acionar o fallback regex."""
        modelo = _modelo_mock("Isso não é JSON válido!")
        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Pesquise e resuma Python")

        plano = planejador.decompor(tarefa)
        # Fallback deve ter funcionado
        assert plano.total_sub_tarefas >= 1
        assert plano.estrategia != "llm"

    def test_decompor_lista_vazia_usa_fallback(self):
        """Lista vazia retornada pelo LLM deve usar fallback."""
        modelo = _modelo_mock("[]")
        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Pesquise e resuma Python")

        plano = planejador.decompor(tarefa)
        assert plano.total_sub_tarefas >= 1

    def test_decompor_com_dependencias_resolvidas(self):
        """Dependências entre sub-tarefas devem ser resolvidas corretamente."""
        json_resp = """[
            {"id": "t1", "descricao": "Passo A", "tipo": "geral", "dependencias": []},
            {"id": "t2", "descricao": "Passo B", "tipo": "geral", "dependencias": ["t1"]},
            {"id": "t3", "descricao": "Passo C", "tipo": "geral", "dependencias": ["t1"]}
        ]"""
        modelo = _modelo_mock(json_resp)
        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Executar A depois B e C em paralelo")

        plano = planejador.decompor(tarefa)

        assert plano.total_sub_tarefas == 3
        # Camada 1: t1; Camada 2: t2 e t3 em paralelo
        assert plano.profundidade >= 2

    def test_decompor_ciclo_usa_fallback(self):
        """Ciclo no JSON do LLM deve usar fallback."""
        json_resp = """[
            {"id": "t1", "descricao": "A", "tipo": "geral", "dependencias": ["t2"]},
            {"id": "t2", "descricao": "B", "tipo": "geral", "dependencias": ["t1"]}
        ]"""
        modelo = _modelo_mock(json_resp)
        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Tarefa qualquer")

        # Não deve lançar exceção — deve usar fallback
        plano = planejador.decompor(tarefa)
        assert plano is not None

    def test_decompor_modelo_falha_usa_fallback(self):
        """Exceção do modelo deve acionar o fallback."""
        modelo = MagicMock()
        modelo.nome = "mock-model"
        modelo.completar.side_effect = ConnectionError("LLM fora do ar")

        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Pesquise e resuma Python")

        plano = planejador.decompor(tarefa)
        assert plano.total_sub_tarefas >= 1

    def test_sub_tarefas_herdam_prioridade(self):
        """Sub-tarefas devem herdar a prioridade da tarefa pai."""
        from dm_orchestrator.core.types import PrioridadeTarefa
        json_resp = """[
            {"id": "t1", "descricao": "Sub", "tipo": "geral", "dependencias": []}
        ]"""
        modelo = _modelo_mock(json_resp)
        planejador = PlanejadorLLM(modelo=modelo)
        tarefa = Tarefa(descricao="Tarefa urgente", prioridade=PrioridadeTarefa.ALTA)

        plano = planejador.decompor(tarefa)
        assert plano.sub_tarefas[0].prioridade == PrioridadeTarefa.ALTA


# ===========================================================================
# _parsear_json
# ===========================================================================

class TestParsearJson:

    def test_json_direto(self):
        resultado = PlanejadorLLM._parsear_json('[{"id": "t1", "descricao": "A", "tipo": "x", "dependencias": []}]')
        assert isinstance(resultado, list)
        assert len(resultado) == 1

    def test_json_em_markdown_com_linguagem(self):
        texto = "```json\n[{\"id\": \"t1\", \"descricao\": \"A\", \"tipo\": \"x\", \"dependencias\": []}]\n```"
        resultado = PlanejadorLLM._parsear_json(texto)
        assert len(resultado) == 1

    def test_json_em_markdown_sem_linguagem(self):
        texto = "```\n[{\"id\": \"t1\", \"descricao\": \"A\", \"tipo\": \"x\", \"dependencias\": []}]\n```"
        resultado = PlanejadorLLM._parsear_json(texto)
        assert len(resultado) == 1

    def test_json_invalido_lanca_excecao(self):
        with pytest.raises((ValueError, Exception)):
            PlanejadorLLM._parsear_json("Isso não é JSON")
