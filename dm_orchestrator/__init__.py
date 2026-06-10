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
DM-Orchestrator v3.0.0
Sistema de Orquestração Avançada de Modelos de IA

Uma IA maestro que coordena outras IAs:

  Arquitetura v3.0:
  ┌──────────────────────────────────────────────────────────────────┐
  │                       DM-Orchestrator                            │
  │                                                                  │
  │  ┌─────────────┐  ┌──────────┐  ┌──────────────────────────────┐│
  │  │Planner(LLM) │─▶│  Router  │─▶│      DAG Executor            ││
  │  │  + fallback │  │ (ReAct)  │  │  Agent₁ ∥ Agent₂ ∥ Agent₃   ││
  │  └─────────────┘  └──────────┘  └──────────────────────────────┘│
  │        ↕               ↕                      ↕                  │
  │  ┌─────────────────────────┐  ┌─────────────────────────────┐   │
  │  │  Auto-Reflexão (ReAct)  │  │     MCP Servers             │   │
  │  │  ├── Avaliação LLM      │  │  ├── Obsidian REST API      │   │
  │  │  ├── Re-planejamento    │  │  ├── Brave Search            │   │
  │  │  └── Score / Lacunas    │  │  └── Ferramentas Custom     │   │
  │  └─────────────────────────┘  └─────────────────────────────┘   │
  │                                                                  │
  │  ┌─────────────────────────┐  ┌─────────────────────────────┐   │
  │  │    Memória 4 camadas    │  │  Plugin Loader              │   │
  │  │  ├── Curto Prazo        │  │  ├── Agentes Externos .py   │   │
  │  │  ├── Longo Prazo (LRU)  │  │  ├── Hot-Reload             │   │
  │  │  ├── Episódica          │  │  └── Registry Dinâmico      │   │
  │  │  └── Vetorial (ChromaDB)│  └─────────────────────────────┘   │
  │  └─────────────────────────┘                                     │
  │                                                                  │
  │  Agentes: ObsidianAgent | PesquisaAgent | CodigoAgent |          │
  │           DocumentoAgent | SintesisAgent | GitHubAgent           │
  └──────────────────────────────────────────────────────────────────┘

Início rápido:
    pip install dm-orchestrator[all]
    cp .env.example .env          # configure OPENAI_API_KEY
    dm-orchestrator api           # http://localhost:8000/docs
"""

__version__ = "3.0.0"
__author__ = "Eduardo Muniz Alves"
__company__ = "DM Technology"
__email__ = "contato@dmtechnology.com.br"
__license__ = "Apache-2.0"
__url__ = "https://github.com/dmtechsoftwares-sudo/DM-Orchestrator"
