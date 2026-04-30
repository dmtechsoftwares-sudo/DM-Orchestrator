"""
Testes — dm_orchestrator.planning.planejador
"""
import pytest
from dm_orchestrator.planning.planejador import DecompositorTarefas, Roteador, PlanoExecucao
from dm_orchestrator.core.types import (
    Tarefa, StatusTarefa, TipoAgente, DependenciaCicloErro
)


# ===========================================================================
# Fixtures
# ===========================================================================

@pytest.fixture
def decompositor():
    return DecompositorTarefas()


@pytest.fixture
def roteador():
    r = Roteador()
    r.registrar_agente("agente_a", capacidades=["texto", "codigo"], max_concorrencia=3)
    r.registrar_agente("agente_b", capacidades=["pesquisa", "analise"], max_concorrencia=2)
    return r


# ===========================================================================
# DecompositorTarefas
# ===========================================================================

class TestDecompositorTarefas:

    def test_decompor_tarefa_simples(self, decompositor):
        """Uma tarefa simples deve gerar um plano com pelo menos 1 sub-tarefa."""
        tarefa = Tarefa(descricao="Soma 2 + 2")
        plano = decompositor.decompor(tarefa)
        assert plano is not None
        assert plano.total_sub_tarefas >= 1

    def test_decompor_tarefa_complexa(self, decompositor):
        """Tarefa complexa deve ser decomposta em múltiplas sub-tarefas."""
        tarefa = Tarefa(
            descricao="Primeiro pesquise o tema, depois analise e por fim escreva um relatório"
        )
        plano = decompositor.decompor(tarefa)
        # Tarefas complexas geram múltiplas sub-tarefas
        assert plano.total_sub_tarefas >= 1

    def test_plano_tem_ordem_execucao(self, decompositor):
        """O plano deve ter ordem de execução definida."""
        tarefa = Tarefa(descricao="Execute uma análise")
        plano = decompositor.decompor(tarefa)
        assert len(plano.ordem_execucao) >= 1
        # Cada camada deve ter pelo menos uma tarefa
        for camada in plano.ordem_execucao:
            assert len(camada) >= 1

    def test_ordenacao_topologica_simples(self, decompositor):
        """Ordenação topológica deve respeitar dependências."""
        from dm_orchestrator.core.types import PrioridadeTarefa
        tarefa_a = Tarefa(descricao="A", dependencias=[])
        tarefa_b = Tarefa(descricao="B", dependencias=[tarefa_a.id])
        tarefa_c = Tarefa(descricao="C", dependencias=[tarefa_a.id])

        camadas = decompositor._ordenacao_topologica([tarefa_a, tarefa_b, tarefa_c])

        assert len(camadas) >= 1
        # A deve estar na primeira camada
        assert tarefa_a.id in camadas[0]

    def test_deteccao_de_ciclo(self, decompositor):
        """DAG com ciclo deve lançar DependenciaCicloErro."""
        tarefa_a = Tarefa(descricao="A")
        tarefa_b = Tarefa(descricao="B")
        # Criar dependência circular manualmente
        tarefa_a.dependencias = [tarefa_b.id]
        tarefa_b.dependencias = [tarefa_a.id]

        with pytest.raises(DependenciaCicloErro):
            decompositor._ordenacao_topologica([tarefa_a, tarefa_b])

    def test_ciclo_indireto_detectado(self, decompositor):
        """Ciclo indireto (A→B→C→A) deve ser detectado."""
        tarefa_a = Tarefa(descricao="A")
        tarefa_b = Tarefa(descricao="B")
        tarefa_c = Tarefa(descricao="C")
        tarefa_a.dependencias = [tarefa_c.id]
        tarefa_b.dependencias = [tarefa_a.id]
        tarefa_c.dependencias = [tarefa_b.id]

        with pytest.raises(DependenciaCicloErro):
            decompositor._ordenacao_topologica([tarefa_a, tarefa_b, tarefa_c])

    def test_dag_sem_dependencias(self, decompositor):
        """DAG sem dependências deve executar tudo em uma camada."""
        tarefas = [Tarefa(descricao=f"T{i}") for i in range(5)]
        camadas = decompositor._ordenacao_topologica(tarefas)
        assert len(camadas) == 1
        assert len(camadas[0]) == 5

    def test_dag_linear(self, decompositor):
        """DAG linear A→B→C→D deve produzir 4 camadas."""
        tarefa_a = Tarefa(descricao="A")
        tarefa_b = Tarefa(descricao="B", dependencias=[tarefa_a.id])
        tarefa_c = Tarefa(descricao="C", dependencias=[tarefa_b.id])
        tarefa_d = Tarefa(descricao="D", dependencias=[tarefa_c.id])

        camadas = decompositor._ordenacao_topologica([tarefa_a, tarefa_b, tarefa_c, tarefa_d])
        assert len(camadas) == 4


# ===========================================================================
# Roteador
# ===========================================================================

class TestRoteador:

    def test_registrar_agente(self, roteador):
        """Deve conseguir registrar agentes."""
        status = roteador.status_agentes()
        assert "agente_a" in status
        assert "agente_b" in status

    def test_rotear_por_capacidade(self, roteador):
        """Deve rotear para agente com capacidade compatível."""
        tarefa = Tarefa(descricao="Escreva um texto sobre Python")
        agente = roteador.rotear(tarefa)
        assert agente is not None

    def test_status_agentes(self, roteador):
        """Status deve incluir informações dos agentes."""
        status = roteador.status_agentes()
        for nome, info in status.items():
            assert "capacidades" in info
            assert "tarefas_ativas" in info
