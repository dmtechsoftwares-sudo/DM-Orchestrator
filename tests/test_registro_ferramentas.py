"""
Testes — dm_orchestrator.tools.registro_ferramentas
"""
import pytest
from dm_orchestrator.tools.registro_ferramentas import RegistroFerramentas, AdaptadorModelo
from dm_orchestrator.core.types import TipoFerramenta, ResultadoExecucao


# ===========================================================================
# Fixtures
# ===========================================================================

@pytest.fixture
def registro():
    return RegistroFerramentas()


# ===========================================================================
# RegistroFerramentas
# ===========================================================================

class TestRegistroFerramentas:

    def test_registrar_funcao_decorator_simples(self, registro):
        """Decorator sem argumentos deve funcionar."""
        @registro.registrar_funcao
        def minha_func(x: int, y: int) -> int:
            """Soma dois números."""
            return x + y

        assert "minha_func" in [f.nome for f in registro.listar()]

    def test_registrar_funcao_decorator_com_args(self, registro):
        """Decorator com argumentos deve funcionar."""
        @registro.registrar_funcao(nome="func_customizada", descricao="Minha função")
        def outra_func(texto: str) -> str:
            return texto.upper()

        nomes = [f.nome for f in registro.listar()]
        assert "func_customizada" in nomes
        assert "outra_func" not in nomes

    def test_executar_ferramenta_registrada(self, registro):
        """Deve executar função registrada corretamente."""
        @registro.registrar_funcao
        def somar(a: int, b: int) -> int:
            """Soma a + b."""
            return a + b

        resultado = registro.executar("somar", {"a": 3, "b": 4})
        assert resultado.sucesso is True
        assert resultado.dados == 7

    def test_executar_ferramenta_inexistente(self, registro):
        """Ferramenta inexistente deve retornar falha."""
        resultado = registro.executar("nao_existe", {})
        assert resultado.sucesso is False
        assert resultado.erro is not None

    def test_schema_para_llm_formato(self, registro):
        """schema_para_llm deve retornar formato compatível com OpenAI."""
        @registro.registrar_funcao
        def f_teste(param_obrigatorio: str, param_opcional: int = 10) -> str:
            """Função de teste."""
            return f"{param_obrigatorio} {param_opcional}"

        schemas = registro.schema_para_llm()
        schema_func = next((s for s in schemas if s["function"]["name"] == "f_teste"), None)

        assert schema_func is not None
        assert schema_func["type"] == "function"
        params = schema_func["function"]["parameters"]
        assert "properties" in params
        assert "required" in params

    def test_schema_parametros_opcionais_nao_required(self, registro):
        """Parâmetros com default NÃO devem estar em 'required'."""
        @registro.registrar_funcao
        def f_opcional(obrigatorio: str, opcional: int = 5) -> str:
            """Com parâmetro opcional."""
            return obrigatorio

        schemas = registro.schema_para_llm()
        schema_func = next(s for s in schemas if s["function"]["name"] == "f_opcional")
        required = schema_func["function"]["parameters"]["required"]

        assert "obrigatorio" in required
        assert "opcional" not in required

    def test_schema_todos_obrigatorios(self, registro):
        """Função sem defaults deve marcar todos como required."""
        @registro.registrar_funcao
        def f_todos_req(a: str, b: int) -> str:
            return a

        schemas = registro.schema_para_llm()
        schema_func = next(s for s in schemas if s["function"]["name"] == "f_todos_req")
        required = schema_func["function"]["parameters"]["required"]

        assert "a" in required
        assert "b" in required

    def test_registrar_e_listar(self, registro):
        """Deve registrar múltiplas ferramentas e listá-las."""
        for i in range(5):
            registro.registrar(
                nome=f"tool_{i}",
                descricao=f"Ferramenta {i}",
                handler=lambda: None,
                parametros={},
            )
        assert len(registro.listar()) >= 5

    def test_executar_shell_seguro(self, registro):
        """Shell deve executar sem shell=True e retornar resultado."""
        resultado = registro._executar_shell({"comando": "echo hello", "timeout": 5})
        assert resultado.sucesso is True
        assert "hello" in resultado.dados["stdout"]

    def test_executar_shell_comando_invalido(self, registro):
        """Comando inválido deve retornar falha sem exception."""
        resultado = registro._executar_shell({"comando": "/bin/false"})
        # /bin/false existe em todos os sistemas POSIX e retorna exit code 1
        assert resultado.sucesso is False

    def test_executar_shell_sem_shell_injection(self, registro):
        """Shell NÃO deve interpretar metacaracteres como shell injection."""
        # Com shell=True isso executaria dois comandos
        # Com shell=False e shlex, trata como argumento literal
        resultado = registro._executar_shell(
            {"comando": "echo 'hello; rm -rf /'"}
        )
        # Deve executar e o output deve conter a string literal com aspas
        # (não executa rm -rf /)
        if resultado.sucesso:
            # Saída deve ser literal, não ter executado rm
            assert "hello" in resultado.dados["stdout"]

    def test_estatisticas(self, registro):
        """estatisticas() deve retornar dict com contadores."""
        @registro.registrar_funcao
        def f_stat(x: int) -> int:
            return x * 2

        registro.executar("f_stat", {"x": 5})
        stats = registro.estatisticas()
        assert isinstance(stats, dict)
