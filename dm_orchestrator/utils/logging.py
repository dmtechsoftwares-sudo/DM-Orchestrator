#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Logging Estruturado
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
# =============================================================================

import logging
import json
import sys
import os
import time
from typing import Any, Dict, Optional


class _JsonFormatter(logging.Formatter):
    """Formata log entries como JSON para facilitar parsing em produção."""

    def format(self, record: logging.LogRecord) -> str:
        entry: Dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        extra = {
            k: v for k, v in record.__dict__.items()
            if k not in logging.LogRecord.__dict__ and k not in (
                "args", "asctime", "created", "exc_info", "exc_text",
                "filename", "funcName", "id", "levelname", "levelno",
                "lineno", "module", "msecs", "message", "msg", "name",
                "pathname", "process", "processName", "relativeCreated",
                "stack_info", "thread", "threadName",
            )
        }
        if extra:
            entry["ctx"] = extra
        return json.dumps(entry, ensure_ascii=False, default=str)


def setup_logging(
    level: str = "INFO",
    json_output: bool = False,
    logger_name: str = "dm_orchestrator",
) -> logging.Logger:
    """
    Configura e retorna o logger raiz do DM-Orchestrator.

    Args:
        level: Nível de log (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        json_output: Se True, emite JSON por linha (produção).
                     Se False, emite texto legível (desenvolvimento).
        logger_name: Nome do logger raiz.

    Returns:
        Logger configurado.
    """
    log_level = getattr(logging, level.upper(), logging.INFO)
    logger = logging.getLogger(logger_name)

    if logger.handlers:
        return logger  # já configurado

    logger.setLevel(log_level)
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(log_level)

    if json_output:
        handler.setFormatter(_JsonFormatter())
    else:
        fmt = (
            "%(asctime)s [%(levelname)s] %(name)s — %(message)s"
        )
        handler.setFormatter(logging.Formatter(fmt, datefmt="%Y-%m-%d %H:%M:%S"))

    logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """
    Retorna um logger filho do logger raiz do DM-Orchestrator.

    Uso:
        log = get_logger(__name__)
        log.info("Mensagem", extra={"tarefa_id": "abc"})
    """
    _use_json = os.environ.get("DM_LOG_JSON", "0").lower() in ("1", "true", "yes")
    _level = os.environ.get("DM_LOG_LEVEL", "INFO")
    root = setup_logging(level=_level, json_output=_use_json)

    if name and not name.startswith("dm_orchestrator"):
        full_name = f"dm_orchestrator.{name}"
    else:
        full_name = name or "dm_orchestrator"

    child = logging.getLogger(full_name)
    # Herda configuração do root — sem handlers adicionais
    return child
