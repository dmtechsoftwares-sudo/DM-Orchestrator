#!/usr/bin/env python3
# =============================================================================
#
#   ██████╗ ███╗   ███╗      ██████╗ ██████╗  ██████╗██╗  ██╗
#   ██╔══██╗████╗ ████║     ██╔═══██╗██╔══██╗██╔════╝██║  ██║
#   ██║  ██║██╔████╔██║     ██║   ██║██████╔╝██║     ███████║
#   ██║  ██║██║╚██╔╝██║     ██║   ██║██╔══██╗██║     ██╔══██║
#   ██████╔╝██║ ╚═╝ ██║     ╚██████╔╝██║  ██║╚██████╗██║  ██║
#   ╚═════╝ ╚═╝     ╚═╝      ╚═════╝ ╚═╝  ╚═╝ ╚═════╝╚═╝  ╚═╝
#
#   ███████╗███████╗████████╗██████╗  █████╗ ████████╗ ██████╗ ██████╗
#   ██╔════╝██╔════╝╚══██╔══╝██╔══██╗██╔══██╗╚══██╔══╝██╔═══██╗██╔══██╗
#   █████╗  ███████╗   ██║   ██████╔╝███████║   ██║   ██║   ██║██████╔╝
#   ██╔══╝  ╚════██║   ██║   ██╔══██╗██╔══██║   ██║   ██║   ██║██╔══██╗
#   ███████╗███████║   ██║   ██║  ██║██║  ██║   ██║   ╚██████╔╝██║  ██║
#   ╚══════╝╚══════╝   ╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝   ╚═╝    ╚═════╝ ╚═╝  ╚═╝
#
#   ╔═══════════════════════════════════════════════════════════════╗
#   ║  🎼  Orquestração Avançada de Modelos de IA  🤖              ║
#   ║                                                               ║
#   ║  Planner ➜ Router ➜ DAG ➜ [Agent₁ ∥ Agent₂ ∥ Agent₃]        ║
#   ║                    ↕           ↕                              ║
#   ║              MemóriaVetorial  MCP Server                      ║
#   ║                                                               ║
#   ║  "Uma IA que existe para fazer outras IAs trabalharem juntas" ║
#   ║   O maestro — sem ele, a orquestra é só barulho.             ║
#   ╚═══════════════════════════════════════════════════════════════╝
#
#   Autor : Eduardo Muniz Alves
#   Org   : DM Technology
#   Versão: 2.0.0
#   Licença: Apache 2.0
# =============================================================================

"""
DM-Orchestrator v2.0.0
Sistema de Orquestração Avançada de Modelos de IA

Uma IA maestro que coordena outras IAs:

  Arquitetura v2.0:
  ┌──────────────────────────────────────────────────────────────────┐
  │                       DM-Orchestrator                            │
  │                                                                  │
  │  ┌──────────┐   ┌──────────┐   ┌──────────────────────────────┐ │
  │  │ Planner  │──▶│  Router  │──▶│      DAG Executor            │ │
  │  │  (DAG)   │   │ (ReAct)  │   │  Agent₁ ∥ Agent₂ ∥ Agent₃   │ │
  │  └──────────┘   └──────────┘   └──────────────────────────────┘ │
  │       ↕               ↕                      ↕                  │
  │  ┌─────────────────────────┐   ┌─────────────────────────────┐  │
  │  │    Memória 4 camadas    │   │     MCP Servers              │  │
  │  │  ├── Curto Prazo        │   │  ├── Obsidian REST API       │  │
  │  │  ├── Longo Prazo (LRU)  │   │  ├── Brave Search           │  │
  │  │  ├── Episódica          │   │  └── Ferramentas Customizadas│  │
  │  │  └── Vetorial (ChromaDB)│   └─────────────────────────────┘  │
  │  └─────────────────────────┘                                     │
  │                                                                  │
  │  Agentes: ObsidianAgent | PesquisaAgent | CodigoAgent |          │
  │           DocumentoAgent | SintesisAgent                         │
  └──────────────────────────────────────────────────────────────────┘

Início rápido:
    pip install dm-orchestrator[all]
    cp .env.example .env          # configure OPENAI_API_KEY
    dm-orchestrator api           # http://localhost:8000/docs
"""

__version__ = "2.0.0"
__author__ = "Eduardo Muniz Alves"
__company__ = "DM Technology"
__email__ = "contato@dmtechnology.com.br"
__license__ = "Apache-2.0"
__url__ = "https://github.com/dmtechsoftwares-sudo/DM-Orchestrator"
