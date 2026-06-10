#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Configuração por Ambiente
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Carrega configurações de variáveis de ambiente e arquivo .env.
# Usa pydantic-settings quando disponível, com fallback para os.environ.
# =============================================================================

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

# Carregar .env automaticamente se existir
try:
    from dotenv import load_dotenv
    load_dotenv(override=False)   # Não sobrescreve vars já definidas
    _TEM_DOTENV = True
except ImportError:
    _TEM_DOTENV = False

try:
    from pydantic_settings import BaseSettings
    from pydantic import Field as PydanticField

    class Configuracao(BaseSettings):
        """
        Configuração completa do DM-Orchestrator.

        Todas as configurações podem ser definidas via:
        1. Variáveis de ambiente (prefixo DM_)
        2. Arquivo .env na raiz do projeto
        3. Valores padrão abaixo
        """

        # ---- LLM ----
        modelo: str = PydanticField("gpt-4.1-mini", alias="DM_MODEL",
                                    env="DM_MODEL", validation_alias="DM_MODEL")
        temperatura: float = PydanticField(0.7, env="DM_TEMPERATURE", validation_alias="DM_TEMPERATURE")
        max_tokens: int = PydanticField(4096, env="DM_MAX_TOKENS", validation_alias="DM_MAX_TOKENS")
        openai_api_key: str = PydanticField("", env="OPENAI_API_KEY", validation_alias="OPENAI_API_KEY")
        openai_base_url: Optional[str] = PydanticField(None, env="OPENAI_BASE_URL", validation_alias="OPENAI_BASE_URL")

        # ---- Execução ----
        max_workers: int = PydanticField(10, env="DM_MAX_WORKERS", validation_alias="DM_MAX_WORKERS")
        max_iteracoes_react: int = PydanticField(10, env="DM_MAX_REACT_ITERATIONS", validation_alias="DM_MAX_REACT_ITERATIONS")
        diretorio_dados: str = PydanticField("./dm_orch_data", env="DM_DATA_DIR", validation_alias="DM_DATA_DIR")

        # ---- Memória ----
        memoria_vetorial: bool = PydanticField(True, env="DM_VECTOR_MEMORY", validation_alias="DM_VECTOR_MEMORY")
        memoria_vetorial_dir: str = PydanticField("./dm_orch_data/vetorial", env="DM_VECTOR_DIR", validation_alias="DM_VECTOR_DIR")

        # ---- API ----
        api_key: str = PydanticField("", env="DM_API_KEY", validation_alias="DM_API_KEY")
        api_host: str = PydanticField("0.0.0.0", env="DM_API_HOST", validation_alias="DM_API_HOST")
        api_port: int = PydanticField(8000, env="DM_API_PORT", validation_alias="DM_API_PORT")
        api_reload: bool = PydanticField(False, env="DM_API_RELOAD", validation_alias="DM_API_RELOAD")

        # ---- Logging ----
        log_level: str = PydanticField("INFO", env="DM_LOG_LEVEL", validation_alias="DM_LOG_LEVEL")
        log_json: bool = PydanticField(False, env="DM_LOG_JSON", validation_alias="DM_LOG_JSON")

        # ---- Obsidian ----
        obsidian_host: str = PydanticField("https://127.0.0.1:27124", env="OBSIDIAN_HOST", validation_alias="OBSIDIAN_HOST")
        obsidian_key: str = PydanticField("", env="OBSIDIAN_KEY", validation_alias="OBSIDIAN_KEY")

        # ---- Busca ----
        brave_api_key: str = PydanticField("", env="BRAVE_API_KEY", validation_alias="BRAVE_API_KEY")
        serpapi_key: str = PydanticField("", env="SERPAPI_KEY", validation_alias="SERPAPI_KEY")

        model_config = {"extra": "ignore", "env_file": ".env", "env_file_encoding": "utf-8"}

        def to_dict(self) -> Dict[str, Any]:
            """Converte para dict compatível com Orquestrador."""
            return {
                "modelo": self.modelo,
                "temperatura": self.temperatura,
                "max_tokens": self.max_tokens,
                "max_workers": self.max_workers,
                "diretorio_dados": self.diretorio_dados,
                "usar_memoria_vetorial": self.memoria_vetorial,
                "openai_base_url": self.openai_base_url,
            }

    _TEM_PYDANTIC = True

except ImportError:
    # Fallback sem pydantic-settings
    _TEM_PYDANTIC = False

    class Configuracao:  # type: ignore
        """Configuração simples via os.environ (fallback sem pydantic-settings)."""

        def __init__(self):
            self.modelo = os.environ.get("DM_MODEL", "gpt-4.1-mini")
            self.temperatura = float(os.environ.get("DM_TEMPERATURE", "0.7"))
            self.max_tokens = int(os.environ.get("DM_MAX_TOKENS", "4096"))
            self.openai_api_key = os.environ.get("OPENAI_API_KEY", "")
            self.openai_base_url = os.environ.get("OPENAI_BASE_URL") or None
            self.max_workers = int(os.environ.get("DM_MAX_WORKERS", "10"))
            self.diretorio_dados = os.environ.get("DM_DATA_DIR", "./dm_orch_data")
            self.memoria_vetorial = os.environ.get("DM_VECTOR_MEMORY", "true").lower() == "true"
            self.api_key = os.environ.get("DM_API_KEY", "")
            self.api_host = os.environ.get("DM_API_HOST", "0.0.0.0")
            self.api_port = int(os.environ.get("DM_API_PORT", "8000"))
            self.api_reload = os.environ.get("DM_API_RELOAD", "false").lower() == "true"
            self.log_level = os.environ.get("DM_LOG_LEVEL", "INFO")
            self.log_json = os.environ.get("DM_LOG_JSON", "false").lower() == "true"
            self.obsidian_host = os.environ.get("OBSIDIAN_HOST", "https://127.0.0.1:27124")
            self.obsidian_key = os.environ.get("OBSIDIAN_KEY", "")
            self.brave_api_key = os.environ.get("BRAVE_API_KEY", "")
            self.serpapi_key = os.environ.get("SERPAPI_KEY", "")

        def to_dict(self) -> Dict[str, Any]:
            return {
                "modelo": self.modelo,
                "temperatura": self.temperatura,
                "max_tokens": self.max_tokens,
                "max_workers": self.max_workers,
                "diretorio_dados": self.diretorio_dados,
                "usar_memoria_vetorial": self.memoria_vetorial,
                "openai_base_url": self.openai_base_url,
            }
