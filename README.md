# DM-Orchestrator

**Sistema de Orquestração Avançada de Modelos de IA**

> Uma IA que existe apenas para fazer outras IAs trabalharem juntas.
> O maestro da orquestra — ele não toca nenhum instrumento, mas sem ele, é só barulho.

**Autor:** Eduardo Muniz Alves | **DM Technology**

---

## O que é isso?

O DM-Orchestrator é um framework de orquestração multi-agente que coordena modelos de linguagem, ferramentas e servidores MCP (Model Context Protocol) para executar qualquer tipo de tarefa. Ele recebe uma descrição em linguagem natural, decompõe em sub-tarefas, roteia para os agentes mais adequados, executa em paralelo quando possível, e agrega os resultados.

Pense nele como um **sistema operacional para IAs** — gerencia recursos, agenda tarefas, coordena processos e mantém memória compartilhada.

## Arquitetura

```
┌──────────────────────────────────────────────────────────┐
│                    DM-Orchestrator                       │
│                                                          │
│  ┌──────────┐   ┌──────────┐   ┌───────────────────┐    │
│  │ Planejador│ → │ Roteador │ → │ Executor DAG      │    │
│  │          │   │          │   │ (paralelo/camadas) │    │
│  └──────────┘   └──────────┘   └───────────────────┘    │
│       ↕              ↕                ↕                  │
│  ┌──────────┐   ┌──────────┐   ┌───────────────────┐    │
│  │ Memória  │   │ Registro │   │ Adaptadores de    │    │
│  │ 3 níveis │   │ de Tools │   │ Modelos (LLMs)    │    │
│  └──────────┘   └──────────┘   └───────────────────┘    │
│                      ↕                                   │
│              ┌──────────────┐                            │
│              │ MCP Clients  │                            │
│              │ (STDIO/HTTP) │                            │
│              └──────────────┘                            │
└──────────────────────────────────────────────────────────┘
```

## Componentes Principais

### Planejador (DecompositorTarefas)
Decompõe tarefas complexas em sub-tarefas atômicas usando análise de padrões. Reconhece automaticamente tarefas de pesquisa, análise de dados, criação de conteúdo, programação e tarefas multi-etapa.

### Roteador
Seleciona o agente mais adequado para cada tarefa usando um score composto:
- **Compatibilidade de capacidades** (40%): match entre requisitos da tarefa e habilidades do agente
- **Performance histórica** (30%): taxa de sucesso nas últimas 20 execuções
- **Disponibilidade** (30%): inverso da carga atual do agente

### Executor DAG
Executa sub-tarefas respeitando dependências, organizadas em um DAG (Directed Acyclic Graph). Tarefas na mesma camada sem dependências mútuas são executadas em paralelo via ThreadPoolExecutor.

### Gerenciador de Memória
Três níveis de memória inspirados na neurociência:
- **Curto prazo**: buffer circular para contexto da sessão (tipo RAM)
- **Longo prazo**: key-value com TTL e LRU eviction (tipo HD)
- **Episódica**: histórico de execuções com busca por similaridade (tipo diário de bordo)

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
├── dm_orchestrator/
│   ├── __init__.py              # Módulo principal
│   ├── core/
│   │   └── types.py             # Tipos, protocolos e exceções
│   ├── memory/
│   │   └── gerenciador_memoria.py  # Memória 3 níveis
│   ├── planning/
│   │   └── planejador.py        # Decompositor + Roteador
│   ├── tools/
│   │   └── registro_ferramentas.py  # Registry + Model Adapters
│   ├── mcp/
│   │   └── cliente_mcp.py       # Cliente MCP (STDIO/HTTP)
│   └── execution/
│       └── executor_dag.py      # DAG Executor + Orquestrador
├── examples/
│   └── exemplo_basico.py
├── configs/
├── tests/
├── README.md
├── setup.py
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
