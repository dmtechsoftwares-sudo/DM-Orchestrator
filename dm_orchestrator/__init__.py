"""
DM-Orchestrator: Sistema de Orquestração Avançada de Modelos de IA
===================================================================

Autor: Eduardo Muniz Alves | DM Technology

Um orquestrador que coordena múltiplos agentes, modelos e ferramentas
para executar qualquer tipo de tarefa. Implementa o protocolo MCP
(Model Context Protocol) e padrões avançados de orquestração multi-agente.

"Uma IA que existe apenas para fazer outras IAs trabalharem juntas.
 O maestro da orquestra. Ele não toca nenhum instrumento,
 mas sem ele, é só barulho."

Arquitetura:
    ┌─────────────────────────────────────────────┐
    │              DM-Orchestrator                │
    │  ┌─────────┐  ┌──────────┐  ┌───────────┐  │
    │  │ Planner │→ │ Router   │→ │ Executor  │  │
    │  └─────────┘  └──────────┘  └───────────┘  │
    │       ↕            ↕             ↕          │
    │  ┌─────────┐  ┌──────────┐  ┌───────────┐  │
    │  │ Memory  │  │  Tools   │  │  Models   │  │
    │  └─────────┘  └──────────┘  └───────────┘  │
    │                    ↕                        │
    │            ┌──────────────┐                 │
    │            │ MCP Servers  │                 │
    │            └──────────────┘                 │
    └─────────────────────────────────────────────┘
"""

__version__ = "1.0.0"
__author__ = "Eduardo Muniz Alves"
__company__ = "DM Technology"
