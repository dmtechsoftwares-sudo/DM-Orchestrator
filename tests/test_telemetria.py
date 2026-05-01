"""
Testes — dm_orchestrator.utils.telemetria
"""
import pytest
from unittest.mock import MagicMock, patch

from dm_orchestrator.utils.telemetria import (
    _NoOpSpan,
    _NoOpTracer,
    _sanitizar_atributos,
    get_tracer,
    span_contextmanager,
    traceado,
    inicializar_telemetria,
)


# ===========================================================================
# _NoOpSpan
# ===========================================================================

class TestNoOpSpan:

    def test_set_attribute_nao_levanta(self):
        span = _NoOpSpan()
        span.set_attribute("key", "value")  # Deve ser silencioso

    def test_set_status_nao_levanta(self):
        span = _NoOpSpan()
        span.set_status("status_qualquer")

    def test_record_exception_nao_levanta(self):
        span = _NoOpSpan()
        span.record_exception(ValueError("erro"))

    def test_add_event_nao_levanta(self):
        span = _NoOpSpan()
        span.add_event("meu_evento")


# ===========================================================================
# _NoOpTracer
# ===========================================================================

class TestNoOpTracer:

    def test_context_manager_funciona(self):
        tracer = _NoOpTracer()
        with tracer.start_as_current_span("teste") as span:
            assert isinstance(span, _NoOpSpan)

    def test_context_manager_propaga_excecao(self):
        tracer = _NoOpTracer()
        with pytest.raises(ValueError, match="erro de teste"):
            with tracer.start_as_current_span("teste"):
                raise ValueError("erro de teste")


# ===========================================================================
# _sanitizar_atributos
# ===========================================================================

class TestSanitizarAtributos:

    def test_tipos_nativos_passam(self):
        attrs = {"str": "texto", "int": 42, "float": 3.14, "bool": True}
        result = _sanitizar_atributos(attrs)
        assert result == attrs

    def test_tipos_complexos_viram_str(self):
        attrs = {"lista": [1, 2], "dict": {"a": 1}, "none": None}
        result = _sanitizar_atributos(attrs)
        for v in result.values():
            assert isinstance(v, str)

    def test_chaves_viram_str(self):
        attrs = {1: "valor", True: "outro"}
        result = _sanitizar_atributos(attrs)
        for k in result.keys():
            assert isinstance(k, str)

    def test_vazio(self):
        assert _sanitizar_atributos({}) == {}


# ===========================================================================
# get_tracer — sem OTEL instalado
# ===========================================================================

class TestGetTracerSemOTEL:

    def test_retorna_noop_quando_nao_inicializado(self):
        """Sem inicializar o provider, deve retornar NoOpTracer."""
        from dm_orchestrator.utils import telemetria as tel
        # Salvar estado original
        original = tel._PROVIDER_INICIALIZADO
        tel._PROVIDER_INICIALIZADO = False
        try:
            tracer = get_tracer("test")
            assert isinstance(tracer, _NoOpTracer)
        finally:
            tel._PROVIDER_INICIALIZADO = original


# ===========================================================================
# span_contextmanager
# ===========================================================================

class TestSpanContextManager:

    def test_cm_sem_otel(self):
        """Context manager deve funcionar como no-op sem OTEL."""
        from dm_orchestrator.utils import telemetria as tel
        original = tel._PROVIDER_INICIALIZADO
        tel._PROVIDER_INICIALIZADO = False
        try:
            com_span_executado = False
            with span_contextmanager("teste", {"key": "val"}) as span:
                com_span_executado = True
                span.set_attribute("resultado", "ok")
            assert com_span_executado
        finally:
            tel._PROVIDER_INICIALIZADO = original

    def test_cm_propaga_excecao(self):
        """Exceção dentro do CM deve ser propagada."""
        with pytest.raises(RuntimeError, match="erro interno"):
            with span_contextmanager("teste"):
                raise RuntimeError("erro interno")

    def test_cm_com_atributos_complexos(self):
        """Atributos com tipos complexos não devem causar erro."""
        with span_contextmanager("teste", {"lista": [1, 2, 3], "dict": {"a": "b"}}):
            pass  # Não deve lançar


# ===========================================================================
# @traceado decorator
# ===========================================================================

class TestDecorator:

    def test_funcao_decorada_executa(self):
        @traceado(nome="test.funcao")
        def minha_funcao(x, y):
            return x + y

        assert minha_funcao(2, 3) == 5

    def test_decorator_preserva_nome(self):
        @traceado()
        def funcao_original():
            return "resultado"

        assert funcao_original.__name__ == "funcao_original"

    def test_decorator_propaga_excecao(self):
        @traceado(nome="test.quebra")
        def funcao_que_quebra():
            raise ValueError("erro de teste")

        with pytest.raises(ValueError, match="erro de teste"):
            funcao_que_quebra()

    def test_decorator_com_atributos_estaticos(self):
        @traceado(nome="test.com_attrs", atributos={"componente": "teste", "versao": "1.0"})
        def funcao_com_attrs():
            return "ok"

        assert funcao_com_attrs() == "ok"

    def test_decorator_em_metodo(self):
        class MinhaClasse:
            @traceado(nome="test.metodo")
            def metodo(self, valor):
                return valor * 2

        obj = MinhaClasse()
        assert obj.metodo(5) == 10


# ===========================================================================
# inicializar_telemetria — sem OTEL instalado
# ===========================================================================

class TestInicializarTelemetria:

    def test_sem_otel_retorna_false(self):
        """Sem opentelemetry-sdk instalado, deve retornar False."""
        from dm_orchestrator.utils import telemetria as tel
        original_disponivel = tel._OTEL_DISPONIVEL
        original_inicializado = tel._PROVIDER_INICIALIZADO
        tel._OTEL_DISPONIVEL = False
        tel._PROVIDER_INICIALIZADO = False
        try:
            resultado = inicializar_telemetria()
            assert resultado is False
        finally:
            tel._OTEL_DISPONIVEL = original_disponivel
            tel._PROVIDER_INICIALIZADO = original_inicializado

    def test_inicializacao_idempotente(self):
        """Chamar múltiplas vezes não deve quebrar."""
        from dm_orchestrator.utils import telemetria as tel
        original_disponivel = tel._OTEL_DISPONIVEL
        original_inicializado = tel._PROVIDER_INICIALIZADO
        tel._OTEL_DISPONIVEL = False
        tel._PROVIDER_INICIALIZADO = False
        try:
            inicializar_telemetria()
            inicializar_telemetria()  # Segunda chamada não deve lançar
        finally:
            tel._OTEL_DISPONIVEL = original_disponivel
            tel._PROVIDER_INICIALIZADO = original_inicializado
