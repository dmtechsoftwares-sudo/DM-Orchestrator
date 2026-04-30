#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Servidor FastAPI
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Expõe o orquestrador via HTTP REST + WebSocket (streaming de progresso).
#
# Endpoints:
#   POST /v1/executar          - Executa uma tarefa (sync)
#   POST /v1/executar/stream   - Executa com streaming de progresso (WebSocket)
#   GET  /v1/status            - Status do orquestrador
#   GET  /v1/ferramentas       - Lista ferramentas disponíveis
#   GET  /v1/memoria/estatisticas - Estatísticas da memória
#   POST /v1/memoria/buscar    - Busca semântica na memória vetorial
#   POST /v1/mcp/conectar      - Conecta a um servidor MCP
#   GET  /v1/agentes           - Lista agentes disponíveis
#   GET  /healthz              - Health check
#
# Autenticação: Bearer token via header Authorization
#   (configure DM_API_KEY no .env)
# =============================================================================

from __future__ import annotations

import json
import os
import time
import asyncio
from typing import Any, Dict, List, Optional
from contextlib import asynccontextmanager

try:
    from fastapi import FastAPI, HTTPException, Depends, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel, Field
    TEM_FASTAPI = True
except ImportError:
    TEM_FASTAPI = False
    # Stubs para evitar erros de importação
    class BaseModel:  # type: ignore
        pass
    Field = lambda *a, **kw: None

from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)


# =============================================================================
# Modelos Pydantic (request/response)
# =============================================================================

class ExecutarRequest(BaseModel):
    descricao: str = Field(..., description="Descrição da tarefa em linguagem natural", min_length=1)
    contexto: Dict[str, Any] = Field(default_factory=dict, description="Contexto adicional para a tarefa")
    modo: str = Field("auto", description="Modo de execução: auto | direto | planejado")
    modelo: Optional[str] = Field(None, description="Override do modelo (ex: gpt-4o)")
    timeout: Optional[float] = Field(None, description="Timeout em segundos")


class BuscarMemoriaRequest(BaseModel):
    query: str = Field(..., description="Query de busca semântica")
    colecao: str = Field("conhecimento", description="Coleção para buscar")
    top_k: int = Field(5, description="Número máximo de resultados", ge=1, le=50)


class ConectarMCPRequest(BaseModel):
    nome: str = Field(..., description="Nome identificador do servidor MCP")
    comando: Optional[str] = Field(None, description="Comando para servidor STDIO")
    args: List[str] = Field(default_factory=list)
    url: Optional[str] = Field(None, description="URL para servidor HTTP")
    headers: Dict[str, str] = Field(default_factory=dict)
    env: Dict[str, str] = Field(default_factory=dict)
    timeout: float = Field(30.0)


class ResultadoResponse(BaseModel):
    sucesso: bool
    dados: Optional[Any] = None
    erro: Optional[str] = None
    tempo_execucao: Optional[float] = None
    agente: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


# =============================================================================
# Segurança
# =============================================================================

_security = HTTPBearer(auto_error=False) if TEM_FASTAPI else None


def verificar_token(
    credentials: Optional[Any] = None,
) -> bool:
    """Verifica API key. Retorna True se autenticação está desabilitada."""
    api_key = os.environ.get("DM_API_KEY", "")
    if not api_key:
        return True  # Autenticação desabilitada
    if not credentials or credentials.credentials != api_key:
        raise HTTPException(status_code=401, detail="API key inválida")
    return True


# =============================================================================
# Factory da aplicação
# =============================================================================

def criar_app(
    orquestrador=None,
    titulo: str = "DM-Orchestrator API",
    versao: str = "2.0.0",
    cors_origins: List[str] = None,
) -> Any:
    """
    Cria e configura a aplicação FastAPI.

    Args:
        orquestrador: Instância do Orquestrador. Se None, cria uma nova.
        titulo: Título da API (para docs).
        versao: Versão da API.
        cors_origins: Lista de origens CORS permitidas.

    Returns:
        Aplicação FastAPI configurada.

    Exemplo:
        from dm_orchestrator.api import criar_app
        app = criar_app()
        # uvicorn dm_orchestrator.api.server:app --host 0.0.0.0 --port 8000
    """
    if not TEM_FASTAPI:
        raise RuntimeError(
            "FastAPI não instalado. Execute: pip install fastapi uvicorn"
        )

    # Instância do orquestrador (singleton compartilhado)
    _orch_ref: Dict[str, Any] = {"inst": orquestrador}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Gerencia o ciclo de vida da aplicação."""
        if _orch_ref["inst"] is None:
            from dm_orchestrator.execution.executor_dag import Orquestrador
            from dm_orchestrator.config import Configuracao
            cfg = Configuracao()
            _orch_ref["inst"] = Orquestrador(cfg.to_dict())
            log.info("Orquestrador criado pelo servidor FastAPI")
        log.info("DM-Orchestrator API iniciada")
        yield
        log.info("DM-Orchestrator API encerrando...")
        if _orch_ref["inst"]:
            _orch_ref["inst"].encerrar()

    app = FastAPI(
        title=titulo,
        version=versao,
        description=(
            "API REST para o DM-Orchestrator — sistema de orquestração de IA.\n\n"
            "Autenticação: `Authorization: Bearer <DM_API_KEY>`\n"
            "(Desabilitada se `DM_API_KEY` não estiver definida)"
        ),
        lifespan=lifespan,
    )

    # CORS
    origens = cors_origins or ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origens,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_orch():
        """Dependência FastAPI: retorna o orquestrador."""
        if _orch_ref["inst"] is None:
            raise HTTPException(status_code=503, detail="Orquestrador não inicializado")
        return _orch_ref["inst"]

    # -------------------------------------------------------------------------
    # Health Check
    # -------------------------------------------------------------------------

    @app.get("/healthz", tags=["Sistema"])
    async def health():
        """Verifica se o servidor está saudável."""
        return {"status": "ok", "timestamp": time.time(), "versao": versao}

    # -------------------------------------------------------------------------
    # Execução de Tarefas
    # -------------------------------------------------------------------------

    @app.post("/v1/executar", response_model=ResultadoResponse, tags=["Execução"])
    async def executar_tarefa(
        req: ExecutarRequest,
        orch=Depends(get_orch),
        _auth: bool = Depends(lambda c=Depends(_security): verificar_token(c)),
    ):
        """
        Executa uma tarefa em linguagem natural de forma síncrona.

        Retorna quando a tarefa for concluída (pode demorar para tarefas complexas).
        Para execução com streaming use `/v1/executar/stream`.
        """
        try:
            # Override de modelo se solicitado
            if req.modelo:
                orch.modelo.nome = req.modelo

            # Executar em thread separada para não bloquear o event loop
            loop = asyncio.get_event_loop()
            resultado = await loop.run_in_executor(
                None,
                lambda: orch.executar(req.descricao, req.contexto, req.modo)
            )

            return ResultadoResponse(
                sucesso=resultado.sucesso,
                dados=resultado.dados,
                erro=resultado.erro,
                tempo_execucao=resultado.tempo_execucao,
                agente=resultado.agente,
                metadata=resultado.metadata or {},
            )
        except Exception as e:
            log.error("Erro na API /v1/executar: %s", e, exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))

    @app.websocket("/v1/executar/stream")
    async def executar_stream(
        websocket: WebSocket,
        orch=Depends(get_orch),
    ):
        """
        Executa uma tarefa com streaming de progresso via WebSocket.

        Protocolo:
        - Cliente envia JSON: {"descricao": "...", "contexto": {}, "modo": "auto"}
        - Servidor envia eventos: {"tipo": "progresso"|"resultado"|"erro", "dados": ...}
        - Conexão encerrada após conclusão
        """
        await websocket.accept()
        try:
            raw = await websocket.receive_text()
            req_data = json.loads(raw)
            descricao = req_data.get("descricao", "")
            contexto = req_data.get("contexto", {})
            modo = req_data.get("modo", "auto")

            if not descricao:
                await websocket.send_json({"tipo": "erro", "dados": "descricao é obrigatória"})
                return

            await websocket.send_json({
                "tipo": "inicio",
                "dados": {"descricao": descricao, "modo": modo}
            })

            # Callback de progresso assíncrono
            async def enviar_progresso(tarefa_id: str, progresso: float):
                try:
                    await websocket.send_json({
                        "tipo": "progresso",
                        "dados": {"tarefa_id": tarefa_id, "progresso": progresso}
                    })
                except Exception:
                    pass

            loop = asyncio.get_event_loop()
            resultado = await loop.run_in_executor(
                None,
                lambda: orch.executar(descricao, contexto, modo)
            )

            await websocket.send_json({
                "tipo": "resultado",
                "dados": {
                    "sucesso": resultado.sucesso,
                    "dados": resultado.dados,
                    "erro": resultado.erro,
                    "tempo": resultado.tempo_execucao,
                }
            })

        except WebSocketDisconnect:
            log.debug("WebSocket desconectado pelo cliente")
        except json.JSONDecodeError:
            await websocket.send_json({"tipo": "erro", "dados": "JSON inválido"})
        except Exception as e:
            log.error("Erro no WebSocket stream: %s", e)
            try:
                await websocket.send_json({"tipo": "erro", "dados": str(e)})
            except Exception:
                pass
        finally:
            try:
                await websocket.close()
            except Exception:
                pass

    # -------------------------------------------------------------------------
    # Status e Ferramentas
    # -------------------------------------------------------------------------

    @app.get("/v1/status", tags=["Sistema"])
    async def status(
        orch=Depends(get_orch),
        _auth: bool = Depends(lambda c=Depends(_security): verificar_token(c)),
    ):
        """Retorna status completo do orquestrador."""
        return orch.status()

    @app.get("/v1/ferramentas", tags=["Ferramentas"])
    async def listar_ferramentas(
        orch=Depends(get_orch),
        _auth: bool = Depends(lambda c=Depends(_security): verificar_token(c)),
    ):
        """Lista todas as ferramentas disponíveis com seus schemas."""
        ferramentas = orch.registro.listar()
        return {
            "total": len(ferramentas),
            "ferramentas": [
                {
                    "nome": f.nome,
                    "descricao": f.descricao,
                    "tipo": f.tipo.value,
                    "parametros": f.parametros,
                }
                for f in ferramentas
            ]
        }

    @app.get("/v1/agentes", tags=["Agentes"])
    async def listar_agentes(
        orch=Depends(get_orch),
        _auth: bool = Depends(lambda c=Depends(_security): verificar_token(c)),
    ):
        """Lista agentes registrados e seus status."""
        return {
            "agentes": orch.roteador.status_agentes(),
        }

    # -------------------------------------------------------------------------
    # Memória
    # -------------------------------------------------------------------------

    @app.get("/v1/memoria/estatisticas", tags=["Memória"])
    async def memoria_stats(
        orch=Depends(get_orch),
        _auth: bool = Depends(lambda c=Depends(_security): verificar_token(c)),
    ):
        """Retorna estatísticas detalhadas da memória."""
        return orch.memoria.estatisticas()

    @app.post("/v1/memoria/buscar", tags=["Memória"])
    async def buscar_memoria(
        req: BuscarMemoriaRequest,
        orch=Depends(get_orch),
        _auth: bool = Depends(lambda c=Depends(_security): verificar_token(c)),
    ):
        """
        Busca semântica na memória vetorial.

        Requer ChromaDB instalado e memória vetorial ativa.
        """
        if not orch.memoria.vetorial:
            raise HTTPException(
                status_code=503,
                detail="Memória vetorial não disponível. Instale chromadb."
            )
        resultados = orch.memoria.vetorial.buscar(
            req.query, colecao=req.colecao, top_k=req.top_k
        )
        return {"query": req.query, "colecao": req.colecao, "resultados": resultados}

    # -------------------------------------------------------------------------
    # MCP
    # -------------------------------------------------------------------------

    @app.post("/v1/mcp/conectar", tags=["MCP"])
    async def conectar_mcp(
        req: ConectarMCPRequest,
        orch=Depends(get_orch),
        _auth: bool = Depends(lambda c=Depends(_security): verificar_token(c)),
    ):
        """Conecta a um servidor MCP e registra suas ferramentas."""
        from dm_orchestrator.core.types import ConfiguracaoMCP
        config = ConfiguracaoMCP(
            nome=req.nome,
            comando=req.comando,
            args=req.args,
            url=req.url,
            headers=req.headers,
            env=req.env,
            timeout=req.timeout,
        )
        sucesso = orch.conectar_mcp(req.nome, config)
        if not sucesso:
            raise HTTPException(status_code=502, detail=f"Não foi possível conectar ao MCP '{req.nome}'")
        return {"mensagem": f"Servidor MCP '{req.nome}' conectado com sucesso"}

    log.info("FastAPI app criada: %s v%s", titulo, versao)
    return app


# ---------------------------------------------------------------------------
# Entrypoint para uvicorn
# ---------------------------------------------------------------------------

# Criado na importação do módulo para uso com:
#   uvicorn dm_orchestrator.api.server:app --reload
try:
    app = criar_app()
except Exception:
    # FastAPI não instalado — app será None
    app = None
