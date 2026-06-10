"""
Testes — dm_orchestrator.execution.executor_dag (ExecutorDAG)
"""
import time
import threading
import pytest
from dm_orchestrator.execution.executor_dag import ExecutorDAG
from dm_orchestrator.core.types import (
    Tarefa, StatusTarefa, ResultadoExecucao
)
from dm_orchestrator.planning.planejador import DecompositorTarefas, PlanoExecucao


# ===========================================================================
# Fixtures
# ===========================================================================

@pytest.fixture
def executor():
    dag = ExecutorDAG(max_workers=4)
    yield dag
    dag.shutdown(wait=True)


def handler_simples(tarefa: Tarefa) -> ResultadoExecucao:
    """Handler que retorna sucesso imediato."""
    return ResultadoExecucao(sucesso=True, dados=f"resultado_{tarefa.descricao}")


def handler_falha(tarefa: Tarefa) -> ResultadoExecucao:
    """Handler que sempre falha."""
    return ResultadoExecucao(sucesso=False, erro="Falha simulada")


def handler_lento(tarefa: Tarefa) -> ResultadoExecucao:
    """Handler que demora — para testar timeout."""
    time.sleep(tarefa.timeout_segundos + 0.5)
    return ResultadoExecucao(sucesso=True, dados="nunca chega aqui")


# ===========================================================================
# Helpers
# ===========================================================================

def criar_plano_simples(descricao: str = "Tarefa") -> PlanoExecucao:
    """Cria um plano com uma única sub-tarefa."""
    decompositor = DecompositorTarefas()
    return decompositor.decompor(Tarefa(descricao=descricao))


def criar_plano_manual(*descricoes: str) -> PlanoExecucao:
    """Cria um plano com N tarefas sem dependências (executadas em paralelo)."""
    tarefas = [Tarefa(descricao=d) for d in descricoes]
    return PlanoExecucao(
        tarefa_original=Tarefa(descricao="paralelas"),
        sub_tarefas=tarefas,
        ordem_execucao=[[t.id for t in tarefas]],
        estrategia="paralelo",
    )


# ===========================================================================
# Testes
# ===========================================================================

class TestExecutorDAG:

    def test_executar_plano_simples(self, executor):
        """Deve executar um plano com uma tarefa."""
        plano = criar_plano_simples("Tarefa de teste")
        resultados = executor.executar_plano(plano, handler_simples)

        assert len(resultados) >= 1
        assert all(r.sucesso for r in resultados.values())

    def test_executar_plano_com_falha(self, executor):
        """Handler que falha deve resultar em ResultadoExecucao com sucesso=False."""
        plano = criar_plano_manual("Tarefa que vai falhar")
        resultados = executor.executar_plano(plano, handler_falha)

        assert len(resultados) >= 1
        assert all(not r.sucesso for r in resultados.values())

    def test_execucao_paralela(self, executor):
        """Múltiplas tarefas independentes devem executar em paralelo."""
        tempos = []

        def handler_com_sleep(tarefa: Tarefa) -> ResultadoExecucao:
            inicio = time.time()
            time.sleep(0.1)
            tempos.append(time.time() - inicio)
            return ResultadoExecucao(sucesso=True)

        plano = criar_plano_manual("T1", "T2", "T3", "T4")
        inicio_total = time.time()
        executor.executar_plano(plano, handler_com_sleep)
        tempo_total = time.time() - inicio_total

        # 4 tarefas de 0.1s em paralelo devem levar ~0.1s, não 0.4s
        assert tempo_total < 0.35, f"Execução muito lenta: {tempo_total:.2f}s"

    def test_timeout_real(self, executor):
        """Tarefa que excede o timeout deve ser marcada como TIMEOUT."""
        tarefa_lenta = Tarefa(descricao="Tarefa lenta", timeout_segundos=0.2)
        plano = PlanoExecucao(
            tarefa_original=Tarefa(descricao="teste timeout"),
            sub_tarefas=[tarefa_lenta],
            ordem_execucao=[[tarefa_lenta.id]],
            estrategia="direto",
        )

        resultados = executor.executar_plano(plano, handler_lento)
        resultado = resultados[tarefa_lenta.id]

        assert not resultado.sucesso
        assert "Timeout" in resultado.erro or "timeout" in (resultado.erro or "").lower()

    def test_callback_progresso(self, executor):
        """Callback de progresso deve ser chamado para cada tarefa."""
        progressos = []

        def cb(tarefa_id: str, progresso: float):
            progressos.append((tarefa_id, progresso))

        plano = criar_plano_manual("T1", "T2")
        executor.executar_plano(plano, handler_simples, callback_progresso=cb)

        assert len(progressos) == 2
        # Progresso final deve ser 1.0
        assert progressos[-1][1] == pytest.approx(1.0)

    def test_pool_e_reutilizavel(self, executor):
        """O mesmo executor pode ser usado para múltiplos planos."""
        for i in range(3):
            plano = criar_plano_manual(f"Plano {i}")
            resultados = executor.executar_plano(plano, handler_simples)
            assert all(r.sucesso for r in resultados.values())

    def test_injetar_contexto_dependencias(self, executor):
        """Resultados de tarefas dependentes devem aparecer no contexto."""
        tarefa_a = Tarefa(descricao="Produz dados")
        tarefa_b = Tarefa(descricao="Consome dados", dependencias=[tarefa_a.id])

        contextos_recebidos = {}

        def handler_ctx(tarefa: Tarefa) -> ResultadoExecucao:
            contextos_recebidos[tarefa.id] = dict(tarefa.contexto)
            return ResultadoExecucao(sucesso=True, dados=f"saida_{tarefa.descricao}")

        plano = PlanoExecucao(
            tarefa_original=Tarefa(descricao="pipeline"),
            sub_tarefas=[tarefa_a, tarefa_b],
            ordem_execucao=[[tarefa_a.id], [tarefa_b.id]],
            estrategia="sequencial",
        )
        executor.executar_plano(plano, handler_ctx)

        # tarefa_b deve ter o resultado de tarefa_a no seu contexto
        ctx_b = contextos_recebidos.get(tarefa_b.id, {})
        chave_dep = f"resultado_{tarefa_a.id}"
        assert chave_dep in ctx_b
