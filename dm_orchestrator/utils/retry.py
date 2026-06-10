#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Utilitários de Retry com Backoff Exponencial
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
# =============================================================================

import time
import random
import functools
import logging
from typing import Any, Callable, Optional, Tuple, Type

log = logging.getLogger("dm_orchestrator.retry")


def retry_with_backoff(
    max_attempts: int = 4,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    jitter: bool = True,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
    on_retry: Optional[Callable[[int, Exception], None]] = None,
) -> Callable:
    """
    Decorador de retry com backoff exponencial e jitter.

    Fórmula de delay: min(base_delay * 2^(attempt-1) + jitter, max_delay)

    Args:
        max_attempts: Número máximo de tentativas (incluindo a primeira).
        base_delay: Delay inicial em segundos.
        max_delay: Cap máximo de delay.
        jitter: Se True, adiciona ruído aleatório ao delay (evita thundering herd).
        exceptions: Tupla de exceções que disparam retry.
        on_retry: Callback opcional chamado a cada retry com (attempt, exception).

    Exemplo:
        @retry_with_backoff(max_attempts=3, exceptions=(ConnectionError, TimeoutError))
        def chamar_api():
            ...

        # Ou em runtime:
        resultado = retry(minha_funcao, args=(arg1,), max_attempts=5)
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exc: Optional[Exception] = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    if attempt == max_attempts:
                        log.error(
                            "Todas %d tentativas esgotadas para '%s': %s",
                            max_attempts, func.__name__, exc,
                        )
                        raise

                    delay = min(base_delay * (2 ** (attempt - 1)), max_delay)
                    if jitter:
                        delay += random.uniform(0, delay * 0.2)

                    log.warning(
                        "Tentativa %d/%d falhou para '%s': %s. "
                        "Retentando em %.2fs...",
                        attempt, max_attempts, func.__name__, exc, delay,
                    )
                    if on_retry:
                        on_retry(attempt, exc)
                    time.sleep(delay)
            raise last_exc  # pragma: no cover – logicamente inalcançável
        return wrapper
    return decorator


def retry(
    func: Callable,
    args: tuple = (),
    kwargs: Optional[dict] = None,
    max_attempts: int = 4,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    jitter: bool = True,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
) -> Any:
    """
    Versão funcional do retry, sem necessidade de decorador.

    Exemplo:
        resultado = retry(chamar_api, args=(url,), max_attempts=3)
    """
    wrapped = retry_with_backoff(
        max_attempts=max_attempts,
        base_delay=base_delay,
        max_delay=max_delay,
        jitter=jitter,
        exceptions=exceptions,
    )(func)
    return wrapped(*(args or ()), **(kwargs or {}))
