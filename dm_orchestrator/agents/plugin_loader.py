#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Plugin Loader — Carregamento Dinâmico de Agentes
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Permite carregar agentes personalizados de arquivos .py externos sem
# reiniciar o servidor. Suporta:
#   - Carregamento de um arquivo .py específico
#   - Escaneamento de um diretório (*.py)
#   - Registry em memória com controle de versão
#   - Hot-reload individual por plugin
#
# Exemplo de uso:
#   loader = PluginLoader(diretorio="./meus_agentes")
#   loader.escanear()
#   agente = loader.instanciar("MeuAgente", nome="meu_agente")
#
# Convenções para plugins:
#   - Devem conter pelo menos uma classe que herde de AgenteBase
#   - O arquivo pode ter qualquer nome (prefixo "_" é ignorado)
#   - A classe pode opcionalmente definir:
#       PLUGIN_NOME     = "nome_amigavel"     (str)
#       PLUGIN_VERSAO   = "1.0.0"             (str)
#       PLUGIN_DESCRICAO = "descrição curta"  (str)
# =============================================================================

from __future__ import annotations

import importlib.util
import inspect
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Type

from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Metadados de plugin
# ---------------------------------------------------------------------------

@dataclass
class MetadadosPlugin:
    """Informações sobre um plugin carregado."""
    nome_classe: str
    nome_amigavel: str
    versao: str
    descricao: str
    caminho: str
    nome_modulo: str
    classe: Type[AgenteBase]
    erros: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "nome_classe": self.nome_classe,
            "nome_amigavel": self.nome_amigavel,
            "versao": self.versao,
            "descricao": self.descricao,
            "caminho": self.caminho,
            "capacidades": getattr(self.classe, "capacidades", []),
        }


# ---------------------------------------------------------------------------
# Plugin Loader principal
# ---------------------------------------------------------------------------

class PluginLoader:
    """
    Carregador dinâmico de agentes externos.

    Escaneia um diretório por arquivos ``.py`` e importa qualquer classe
    que herde de :class:`~dm_orchestrator.agents.base_agent.AgenteBase`,
    tornando-a disponível para instanciação e registro no :class:`Roteador`.

    Exemplo::

        # meus_agentes/tradutor_agent.py
        from dm_orchestrator.agents.base_agent import AgenteBase
        from dm_orchestrator.core.types import Tarefa, ResultadoExecucao

        class TradutorAgent(AgenteBase):
            PLUGIN_NOME = "tradutor"
            PLUGIN_VERSAO = "1.0.0"
            PLUGIN_DESCRICAO = "Traduz textos usando LLM"
            capacidades = ["traducao", "texto"]

            def _executar_interno(self, tarefa):
                return ResultadoExecucao(sucesso=True, dados="texto traduzido")

    Depois::

        loader = PluginLoader("./meus_agentes")
        loader.escanear()
        agente = loader.instanciar("TradutorAgent", nome="tradutor")
    """

    def __init__(self, diretorio: Optional[str] = None) -> None:
        self._diretorio = Path(diretorio) if diretorio else None
        # nome_classe → MetadadosPlugin
        self._registry: Dict[str, MetadadosPlugin] = {}

    # -----------------------------------------------------------------------
    # Interface pública
    # -----------------------------------------------------------------------

    def escanear(self, diretorio: Optional[str] = None) -> List[MetadadosPlugin]:
        """
        Escaneia ``diretorio`` (ou o configurado no __init__) por plugins.

        Ignora arquivos cujo nome começa com ``_``.

        Returns:
            Lista de :class:`MetadadosPlugin` carregados com sucesso.
        """
        alvo = Path(diretorio) if diretorio else self._diretorio
        if not alvo:
            raise ValueError("Diretório de plugins não configurado")
        if not alvo.is_dir():
            raise FileNotFoundError(f"Diretório de plugins não encontrado: {alvo}")

        carregados: List[MetadadosPlugin] = []
        for arquivo in sorted(alvo.glob("*.py")):
            if arquivo.name.startswith("_"):
                continue
            metas = self.carregar_arquivo(str(arquivo))
            carregados.extend(metas)

        log.info("PluginLoader: %d plugin(s) carregado(s) de '%s'", len(carregados), alvo)
        return carregados

    def carregar_arquivo(self, caminho: str) -> List[MetadadosPlugin]:
        """
        Carrega um arquivo ``.py`` específico e registra todos os agentes nele.

        Args:
            caminho: Caminho absoluto ou relativo ao arquivo ``.py``.

        Returns:
            Lista de :class:`MetadadosPlugin` encontrados no arquivo.
        """
        path = Path(caminho).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Plugin não encontrado: {path}")
        if path.suffix != ".py":
            raise ValueError(f"Plugin deve ser um arquivo .py: {path}")

        nome_modulo = f"_dm_plugin_{path.stem}"
        try:
            modulo = self._importar_modulo(nome_modulo, path)
        except Exception as e:
            log.error("PluginLoader: erro ao importar '%s': %s", path.name, e)
            return []

        metas = []
        for _, obj in inspect.getmembers(modulo, inspect.isclass):
            if not self._e_agente_valido(obj):
                continue
            meta = self._extrair_metadados(obj, str(path), nome_modulo)
            self._registry[obj.__name__] = meta
            metas.append(meta)
            log.debug(
                "PluginLoader: registrado '%s' v%s de '%s'",
                meta.nome_amigavel, meta.versao, path.name,
            )

        return metas

    def instanciar(
        self,
        nome_classe: str,
        nome: Optional[str] = None,
        **kwargs: Any,
    ) -> AgenteBase:
        """
        Instancia um agente carregado pelo seu nome de classe.

        Args:
            nome_classe: Nome exato da classe (ex: ``"TradutorAgent"``).
            nome: Nome da instância do agente. Padrão: nome_amigavel do plugin.
            **kwargs: Argumentos adicionais passados ao ``__init__``.

        Returns:
            Instância do agente, já inicializada.

        Raises:
            KeyError: Se o plugin não estiver registrado.
        """
        if nome_classe not in self._registry:
            disponiveis = sorted(self._registry.keys())
            raise KeyError(
                f"Plugin '{nome_classe}' não encontrado. "
                f"Disponíveis: {disponiveis}"
            )

        meta = self._registry[nome_classe]
        nome_inst = nome or meta.nome_amigavel
        agente = meta.classe(nome=nome_inst, **kwargs)
        agente.inicializar()
        return agente

    def listar(self) -> List[Dict[str, Any]]:
        """Retorna lista de metadados de todos os plugins registrados."""
        return [m.to_dict() for m in self._registry.values()]

    def remover(self, nome_classe: str) -> bool:
        """Remove um plugin do registry. Retorna True se removido."""
        if nome_classe in self._registry:
            meta = self._registry.pop(nome_classe)
            # Remover módulo do sys.modules para liberar memória
            if meta.nome_modulo in sys.modules:
                del sys.modules[meta.nome_modulo]
            log.debug("PluginLoader: plugin '%s' removido", nome_classe)
            return True
        return False

    def recarregar(self, nome_classe: str) -> Optional[MetadadosPlugin]:
        """
        Recarrega um plugin já registrado do disco.

        Útil para hot-reload sem reiniciar o servidor.
        """
        if nome_classe not in self._registry:
            return None

        meta = self._registry[nome_classe]
        # Remover do sys.modules para forçar reimportação
        if meta.nome_modulo in sys.modules:
            del sys.modules[meta.nome_modulo]

        novos = self.carregar_arquivo(meta.caminho)
        for m in novos:
            if m.nome_classe == nome_classe:
                return m
        return None

    @property
    def total(self) -> int:
        """Total de plugins registrados."""
        return len(self._registry)

    # -----------------------------------------------------------------------
    # Internos
    # -----------------------------------------------------------------------

    @staticmethod
    def _importar_modulo(nome: str, path: Path) -> Any:
        """Importa dinamicamente um módulo a partir de um caminho."""
        spec = importlib.util.spec_from_file_location(nome, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Não foi possível criar spec para '{path}'")
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[nome] = modulo
        spec.loader.exec_module(modulo)
        return modulo

    @staticmethod
    def _e_agente_valido(cls: type) -> bool:
        """
        True se a classe é um agente concreto válido.

        Critérios:
        - Herda de AgenteBase
        - Não é AgenteBase em si
        - Não é abstrata (implementa _executar_interno)
        """
        if cls is AgenteBase:
            return False
        if not (inspect.isclass(cls) and issubclass(cls, AgenteBase)):
            return False
        # Verificar se _executar_interno está implementado
        if inspect.isabstract(cls):
            return False
        # Checar se _executar_interno foi sobrescrito
        if "_executar_interno" not in cls.__dict__:
            # Pode estar implementado em superclasse intermediária — ainda válido
            try:
                method = getattr(cls, "_executar_interno")
                return not getattr(method, "__isabstractmethod__", False)
            except AttributeError:
                return False
        return True

    @staticmethod
    def _extrair_metadados(
        cls: Type[AgenteBase],
        caminho: str,
        nome_modulo: str,
    ) -> MetadadosPlugin:
        """Extrai metadados de uma classe de agente plugin."""
        return MetadadosPlugin(
            nome_classe=cls.__name__,
            nome_amigavel=getattr(cls, "PLUGIN_NOME", cls.__name__.lower().replace("agent", "")),
            versao=getattr(cls, "PLUGIN_VERSAO", "1.0.0"),
            descricao=getattr(cls, "PLUGIN_DESCRICAO", cls.__doc__ or ""),
            caminho=caminho,
            nome_modulo=nome_modulo,
            classe=cls,
        )
