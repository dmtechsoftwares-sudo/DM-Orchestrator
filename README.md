<div align="center">

<!-- ═══════════════════════════════════════════════════════════════════
     DM-ORCHESTRATOR — Banner exclusivo do projeto
     SVG com gradiente escuro, circuitos eletrônicos, pipeline de agentes
     e tags de tecnologia — representando a identidade visual do projeto.
     ════════════════════════════════════════════════════════════════════ -->
<img src="assets/banner.svg" alt="DM-Orchestrator — Advanced AI Orchestration Framework" width="100%"/>

<br/>

<!-- Status badges row -->
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Versão](https://img.shields.io/badge/vers%C3%A3o-2.0.0-7c3aed?style=for-the-badge&logo=github&logoColor=white)](https://github.com/dmtechsoftwares-sudo/DM-Orchestrator/releases)
[![Licença Apache 2.0](https://img.shields.io/badge/Licen%C3%A7a-Apache%202.0-16a34a?style=for-the-badge)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/dmtechsoftwares-sudo/DM-Orchestrator/ci.yml?style=for-the-badge&label=CI&logo=github-actions&logoColor=white)](https://github.com/dmtechsoftwares-sudo/DM-Orchestrator/actions)

<!-- Tech stack badges -->
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-e11d48?style=flat-square&logo=database&logoColor=white)](https://www.trychroma.com)
[![OpenAI](https://img.shields.io/badge/OpenAI-412991?style=flat-square&logo=openai&logoColor=white)](https://platform.openai.com)
[![Docker](https://img.shields.io/badge/Docker-2496ed?style=flat-square&logo=docker&logoColor=white)](https://hub.docker.com)
[![MCP](https://img.shields.io/badge/MCP-Protocol-6d28d9?style=flat-square&logo=protocol&logoColor=white)](https://modelcontextprotocol.io)

<br/>

> **🎼 *"Uma IA que existe para fazer outras IAs trabalharem juntas."***
>
> *O maestro — sem ele, a orquestra é só barulho.*

<sub>Desenvolvido por <strong>Eduardo Muniz Alves</strong> — <strong>DM Technology</strong> · v2.0.0</sub>

</div>

---

## O que é isso?

O DM-Orchestrator é um framework de orquestração multi-agente que coordena modelos de linguagem, ferramentas e servidores MCP (Model Context Protocol) para executar qualquer tipo de tarefa. Ele recebe uma descrição em linguagem natural, decompõe em sub-tarefas, roteia para os agentes mais adequados, executa em paralelo quando possível, e agrega os resultados.

Pense nele como um **sistema operacional para IAs** — gerencia recursos, agenda tarefas, coordena processos e mantém memória compartilhada.

---

## 🚀 Início Rápido

```bash
# Instalar com todas as features
pip install dm-orchestrator[all]

# Configurar variáveis de ambiente
cp .env.example .env
# edite .env com sua OPENAI_API_KEY

# Iniciar API REST
dm-orchestrator api
# → http://localhost:8000/docs (Swagger UI)
```

```python
from dm_orchestrator.execution.executor_dag import Orquestrador

orch = Orquestrador()
resultado = orch.executar("Pesquise sobre inteligência artificial e escreva um resumo")
print(resultado.dados)
```

Via Docker:
```bash
cp .env.example .env  # configure OPENAI_API_KEY
docker compose up -d
# → API em http://localhost:8000
```

---

## 🏗️ Arquitetura v2.0

```
┌──────────────────────────────────────────────────────────────────┐
│                       DM-Orchestrator v2                         │
│                                                                  │
│  ┌──────────┐   ┌──────────┐   ┌──────────────────────────────┐ │
│  │ Planner  │──▶│  Router  │──▶│      DAG Executor            │ │
│  │  (DAG)   │   │ (ReAct)  │   │  Agent₁ ∥ Agent₂ ∥ Agent₃   │ │
│  └──────────┘   └──────────┘   └──────────────────────────────┘ │
│       ↕               ↕                      ↕                  │
│  ┌─────────────────────────┐   ┌─────────────────────────────┐  │
│  │    Memória 4 camadas    │   │     MCP + Ferramentas        │  │
│  │  ├── Curto Prazo        │   │  ├── Obsidian REST API       │  │
│  │  ├── Longo Prazo (LRU)  │   │  ├── Brave/Serp Search      │  │
│  │  ├── Episódica          │   │  └── Shell (sem injection)   │  │
│  │  └── Vetorial (ChromaDB)│   └─────────────────────────────┘  │
│  └─────────────────────────┘                                     │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │  FastAPI REST + WebSocket  │  pydantic-settings  │  .env    │ │
│  └─────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────┘
```

## 🧩 Componentes Principais

### Planejador (DecompositorTarefas)
Decompõe tarefas complexas em sub-tarefas atômicas usando análise de padrões. Reconhece automaticamente tarefas de pesquisa, análise de dados, criação de conteúdo, programação e tarefas multi-etapa.
**v2:** Detecção real de ciclos no DAG (lança `DependenciaCicloErro` ao invés de loop infinito).

### Roteador
Seleciona o agente mais adequado para cada tarefa usando um score composto:
- **Compatibilidade de capacidades** (40%): match entre requisitos da tarefa e habilidades do agente
- **Performance histórica** (30%): taxa de sucesso nas últimas 20 execuções
- **Disponibilidade** (30%): inverso da carga atual do agente

### Executor DAG
Executa sub-tarefas respeitando dependências, organizadas em um DAG (Directed Acyclic Graph).
**v2:** ThreadPoolExecutor persistente (singleton), timeout real via `Future.result(timeout=)`.

### Gerenciador de Memória
Quatro níveis de memória:
- **Curto prazo**: buffer circular para contexto da sessão
- **Longo prazo**: key-value com TTL e LRU eviction
- **Episódica**: histórico de execuções (integrado ao banco vetorial)
- **Vetorial** ⭐: ChromaDB + embeddings OpenAI para busca semântica real

### Agentes Especializados ⭐ (novo em v2)
- **ObsidianAgent**: lê/escreve notas, indexa vault, cria graph memory
- **PesquisaAgent**: Brave Search / SerpAPI / DuckDuckGo com síntese LLM
- **CodigoAgent**: gera, executa (sandbox segura), debug automático e revisa código
- **DocumentoAgent**: PDF, MD, TXT, CSV com chunking e RAG
- **SintesisAgent**: agrega resultados multi-agente em resposta coesa

### API REST + WebSocket ⭐ (novo em v2)
FastAPI com autenticação por Bearer token:
- `POST /v1/executar` — executa tarefa (síncrono)
- `WS   /v1/executar/stream` — streaming de progresso via WebSocket
- `GET  /v1/ferramentas` — lista schemas de todas as ferramentas
- `GET  /v1/memoria/estatisticas` — métricas de memória
- `POST /v1/memoria/buscar` — busca semântica na memória vetorial
- `GET  /healthz` — health check

### Cliente MCP
Implementação completa do Model Context Protocol:
- Transporte STDIO (processos locais via stdin/stdout)
- Transporte HTTP/SSE (servidores remotos)
- Lifecycle: initialize → operation → shutdown
- Descoberta e execução de ferramentas
- Leitura de recursos

### Registro de Ferramentas
Catálogo central de todas as ferramentas disponíveis:
- Funções Python (com decorador `@registro.registrar_funcao`)
- Comandos de shell
- APIs REST
- Ferramentas MCP (registradas automaticamente ao conectar servidor)

### Adaptador de Modelos
Interface unificada para diferentes provedores de LLM:
- OpenAI (GPT-4, GPT-4.1-mini)
- Compatíveis com OpenAI (Gemini, etc.)
- Suporte a function calling nativo

## Uso Rápido

```python
from dm_orchestrator.execution.executor_dag import Orquestrador

# Criar orquestrador
orch = Orquestrador({
    "modelo": "gpt-4.1-mini",
    "temperatura": 0.7,
    "max_workers": 10
})

# Registrar ferramenta personalizada
@orch.registro.registrar_funcao
def calcular_fibonacci(n: int) -> list:
    """Calcula os N primeiros números de Fibonacci."""
    fib = [0, 1]
    for i in range(2, n):
        fib.append(fib[-1] + fib[-2])
    return fib[:n]

# Executar tarefa
resultado = orch.executar(
    "Calcule os 20 primeiros números de Fibonacci",
    modo="direto"
)
print(resultado.dados)

# Tarefa complexa (decomposição automática)
resultado = orch.executar(
    "Primeiro pesquise sobre redes neurais convolucionais, "
    "depois analise as arquiteturas mais populares, "
    "por fim gere um relatório comparativo"
)
```

## Conectando Servidores MCP

```python
from dm_orchestrator.core.types import ConfiguracaoMCP

# Conectar servidor MCP via STDIO
orch.conectar_mcp("notion", ConfiguracaoMCP(
    nome="notion",
    comando="npx",
    args=["-y", "@notionhq/notion-mcp-server"],
    env={"NOTION_API_KEY": "seu-token"}
))

# Conectar servidor MCP via HTTP
orch.conectar_mcp("api_server", ConfiguracaoMCP(
    nome="api_server",
    url="http://localhost:8080/mcp",
    headers={"Authorization": "Bearer token"}
))

# As ferramentas do MCP são registradas automaticamente
ferramentas = orch.registro.listar()
```

## Estrutura do Projeto

```
DM-Orchestrator/
├── assets/
│   └── banner.svg                   # Banner exclusivo do projeto
├── dm_orchestrator/
│   ├── __init__.py                  # Módulo principal + banner ASCII
│   ├── __main__.py                  # CLI: dm-orchestrator api | executar
│   ├── config.py                    # pydantic-settings + .env support
│   ├── core/
│   │   └── types.py                 # Tipos, protocolos e exceções
│   ├── memory/
│   │   ├── gerenciador_memoria.py   # Memória 4 níveis
│   │   └── memoria_vetorial.py      # ChromaDB + embeddings OpenAI ⭐
│   ├── planning/
│   │   └── planejador.py            # Decompositor + Roteador (cycle-safe)
│   ├── tools/
│   │   └── registro_ferramentas.py  # Registry + Model Adapters (no injection)
│   ├── mcp/
│   │   └── cliente_mcp.py           # Cliente MCP (STDIO/HTTP)
│   ├── execution/
│   │   └── executor_dag.py          # DAG Executor + Orquestrador (real timeout)
│   ├── agents/                      # Agentes especializados ⭐
│   │   ├── base_agent.py            # AgenteBase ReAct + ciclo de vida
│   │   ├── obsidian_agent.py        # Obsidian REST API + graph memory
│   │   ├── pesquisa_agent.py        # Brave Search / SerpAPI / DuckDuckGo
│   │   ├── codigo_agent.py          # Sandbox Python + auto-debug
│   │   ├── documento_agent.py       # PDF, MD, TXT, CSV + RAG
│   │   └── sintese_agent.py         # Agrega resultados multi-agente
│   ├── api/
│   │   └── server.py                # FastAPI REST + WebSocket streaming ⭐
│   ├── models/
│   │   └── __init__.py              # Modelos Pydantic v2
│   ├── protocols/
│   │   └── __init__.py              # Protocolos e interfaces
│   └── utils/
│       ├── logging.py               # Logging estruturado ⭐
│       └── retry.py                 # Retry + exponential backoff ⭐
├── tests/
│   ├── test_planejador.py           # DAG, ciclos, roteamento
│   ├── test_memoria.py              # Todos os níveis de memória
│   ├── test_registro_ferramentas.py # Decorators, schemas, segurança
│   ├── test_executor_dag.py         # Timeout real, paralelismo
│   ├── test_agents.py               # Agentes (Base, Código, Síntese, Doc)
│   └── test_utils.py                # Logging, retry
├── examples/
│   └── exemplo_basico.py
├── .env.example                     # Template de variáveis de ambiente
├── .github/workflows/ci.yml         # CI/CD: lint + test + docker build
├── Dockerfile                       # Multi-stage, non-root
├── docker-compose.yml               # Orquestrador + ChromaDB
├── pyproject.toml                   # ruff + mypy + pytest config
├── setup.py                         # Extras: vector, api, agents, all
└── LICENSE
```

## Fundamentação Técnica

### Protocolo MCP (Model Context Protocol)
O MCP é um protocolo aberto que padroniza a comunicação entre aplicações de IA e fontes de dados/ferramentas externas. O DM-Orchestrator implementa o lado **cliente** do protocolo, permitindo conectar-se a qualquer servidor MCP compatível.

Referência: [modelcontextprotocol.io](https://modelcontextprotocol.io)

### Padrão ReAct (Reasoning + Acting)
O loop de execução segue o padrão ReAct:
1. **Raciocinar**: analisar a tarefa e decidir a próxima ação
2. **Agir**: executar uma ferramenta ou consultar um modelo
3. **Observar**: processar o resultado da ação
4. **Repetir**: até a tarefa estar completa

### Execução DAG
Tarefas são organizadas em um DAG onde:
- Nós = sub-tarefas
- Arestas = dependências
- Camadas = grupos de tarefas paralelizáveis

A ordenação topológica (algoritmo de Kahn) determina a ordem de execução, e tarefas na mesma camada são executadas em paralelo via ThreadPoolExecutor.

## Requisitos

- Python >= 3.9
- openai (para adaptador de modelos)
- requests (para transporte HTTP)

```bash
pip install openai requests
```

## Licença

Apache License 2.0

---

*Desenvolvido por Eduardo Muniz Alves — DM Technology*
*"O futuro da IA não é uma IA que faz tudo. É um sistema que coordena muitas IAs, cada uma fazendo o que faz de melhor."*
