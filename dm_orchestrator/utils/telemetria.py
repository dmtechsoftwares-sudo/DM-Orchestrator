#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Telemetria com OpenTelemetry (opcional)
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Instrumentação opcional de traces via OpenTelemetry.
# Degradação graciosa: se opentelemetry-api/sdk não estiverem instalados,
# todos os calls se tornam no-ops transparentes.
#
# Instalar suporte completo:
#   pip install opentelemetry-api opentelemetry-sdk
#
# Exportar para Jaeger:
#   pip install opentelemetry-exporter-otlp
#   export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
#
# Uso:
#   from dm_orchestrator.utils.telemetria import get_tracer, span_contextmanager
#
#   tracer = get_tracer("meu_componente")
#   with span_contextmanager("executar_tarefa", {"tarefa.id": tarefa.id}):
#       ...
#
# Ou via decorator:
#   @traceado(nome="executar_dag")
#   def executar_plano(self, plano, handler):
#       ...
# =============================================================================

from __future__ import annotations

import functools
import os
from contextlib import contextmanager
from typing import Any, Callable, Dict, Generator, Optional

from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Detecção de OpenTelemetry
# ---------------------------------------------------------------------------

try:
    from opentelemetry import trace  # type: ignore
    from opentelemetry.sdk.trace import TracerProvider  # type: ignore
    from opentelemetry.sdk.trace.export import (  # type: ignore
        BatchSpanProcessor,
        ConsoleSpanExporter,
        SimpleSpanProcessor,
    )
    from opentelemetry.trace import Status, StatusCode  # type: ignore
    _OTEL_DISPONIVEL = True
except ImportError:
    _OTEL_DISPONIVEL = False
    log.debug("opentelemetry-sdk não instalado — telemetria desabilitada")

_NOME_SERVICO = os.environ.get("OTEL_SERVICE_NAME", "dm-orchestrator")
_PROVIDER_INICIALIZADO = False
_TRACER_GLOBAL: Optional[Any] = None


# ---------------------------------------------------------------------------
# Inicialização do provider
# ---------------------------------------------------------------------------

def inicializar_telemetria(
    exportador: str = "console",
    endpoint: Optional[str] = None,
    nome_servico: Optional[str] = None,
) -> bool:
    """
    Inicializa o TracerProvider do OpenTelemetry.

    Args:
        exportador: ``"console"`` ou ``"otlp"`` (requer
            ``opentelemetry-exporter-otlp``).
        endpoint: Endpoint OTLP (ex: ``"http://localhost:4317"``).
            Se None, usa ``OTEL_EXPORTER_OTLP_ENDPOINT``.
        nome_servico: Nome do serviço nos traces.

    Returns:
        True se inicializado com sucesso, False se OTEL não disponível.
    """
    global _PROVIDER_INICIALIZADO, _TRACER_GLOBAL

    if not _OTEL_DISPONIVEL:
        return False

    if _PROVIDER_INICIALIZADO:
        return True

    servico = nome_servico or _NOME_SERVICO
    provider = TracerProvider()

    if exportador == "otlp":
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (  # type: ignore
                OTLPSpanExporter,
            )
            url = endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
            exporter = OTLPSpanExporter(endpoint=url, insecure=True)
            provider.add_span_processor(BatchSpanProcessor(exporter))
            log.info("Telemetria: exporter OTLP → %s", url)
        except ImportError:
            log.warning(
                "opentelemetry-exporter-otlp não instalado, usando console exporter"
            )
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    else:
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        log.info("Telemetria: exporter console ativo")

    trace.set_tracer_provider(provider)
    _TRACER_GLOBAL = trace.get_tracer(servico)
    _PROVIDER_INICIALIZADO = True
    log.info("Telemetria OpenTelemetry inicializada para serviço '%s'", servico)
    return True


# ---------------------------------------------------------------------------
# Obtenção de tracer
# ---------------------------------------------------------------------------

def get_tracer(nome: str = _NOME_SERVICO) -> Any:
    """
    Retorna um tracer OpenTelemetry ou um :class:`_NoOpTracer` se OTEL
    não estiver disponível.
    """
    if _OTEL_DISPONIVEL and _PROVIDER_INICIALIZADO:
        return trace.get_tracer(nome)
    return _NoOpTracer()


# ---------------------------------------------------------------------------
# Context manager de span
# ---------------------------------------------------------------------------

@contextmanager
def span_contextmanager(
    nome: str,
    atributos: Optional[Dict[str, Any]] = None,
) -> Generator[Any, None, None]:
    """
    Context manager que cria um span OpenTelemetry (ou no-op).

    Exemplo::

        with span_contextmanager("executar_tarefa", {"tarefa.id": t.id}) as span:
            resultado = agente.executar(tarefa)
            span.set_attribute("resultado.sucesso", resultado.sucesso)

    Args:
        nome: Nome do span.
        atributos: Atributos iniciais do span.

    Yields:
        O span criado (ou :class:`_NoOpSpan`).
    """
    tracer = get_tracer()
    attrs = _sanitizar_atributos(atributos or {})

    if _OTEL_DISPONIVEL and _PROVIDER_INICIALIZADO:
        with tracer.start_as_current_span(nome, attributes=attrs) as span:
            try:
                yield span
            except Exception as exc:
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                span.record_exception(exc)
                raise
    else:
        noop = _NoOpSpan()
        yield noop


# ---------------------------------------------------------------------------
# Decorator
# ---------------------------------------------------------------------------

def traceado(
    nome: Optional[str] = None,
    atributos: Optional[Dict[str, Any]] = None,
) -> Callable:
    """
    Decorator que instrumenta uma função/método com um span OpenTelemetry.

    Exemplo::

        @traceado(nome="dag.executar_plano")
        def executar_plano(self, plano, handler):
            ...

    Args:
        nome: Nome do span. Se None, usa o nome qualificado da função.
        atributos: Atributos estáticos adicionados ao span.
    """
    def decorador(func: Callable) -> Callable:
        span_nome = nome or f"{func.__module__}.{func.__qualname__}"

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with span_contextmanager(span_nome, atributos):
                return func(*args, **kwargs)

        return wrapper

    return decorador


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sanitizar_atributos(attrs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Converte valores de atributos para tipos aceitos pelo OpenTelemetry
    (str, int, float, bool).
    """
    resultado = {}
    for chave, valor in attrs.items():
        if isinstance(valor, (str, int, float, bool)):
            resultado[str(chave)] = valor
        else:
            resultado[str(chave)] = str(valor)
    return resultado


# ---------------------------------------------------------------------------
# Stubs no-op (quando OTEL não está instalado)
# ---------------------------------------------------------------------------

class _NoOpSpan:
    """Span no-op para quando OpenTelemetry não está disponível."""

    def set_attribute(self, key: str, value: Any) -> None:  # noqa: ARG002
        pass

    def set_status(self, *args: Any, **kwargs: Any) -> None:
        pass

    def record_exception(self, *args: Any, **kwargs: Any) -> None:
        pass

    def add_event(self, *args: Any, **kwargs: Any) -> None:
        pass


class _NoOpTracer:
    """Tracer no-op para quando OpenTelemetry não está disponível."""

    @contextmanager
    def start_as_current_span(
        self, name: str, **kwargs: Any  # noqa: ARG002
    ) -> Generator[_NoOpSpan, None, None]:
        yield _NoOpSpan()
