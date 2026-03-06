#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Tipos Base e Protocolos
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# "Tipos bem definidos são a fundação de qualquer sistema sério.
#  Se os tipos estão errados, o resto é castelo de areia."
# =============================================================================

from __future__ import annotations

import uuid
import time
import json
from enum import Enum
from dataclasses import dataclass, field, asdict
from typing import (
    Any, Dict, List, Optional, Callable, Awaitable,
    Union, TypeVar, Generic, Protocol, runtime_checkable
)


# =============================================================================
# Enumerações
# =============================================================================

class StatusTarefa(Enum):
    """Status de uma tarefa no pipeline de execução."""
    PENDENTE    = "pendente"
    PLANEJANDO  = "planejando"
    ROTEANDO    = "roteando"
    EXECUTANDO  = "executando"
    AGUARDANDO  = "aguardando"     # Esperando dependências
    CONCLUIDA   = "concluida"
    FALHA       = "falha"
    CANCELADA   = "cancelada"
    TIMEOUT     = "timeout"


class TipoAgente(Enum):
    """Tipos de agentes no sistema."""
    ORQUESTRADOR  = "orquestrador"   # Coordena outros agentes
    ESPECIALISTA  = "especialista"   # Executa tarefas específicas
    ROTEADOR      = "roteador"       # Decide para onde enviar
    AVALIADOR     = "avaliador"      # Avalia resultados
    PLANEJADOR    = "planejador"     # Decompõe tarefas


class TipoFerramenta(Enum):
    """Tipos de ferramentas disponíveis."""
    FUNCAO     = "funcao"       # Função Python callable
    MCP        = "mcp"          # Ferramenta via MCP server
    API        = "api"          # API REST externa
    SHELL      = "shell"        # Comando de shell
    MODELO     = "modelo"       # Chamada a um LLM


class PrioridadeTarefa(Enum):
    """Prioridade de execução."""
    CRITICA  = 0
    ALTA     = 1
    NORMAL   = 2
    BAIXA    = 3


class ProtocoloComunicacao(Enum):
    """Protocolos de comunicação entre agentes."""
    DIRETO       = "direto"        # Chamada direta
    BROADCAST    = "broadcast"     # Para todos os agentes
    ROUND_ROBIN  = "round_robin"   # Rotação circular
    HIERARQUICO  = "hierarquico"   # Árvore de comando
    CONSENSO     = "consenso"      # Votação/debate


# =============================================================================
# Dataclasses Base
# =============================================================================

@dataclass
class Mensagem:
    """
    Mensagem trocada entre agentes no sistema.
    
    "Mensagem: a unidade atômica de comunicação entre agentes.
     Se dois agentes não trocam mensagens, eles não existem um pro outro."
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    remetente: str = ""
    destinatario: str = ""
    conteudo: Any = None
    tipo: str = "texto"
    timestamp: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, default=str)


@dataclass
class Tarefa:
    """
    Representa uma tarefa a ser executada pelo orquestrador.
    
    Uma tarefa pode ser atômica ou composta (decomposta em sub-tarefas).
    
    "Tarefa: o que precisa ser feito. Simples assim.
     A complexidade está em COMO fazer, não no QUE fazer."
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    descricao: str = ""
    tipo: str = "geral"
    status: StatusTarefa = StatusTarefa.PENDENTE
    prioridade: PrioridadeTarefa = PrioridadeTarefa.NORMAL
    
    # Entrada e saída
    entrada: Dict[str, Any] = field(default_factory=dict)
    saida: Optional[Any] = None
    erro: Optional[str] = None
    
    # Dependências (IDs de tarefas que precisam terminar antes)
    dependencias: List[str] = field(default_factory=list)
    sub_tarefas: List[str] = field(default_factory=list)
    tarefa_pai: Optional[str] = None
    
    # Execução
    agente_designado: Optional[str] = None
    ferramentas_necessarias: List[str] = field(default_factory=list)
    
    # Timing
    criado_em: float = field(default_factory=time.time)
    iniciado_em: Optional[float] = None
    concluido_em: Optional[float] = None
    timeout_segundos: float = 300.0  # 5 minutos padrão
    
    # Retry
    tentativas: int = 0
    max_tentativas: int = 3
    
    # Contexto
    contexto: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def duracao(self) -> Optional[float]:
        """Duração da execução em segundos."""
        if self.iniciado_em and self.concluido_em:
            return self.concluido_em - self.iniciado_em
        return None
    
    @property
    def esta_completa(self) -> bool:
        return self.status in (StatusTarefa.CONCLUIDA, StatusTarefa.FALHA,
                               StatusTarefa.CANCELADA, StatusTarefa.TIMEOUT)
    
    @property
    def pode_executar(self) -> bool:
        """Verifica se todas as dependências foram satisfeitas."""
        return self.status == StatusTarefa.PENDENTE and len(self.dependencias) == 0
    
    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d['status'] = self.status.value
        d['prioridade'] = self.prioridade.value
        return d


@dataclass
class ResultadoExecucao:
    """
    Resultado da execução de uma tarefa ou ferramenta.
    
    "Resultado: o que sobra depois que o trabalho é feito.
     Pode ser ouro ou pode ser lixo. Depende do agente."
    """
    sucesso: bool
    dados: Any = None
    erro: Optional[str] = None
    tempo_execucao: float = 0.0
    agente: str = ""
    ferramenta: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    logs: List[str] = field(default_factory=list)


@dataclass
class ConfiguracaoModelo:
    """Configuração para um modelo de linguagem."""
    nome: str = "gpt-4.1-mini"
    provedor: str = "openai"
    temperatura: float = 0.7
    max_tokens: int = 4096
    top_p: float = 1.0
    api_key_env: str = "OPENAI_API_KEY"
    base_url: Optional[str] = None
    parametros_extras: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ConfiguracaoMCP:
    """Configuração para conexão com um servidor MCP."""
    nome: str = ""
    comando: Optional[str] = None       # Para STDIO transport
    args: List[str] = field(default_factory=list)
    url: Optional[str] = None           # Para HTTP transport
    headers: Dict[str, str] = field(default_factory=dict)
    env: Dict[str, str] = field(default_factory=dict)
    timeout: float = 30.0


@dataclass
class DefinicaoFerramenta:
    """
    Definição de uma ferramenta disponível no sistema.
    
    Compatível com o formato MCP de definição de tools.
    """
    nome: str
    descricao: str
    tipo: TipoFerramenta = TipoFerramenta.FUNCAO
    parametros: Dict[str, Any] = field(default_factory=dict)  # JSON Schema
    retorno: Dict[str, Any] = field(default_factory=dict)
    handler: Optional[Callable] = None
    mcp_server: Optional[str] = None
    requer_confirmacao: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def schema_json(self) -> Dict[str, Any]:
        """Retorna o schema no formato JSON Schema / MCP."""
        return {
            "name": self.nome,
            "description": self.descricao,
            "inputSchema": {
                "type": "object",
                "properties": self.parametros,
            }
        }


# =============================================================================
# Protocolos (Interfaces)
# =============================================================================

@runtime_checkable
class Executavel(Protocol):
    """Protocolo para qualquer coisa que pode ser executada."""
    
    def executar(self, entrada: Dict[str, Any]) -> ResultadoExecucao:
        """Executa com a entrada fornecida e retorna resultado."""
        ...


@runtime_checkable
class Planejavel(Protocol):
    """Protocolo para componentes que podem planejar."""
    
    def planejar(self, tarefa: Tarefa) -> List[Tarefa]:
        """Decompõe uma tarefa em sub-tarefas."""
        ...


@runtime_checkable
class Roteavel(Protocol):
    """Protocolo para componentes que podem rotear."""
    
    def rotear(self, tarefa: Tarefa) -> str:
        """Decide qual agente deve executar a tarefa."""
        ...


# =============================================================================
# Exceções
# =============================================================================

class OrquestradorErro(Exception):
    """Erro base do orquestrador."""
    pass

class TarefaTimeoutErro(OrquestradorErro):
    """Tarefa excedeu o tempo limite."""
    pass

class AgenteNaoEncontradoErro(OrquestradorErro):
    """Agente solicitado não existe no registro."""
    pass

class FerramentaNaoEncontradaErro(OrquestradorErro):
    """Ferramenta solicitada não existe no registro."""
    pass

class DependenciaCicloErro(OrquestradorErro):
    """Detectado ciclo nas dependências de tarefas."""
    pass

class MCPConexaoErro(OrquestradorErro):
    """Erro de conexão com servidor MCP."""
    pass

class ModeloErro(OrquestradorErro):
    """Erro ao chamar modelo de linguagem."""
    pass
