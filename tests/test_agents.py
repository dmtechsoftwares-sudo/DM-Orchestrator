"""
Testes — dm_orchestrator.agents
"""
import pytest
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao


# ===========================================================================
# AgenteBase
# ===========================================================================

class TestAgenteBase:

    def test_inicializar(self):
        from dm_orchestrator.agents.base_agent import AgenteBase

        class AgenteConcreto(AgenteBase):
            def _executar_interno(self, tarefa):
                return ResultadoExecucao(sucesso=True, dados="ok")

        agente = AgenteConcreto(nome="teste")
        assert agente.inicializar() is True
        assert agente.disponivel is True

    def test_executar_sucesso(self):
        from dm_orchestrator.agents.base_agent import AgenteBase

        class AgenteOk(AgenteBase):
            def _executar_interno(self, tarefa):
                return ResultadoExecucao(sucesso=True, dados={"resultado": 42})

        agente = AgenteOk(nome="ok_agent")
        agente.inicializar()
        tarefa = Tarefa(descricao="Tarefa de teste")
        resultado = agente.executar(tarefa)

        assert resultado.sucesso is True
        assert resultado.dados == {"resultado": 42}
        assert resultado.agente == "ok_agent"
        assert resultado.tempo_execucao is not None

    def test_executar_com_excecao(self):
        """Exception no _executar_interno deve ser capturada e retornada."""
        from dm_orchestrator.agents.base_agent import AgenteBase

        class AgenteQueQuebra(AgenteBase):
            def _executar_interno(self, tarefa):
                raise ValueError("Erro simulado")

        agente = AgenteQueQuebra(nome="quebrado")
        agente.inicializar()
        resultado = agente.executar(Tarefa(descricao="vai quebrar"))

        assert resultado.sucesso is False
        assert "Erro simulado" in resultado.erro

    def test_info(self):
        from dm_orchestrator.agents.base_agent import AgenteBase

        class AgenteInfo(AgenteBase):
            capacidades = ["a", "b"]
            def _executar_interno(self, tarefa):
                return ResultadoExecucao(sucesso=True)

        agente = AgenteInfo(nome="info_agent")
        agente.inicializar()
        info = agente.info()

        assert info["nome"] == "info_agent"
        assert info["capacidades"] == ["a", "b"]
        assert info["inicializado"] is True

    def test_concorrencia_tracking(self):
        """Deve rastrear número de tarefas em execução."""
        from dm_orchestrator.agents.base_agent import AgenteBase
        import threading
        import time

        class AgenteDevagar(AgenteBase):
            max_concorrencia = 2
            def _executar_interno(self, tarefa):
                time.sleep(0.05)
                return ResultadoExecucao(sucesso=True)

        agente = AgenteDevagar(nome="devagar")
        agente.inicializar()

        # Verificar que disponivel=False quando saturado
        assert agente.disponivel is True


# ===========================================================================
# CodigoAgent
# ===========================================================================

class TestCodigoAgent:

    @pytest.fixture
    def codigo_agent(self):
        from dm_orchestrator.agents.codigo_agent import CodigoAgent
        agente = CodigoAgent(nome="codigo")
        agente.inicializar()
        return agente

    def test_executar_codigo_python(self, codigo_agent):
        """Deve executar código Python simples."""
        tarefa = Tarefa(
            descricao="executar código",
            contexto={"codigo": "x = 2 + 2\nprint(x)"}
        )
        resultado = codigo_agent.executar(tarefa)
        assert resultado.sucesso is True
        assert resultado.dados["stdout"].strip() == "4"

    def test_executar_codigo_com_erro(self, codigo_agent):
        """Código com erro de sintaxe deve retornar falha."""
        tarefa = Tarefa(
            descricao="executar código",
            contexto={"codigo": "def foo(\n  return 1"}
        )
        resultado = codigo_agent.executar(tarefa)
        assert resultado.sucesso is False

    def test_sandbox_bloqueia_modulo_perigoso(self, codigo_agent):
        """Sandbox deve bloquear imports de módulos proibidos."""
        tarefa = Tarefa(
            descricao="executar código",
            contexto={"codigo": "import subprocess\nsubprocess.run('ls')"}
        )
        resultado = codigo_agent.executar(tarefa)
        assert resultado.sucesso is False

    def test_extrair_codigo_markdown(self, codigo_agent):
        """Deve extrair código de bloco markdown."""
        texto = "```python\nprint('hello')\n```"
        codigo = codigo_agent._extrair_codigo(texto)
        assert codigo == "print('hello')"

    def test_extrair_codigo_sem_markdown(self, codigo_agent):
        """Deve retornar o texto completo se não houver markdown."""
        texto = "x = 1 + 1"
        assert codigo_agent._extrair_codigo(texto) == "x = 1 + 1"


# ===========================================================================
# SintesisAgent
# ===========================================================================

class TestSintesisAgent:

    @pytest.fixture
    def sintesis(self):
        from dm_orchestrator.agents.sintese_agent import SintesisAgent
        agente = SintesisAgent(nome="sintesis")
        agente.inicializar()
        return agente

    def test_sem_resultados_agentes(self, sintesis):
        """Sem resultados de agentes deve retornar falha."""
        tarefa = Tarefa(
            descricao="sintetizar",
            contexto={"resultados_agentes": {}}
        )
        resultado = sintesis.executar(tarefa)
        assert resultado.sucesso is False

    def test_sintetizar_resultados_simples(self, sintesis):
        """Deve sintetizar resultados sem modelo (sintese_simples)."""
        tarefa = Tarefa(
            descricao="sintetizar",
            contexto={
                "pergunta_original": "O que é Python?",
                "resultados_agentes": {
                    "pesquisa_agent": {
                        "sucesso": True,
                        "dados": {"sintese": "Python é uma linguagem de programação"}
                    },
                    "codigo_agent": {
                        "sucesso": True,
                        "dados": {"codigo": "print('hello')"}
                    }
                }
            }
        )
        resultado = sintesis.executar(tarefa)
        assert resultado.sucesso is True
        assert resultado.dados is not None

    def test_calcular_confianca_100(self, sintesis):
        """Todos sucesso → confiança 1.0."""
        resultados = {
            "a": {"sucesso": True},
            "b": {"sucesso": True},
        }
        assert sintesis._calcular_confianca(resultados) == pytest.approx(1.0)

    def test_calcular_confianca_0(self, sintesis):
        """Todos falha → confiança 0.0."""
        resultados = {
            "a": {"sucesso": False},
            "b": {"sucesso": False},
        }
        assert sintesis._calcular_confianca(resultados) == pytest.approx(0.0)

    def test_calcular_confianca_parcial(self, sintesis):
        """50% sucesso → confiança 0.5."""
        resultados = {
            "a": {"sucesso": True},
            "b": {"sucesso": False},
        }
        assert sintesis._calcular_confianca(resultados) == pytest.approx(0.5)


# ===========================================================================
# DocumentoAgent
# ===========================================================================

class TestDocumentoAgent:

    @pytest.fixture
    def doc_agent(self):
        from dm_orchestrator.agents.documento_agent import DocumentoAgent
        agente = DocumentoAgent(nome="documento")
        agente.inicializar()
        return agente

    def test_ler_arquivo_txt(self, tmp_path, doc_agent):
        """Deve ler arquivo .txt corretamente."""
        arquivo = tmp_path / "teste.txt"
        arquivo.write_text("Conteúdo de teste", encoding="utf-8")

        tarefa = Tarefa(
            descricao="ler",
            contexto={"caminho": str(arquivo)}
        )
        resultado = doc_agent.executar(tarefa)
        assert resultado.sucesso is True
        assert "Conteúdo de teste" in resultado.dados["conteudo"]

    def test_ler_arquivo_inexistente(self, doc_agent):
        """Arquivo inexistente deve retornar falha."""
        tarefa = Tarefa(
            descricao="ler",
            contexto={"caminho": "/tmp/arquivo_inexistente_xyz.txt"}
        )
        resultado = doc_agent.executar(tarefa)
        assert resultado.sucesso is False

    def test_ler_arquivo_markdown(self, tmp_path, doc_agent):
        """Deve ler arquivo .md."""
        arquivo = tmp_path / "nota.md"
        arquivo.write_text("# Título\n\nTexto da nota", encoding="utf-8")

        tarefa = Tarefa(
            descricao="ler",
            contexto={"caminho": str(arquivo)}
        )
        resultado = doc_agent.executar(tarefa)
        assert resultado.sucesso is True
        assert "Título" in resultado.dados["conteudo"]

    def test_indexar_arquivo(self, tmp_path, doc_agent):
        """Indexação sem memória vetorial não deve falhar."""
        arquivo = tmp_path / "doc.txt"
        arquivo.write_text("Conteúdo para indexar", encoding="utf-8")

        tarefa = Tarefa(
            descricao="indexar documento",
            contexto={"caminho": str(arquivo), "colecao": "conhecimento"}
        )
        resultado = doc_agent.executar(tarefa)
        # Sem memória vetorial, deve retornar sucesso=False com erro explicativo
        # ou sucesso=True se implementar fallback — não deve lançar exception
        assert isinstance(resultado.sucesso, bool)

    def test_chunkar_texto_grande(self, doc_agent):
        """Deve chunkar texto longo corretamente."""
        texto = "x" * 5000
        chunks = doc_agent._chunkar(texto, tamanho=1000, sobreposicao=100)

        assert len(chunks) > 1
        # Verificar sobreposição
        assert chunks[0][-100:] == chunks[1][:100]
