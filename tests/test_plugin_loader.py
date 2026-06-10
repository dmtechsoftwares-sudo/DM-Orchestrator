"""
Testes — dm_orchestrator.agents.plugin_loader
"""
import sys
import textwrap
import pytest
from pathlib import Path

from dm_orchestrator.agents.plugin_loader import PluginLoader, MetadadosPlugin


# ===========================================================================
# Fixtures
# ===========================================================================

@pytest.fixture
def plugin_dir(tmp_path) -> Path:
    """Diretório temporário com plugins de teste."""
    return tmp_path


def _escrever_plugin(diretorio: Path, nome_arquivo: str, codigo: str) -> Path:
    """Escreve um arquivo de plugin no diretório."""
    path = diretorio / nome_arquivo
    path.write_text(textwrap.dedent(codigo), encoding="utf-8")
    return path


PLUGIN_VALIDO = """
from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao

class AgenteTeste(AgenteBase):
    PLUGIN_NOME = "teste"
    PLUGIN_VERSAO = "1.2.3"
    PLUGIN_DESCRICAO = "Agente de teste para plugin loader"
    capacidades = ["teste", "mock"]

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        return ResultadoExecucao(sucesso=True, dados="plugin executado")
"""

PLUGIN_SEM_META = """
from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao

class AgenteSemMeta(AgenteBase):
    capacidades = ["x"]

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        return ResultadoExecucao(sucesso=True, dados="ok")
"""

PLUGIN_SEM_AGENTE = """
# Arquivo Python que não contém nenhum AgenteBase
class NaoEhAgente:
    def fazer_algo(self):
        return 42
"""

PLUGIN_SINTATICO_RUIM = """
def funcao_quebrada(
    pass  # SyntaxError
"""

PLUGIN_DOIS_AGENTES = """
from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao

class AgenteA(AgenteBase):
    PLUGIN_NOME = "agente_a"
    capacidades = ["a"]
    def _executar_interno(self, tarefa):
        return ResultadoExecucao(sucesso=True, dados="A")

class AgenteB(AgenteBase):
    PLUGIN_NOME = "agente_b"
    capacidades = ["b"]
    def _executar_interno(self, tarefa):
        return ResultadoExecucao(sucesso=True, dados="B")
"""


# ===========================================================================
# Inicialização
# ===========================================================================

class TestPluginLoaderInit:

    def test_sem_diretorio(self):
        loader = PluginLoader()
        assert loader.total == 0

    def test_com_diretorio(self, plugin_dir):
        loader = PluginLoader(diretorio=str(plugin_dir))
        assert loader._diretorio == plugin_dir

    def test_listar_vazio(self):
        loader = PluginLoader()
        assert loader.listar() == []


# ===========================================================================
# carregar_arquivo
# ===========================================================================

class TestCarregarArquivo:

    def test_carregar_plugin_valido(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "plugin_valido.py", PLUGIN_VALIDO)
        loader = PluginLoader()
        metas = loader.carregar_arquivo(str(path))

        assert len(metas) == 1
        meta = metas[0]
        assert meta.nome_classe == "AgenteTeste"
        assert meta.nome_amigavel == "teste"
        assert meta.versao == "1.2.3"
        assert meta.descricao == "Agente de teste para plugin loader"

    def test_plugin_sem_meta_usa_defaults(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "sem_meta.py", PLUGIN_SEM_META)
        loader = PluginLoader()
        metas = loader.carregar_arquivo(str(path))

        assert len(metas) == 1
        meta = metas[0]
        assert meta.versao == "1.0.0"
        assert meta.nome_classe == "AgenteSemMeta"

    def test_plugin_sem_agente_retorna_vazio(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "sem_agente.py", PLUGIN_SEM_AGENTE)
        loader = PluginLoader()
        metas = loader.carregar_arquivo(str(path))
        assert metas == []

    def test_plugin_com_erro_de_sintaxe(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "sintatico.py", PLUGIN_SINTATICO_RUIM)
        loader = PluginLoader()
        # Não deve lançar exceção — retorna lista vazia
        metas = loader.carregar_arquivo(str(path))
        assert metas == []

    def test_dois_agentes_no_mesmo_arquivo(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "dois_agentes.py", PLUGIN_DOIS_AGENTES)
        loader = PluginLoader()
        metas = loader.carregar_arquivo(str(path))
        assert len(metas) == 2

    def test_arquivo_inexistente(self):
        loader = PluginLoader()
        with pytest.raises(FileNotFoundError):
            loader.carregar_arquivo("/tmp/nao_existe_xyzabc.py")

    def test_arquivo_nao_py(self, tmp_path):
        path = tmp_path / "arquivo.txt"
        path.write_text("texto", encoding="utf-8")
        loader = PluginLoader()
        with pytest.raises(ValueError, match=r"\.py"):
            loader.carregar_arquivo(str(path))


# ===========================================================================
# escanear
# ===========================================================================

class TestEscanear:

    def test_escanear_diretorio(self, plugin_dir):
        _escrever_plugin(plugin_dir, "plugin_a.py", PLUGIN_VALIDO)
        _escrever_plugin(plugin_dir, "plugin_b.py", PLUGIN_SEM_META)

        loader = PluginLoader(diretorio=str(plugin_dir))
        metas = loader.escanear()

        assert len(metas) == 2

    def test_escanear_ignora_underscore(self, plugin_dir):
        _escrever_plugin(plugin_dir, "_privado.py", PLUGIN_VALIDO)
        _escrever_plugin(plugin_dir, "publico.py", PLUGIN_SEM_META)

        loader = PluginLoader(diretorio=str(plugin_dir))
        metas = loader.escanear()

        # Apenas publico.py deve ser carregado
        assert len(metas) == 1

    def test_escanear_diretorio_inexistente(self):
        loader = PluginLoader(diretorio="/tmp/nao_existe_xyzabc")
        with pytest.raises(FileNotFoundError):
            loader.escanear()

    def test_escanear_sem_diretorio_configurado(self):
        loader = PluginLoader()
        with pytest.raises(ValueError):
            loader.escanear()


# ===========================================================================
# instanciar
# ===========================================================================

class TestInstanciar:

    def test_instanciar_agente(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "plugin_inst.py", PLUGIN_VALIDO)
        loader = PluginLoader()
        loader.carregar_arquivo(str(path))

        agente = loader.instanciar("AgenteTeste")
        assert agente is not None
        assert agente.nome == "teste"
        assert agente.disponivel is True

    def test_instanciar_com_nome_customizado(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "plugin_nom.py", PLUGIN_VALIDO)
        loader = PluginLoader()
        loader.carregar_arquivo(str(path))

        agente = loader.instanciar("AgenteTeste", nome="meu_agente_customizado")
        assert agente.nome == "meu_agente_customizado"

    def test_instanciar_nao_registrado(self):
        loader = PluginLoader()
        with pytest.raises(KeyError, match="NaoExiste"):
            loader.instanciar("NaoExiste")

    def test_agente_instanciado_pode_executar(self, plugin_dir):
        from dm_orchestrator.core.types import Tarefa
        path = _escrever_plugin(plugin_dir, "plugin_exec.py", PLUGIN_VALIDO)
        loader = PluginLoader()
        loader.carregar_arquivo(str(path))

        agente = loader.instanciar("AgenteTeste")
        tarefa = Tarefa(descricao="Executar via plugin")
        resultado = agente.executar(tarefa)

        assert resultado.sucesso is True
        assert resultado.dados == "plugin executado"


# ===========================================================================
# remover e recarregar
# ===========================================================================

class TestRemoverRecarregar:

    def test_remover_plugin(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "plugin_rem.py", PLUGIN_VALIDO)
        loader = PluginLoader()
        loader.carregar_arquivo(str(path))
        assert loader.total == 1

        removido = loader.remover("AgenteTeste")
        assert removido is True
        assert loader.total == 0

    def test_remover_inexistente(self):
        loader = PluginLoader()
        assert loader.remover("NaoExiste") is False

    def test_recarregar_plugin(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "plugin_reload.py", PLUGIN_VALIDO)
        loader = PluginLoader()
        loader.carregar_arquivo(str(path))

        meta = loader.recarregar("AgenteTeste")
        assert meta is not None
        assert meta.nome_classe == "AgenteTeste"

    def test_recarregar_nao_registrado_retorna_none(self):
        loader = PluginLoader()
        assert loader.recarregar("NaoExiste") is None


# ===========================================================================
# listar
# ===========================================================================

class TestListar:

    def test_listar_retorna_dicts(self, plugin_dir):
        path = _escrever_plugin(plugin_dir, "plugin_list.py", PLUGIN_VALIDO)
        loader = PluginLoader()
        loader.carregar_arquivo(str(path))

        lista = loader.listar()
        assert len(lista) == 1
        item = lista[0]
        assert "nome_classe" in item
        assert "capacidades" in item
        assert "versao" in item
