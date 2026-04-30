#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Agente Base
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Classe base para todos os agentes especializados.
# Define a interface padrão, ciclo de vida e integração com
# memória, ferramentas e modelos.
# =============================================================================

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from dm_orchestrator.core.types import (
    Tarefa, ResultadoExecucao, StatusTarefa, TipoAgente,
)
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)


class AgenteBase(ABC):
    """
    Classe base para todos os agentes do DM-Orchestrator.

    Um agente é uma entidade autônoma que recebe uma tarefa,
    decide como executá-la (possivelmente usando ferramentas e LLMs),
    e retorna um resultado estruturado.

    Ciclo de vida:
        1. __init__  → configuração e dependências
        2. inicializar() → setup de conexões/recursos externos
        3. executar(tarefa) → loop ReAct
        4. encerrar() → cleanup

    Subclasses devem implementar apenas `_executar_interno`.
    """

    tipo: TipoAgente = TipoAgente.ESPECIALISTA
    capacidades: List[str] = []
    max_concorrencia: int = 3

    def __init__(
        self,
        nome: str,
        modelo: Optional[Any] = None,
        registro: Optional[Any] = None,
        memoria: Optional[Any] = None,
        config: Optional[Dict[str, Any]] = None,
    ):
        self.nome = nome
        self.modelo = modelo
        self.registro = registro
        self.memoria = memoria
        self.config = config or {}
        self._inicializado = False
        self._tarefas_em_execucao = 0

    # -----------------------------------------------------------------------
    # Interface pública
    # -----------------------------------------------------------------------

    def inicializar(self) -> bool:
        """
        Setup de recursos externos (conexões, autenticação, etc.)

        Retorna True se o agente está pronto para executar tarefas.
        Subclasses podem sobrescrever; devem chamar super().inicializar().
        """
        self._inicializado = True
        log.info("Agente '%s' inicializado", self.nome)
        return True

    def executar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """
        Executa uma tarefa com tracking de timing e erros.

        Delega para `_executar_interno` que subclasses implementam.
        """
        inicio = time.time()
        self._tarefas_em_execucao += 1
        log.info("Agente '%s' iniciando tarefa: %s", self.nome, tarefa.descricao[:80])

        try:
            resultado = self._executar_interno(tarefa)
            resultado.agente = self.nome
            resultado.tempo_execucao = time.time() - inicio

            status = "✓" if resultado.sucesso else "✗"
            log.info(
                "Agente '%s' [%s] concluiu em %.2fs",
                self.nome, status, resultado.tempo_execucao,
            )
            return resultado

        except Exception as e:
            tempo = time.time() - inicio
            log.error("Agente '%s' lançou exceção: %s", self.nome, e, exc_info=True)
            return ResultadoExecucao(
                sucesso=False,
                erro=str(e),
                agente=self.nome,
                tempo_execucao=tempo,
            )
        finally:
            self._tarefas_em_execucao -= 1

    def encerrar(self) -> None:
        """Cleanup de recursos. Subclasses podem sobrescrever."""
        self._inicializado = False
        log.debug("Agente '%s' encerrado", self.nome)

    @property
    def disponivel(self) -> bool:
        """True se o agente pode aceitar mais tarefas."""
        return (
            self._inicializado
            and self._tarefas_em_execucao < self.max_concorrencia
        )

    # -----------------------------------------------------------------------
    # Abstract
    # -----------------------------------------------------------------------

    @abstractmethod
    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        """
        Lógica principal do agente.

        Deve ser implementado por cada subclasse.
        """
        ...

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def _consultar_modelo(
        self,
        prompt: str,
        sistema: Optional[str] = None,
        ferramentas: Optional[List[Dict]] = None,
    ) -> str:
        """Consulta o modelo de linguagem de forma simplificada."""
        if self.modelo is None:
            return f"[Agente {self.nome}: modelo não configurado]"

        mensagens = []
        if sistema:
            mensagens.append({"role": "system", "content": sistema})
        mensagens.append({"role": "user", "content": prompt})

        if ferramentas:
            resp = self.modelo.completar(mensagens, ferramentas=ferramentas)
        else:
            resp = self.modelo.completar(mensagens)

        return resp.get("conteudo", resp.get("erro", ""))

    def _adicionar_memoria(self, texto: str, tipo: str = "mensagem") -> None:
        """Adiciona item à memória de curto prazo se disponível."""
        if self.memoria:
            self.memoria.curto_prazo.adicionar(texto, tipo=tipo, origem=self.nome)

    def info(self) -> Dict[str, Any]:
        """Retorna metadados do agente."""
        return {
            "nome": self.nome,
            "tipo": self.tipo.value,
            "capacidades": self.capacidades,
            "inicializado": self._inicializado,
            "em_execucao": self._tarefas_em_execucao,
            "disponivel": self.disponivel,
        }
