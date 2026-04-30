#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Cliente MCP (Model Context Protocol)
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# "MCP: o protocolo que conecta IAs ao mundo real.
#  Sem ele, a IA é um cérebro sem mãos."
#
# Implementa um cliente MCP completo com suporte a:
# - Transporte STDIO (processos locais)
# - Transporte HTTP/SSE (servidores remotos)
# - Descoberta de ferramentas (tools)
# - Leitura de recursos (resources)
# - Execução de prompts (prompts)
# - Lifecycle management (init, capabilities, shutdown)
# =============================================================================

import json
import subprocess
import threading
import time
import uuid
import os
from typing import Any, Dict, List, Optional, Callable
from dataclasses import dataclass, field
from pathlib import Path

try:
    import requests
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False


@dataclass
class FerramentaMCP:
    """Representação de uma ferramenta exposta por um servidor MCP."""
    nome: str
    descricao: str
    schema_entrada: Dict[str, Any] = field(default_factory=dict)
    servidor: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.nome,
            "description": self.descricao,
            "inputSchema": self.schema_entrada,
            "server": self.servidor
        }


@dataclass
class RecursoMCP:
    """Representação de um recurso exposto por um servidor MCP."""
    uri: str
    nome: str
    descricao: str = ""
    tipo_mime: str = "text/plain"
    servidor: str = ""


class TransporteSTDIO:
    """
    Transporte STDIO para comunicação com servidores MCP locais.
    
    Lança o servidor como processo filho e se comunica via stdin/stdout
    usando JSON-RPC 2.0.
    
    "STDIO: a forma mais simples de IPC. Stdin pra mandar, stdout pra receber.
     Unix philosophy no seu melhor."
    """
    
    def __init__(self, comando: str, args: List[str] = None,
                 env: Dict[str, str] = None, timeout: float = 30.0):
        self.comando = comando
        self.args = args or []
        self.env = env or {}
        self.timeout = timeout
        self._processo: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._respostas: Dict[str, Any] = {}
        self._thread_leitura: Optional[threading.Thread] = None
        self._rodando = False
    
    def conectar(self) -> bool:
        """
        Inicia o processo do servidor MCP.
        
        "Conectar via STDIO: lançar o processo e abrir o canal.
         Se o processo morrer, a conexão morre junto."
        """
        try:
            env_completo = os.environ.copy()
            env_completo.update(self.env)
            
            cmd = [self.comando] + self.args
            self._processo = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env_completo,
                text=True,
                bufsize=1
            )
            
            self._rodando = True
            
            # Thread para ler respostas
            self._thread_leitura = threading.Thread(
                target=self._loop_leitura, daemon=True
            )
            self._thread_leitura.start()
            
            return True
            
        except (FileNotFoundError, PermissionError) as e:
            return False
    
    def enviar(self, metodo: str, params: Dict = None,
               id_req: str = None) -> Optional[Dict]:
        """
        Envia uma requisição JSON-RPC 2.0 e aguarda resposta.
        
        "JSON-RPC: request-response sobre texto. Simples, previsível,
         e funciona em qualquer lugar que tenha stdin/stdout."
        """
        if not self._processo or self._processo.poll() is not None:
            return None
        
        id_req = id_req or str(uuid.uuid4())[:8]
        
        mensagem = {
            "jsonrpc": "2.0",
            "method": metodo,
            "id": id_req
        }
        if params:
            mensagem["params"] = params
        
        linha = json.dumps(mensagem) + "\n"
        
        with self._lock:
            try:
                self._processo.stdin.write(linha)
                self._processo.stdin.flush()
            except (BrokenPipeError, OSError):
                return None
        
        # Aguardar resposta
        inicio = time.time()
        while time.time() - inicio < self.timeout:
            if id_req in self._respostas:
                return self._respostas.pop(id_req)
            time.sleep(0.05)
        
        return None  # Timeout
    
    def notificar(self, metodo: str, params: Dict = None) -> None:
        """Envia notificação (sem esperar resposta)."""
        if not self._processo or self._processo.poll() is not None:
            return
        
        mensagem = {
            "jsonrpc": "2.0",
            "method": metodo
        }
        if params:
            mensagem["params"] = params
        
        linha = json.dumps(mensagem) + "\n"
        
        with self._lock:
            try:
                self._processo.stdin.write(linha)
                self._processo.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
    
    def _loop_leitura(self) -> None:
        """Loop de leitura de respostas do stdout."""
        while self._rodando and self._processo:
            try:
                linha = self._processo.stdout.readline()
                if not linha:
                    break
                
                linha = linha.strip()
                if not linha:
                    continue
                
                try:
                    dados = json.loads(linha)
                    req_id = dados.get("id")
                    if req_id:
                        self._respostas[req_id] = dados
                except json.JSONDecodeError:
                    continue
                    
            except (OSError, ValueError):
                break
    
    def desconectar(self) -> None:
        """Encerra o processo do servidor."""
        self._rodando = False
        if self._processo:
            try:
                self._processo.terminate()
                self._processo.wait(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                self._processo.kill()
            self._processo = None
    
    @property
    def conectado(self) -> bool:
        return (self._processo is not None and
                self._processo.poll() is None)


class TransporteHTTP:
    """
    Transporte HTTP/SSE para comunicação com servidores MCP remotos.

    Usa HTTP POST para enviar requisições e opcionalmente
    Server-Sent Events para streaming.
    """

    def __init__(self, url: str, headers: Dict[str, str] = None,
                 timeout: float = 30.0):
        self.url = url.rstrip('/')
        self.headers = headers or {}
        self.timeout = timeout
        self._session_id: Optional[str] = None
        self._conectado: bool = False   # ← flag de estado, sem chamada HTTP
    
    def conectar(self) -> bool:
        """Verifica conectividade com o servidor e define o flag de estado."""
        if not TEM_REQUESTS:
            return False
        try:
            resp = requests.get(
                f"{self.url}/health",
                headers=self.headers,
                timeout=5
            )
            self._conectado = resp.status_code in (200, 404)
            return self._conectado
        except requests.ConnectionError:
            self._conectado = False
            return False
    
    def enviar(self, metodo: str, params: Dict = None,
               id_req: str = None) -> Optional[Dict]:
        """Envia requisição JSON-RPC via HTTP POST."""
        if not TEM_REQUESTS:
            return None
        
        id_req = id_req or str(uuid.uuid4())[:8]
        
        payload = {
            "jsonrpc": "2.0",
            "method": metodo,
            "id": id_req
        }
        if params:
            payload["params"] = params
        
        headers = {
            "Content-Type": "application/json",
            **self.headers
        }
        
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        
        try:
            resp = requests.post(
                self.url,
                json=payload,
                headers=headers,
                timeout=self.timeout
            )
            
            # Capturar session ID se retornado
            if "Mcp-Session-Id" in resp.headers:
                self._session_id = resp.headers["Mcp-Session-Id"]
            
            if resp.status_code == 200:
                self._conectado = True
                return resp.json()
            return None
            
        except (requests.ConnectionError, requests.Timeout,
                json.JSONDecodeError):
            return None
    
    def notificar(self, metodo: str, params: Dict = None) -> None:
        """Envia notificação via HTTP POST."""
        if not TEM_REQUESTS:
            return
        
        payload = {
            "jsonrpc": "2.0",
            "method": metodo
        }
        if params:
            payload["params"] = params
        
        try:
            requests.post(
                self.url,
                json=payload,
                headers={"Content-Type": "application/json", **self.headers},
                timeout=5
            )
        except (requests.ConnectionError, requests.Timeout):
            pass
    
    def desconectar(self) -> None:
        """Encerra a sessão."""
        self._session_id = None
        self._conectado = False

    @property
    def conectado(self) -> bool:
        """Retorna o estado de conexão sem fazer requisição HTTP."""
        return self._conectado


class ClienteMCP:
    """
    Cliente MCP completo para conexão com servidores MCP.
    
    Implementa o lifecycle completo:
    1. Initialize (handshake + capability negotiation)
    2. Operation (tools/list, tools/call, resources/read, etc.)
    3. Shutdown (notifications/cancelled, close)
    
    "O cliente MCP é a mão do orquestrador.
     Através dele, o sistema alcança o mundo externo."
    """
    
    def __init__(self, nome: str, transporte=None):
        """
        Parâmetros
        ----------
        nome : str
            Nome identificador deste cliente
        transporte : TransporteSTDIO | TransporteHTTP
            Camada de transporte para comunicação
        """
        self.nome = nome
        self.transporte = transporte
        self._inicializado = False
        self._capacidades_servidor: Dict[str, Any] = {}
        self._ferramentas_cache: List[FerramentaMCP] = []
        self._recursos_cache: List[RecursoMCP] = []
    
    def inicializar(self) -> bool:
        """
        Executa o handshake de inicialização MCP.
        
        Envia 'initialize' com as capacidades do cliente
        e recebe as capacidades do servidor.
        
        "Handshake: o aperto de mão digital.
         'Eu sei fazer X, você sabe fazer Y. Vamos trabalhar juntos.'"
        """
        if not self.transporte:
            return False
        
        if not self.transporte.conectar():
            return False
        
        # Enviar initialize
        resposta = self.transporte.enviar("initialize", {
            "protocolVersion": "2025-11-25",
            "capabilities": {
                "tools": {"listChanged": True},
                "resources": {"subscribe": True, "listChanged": True}
            },
            "clientInfo": {
                "name": "DM-Orchestrator",
                "version": "1.0.0"
            }
        })
        
        if resposta and "result" in resposta:
            self._capacidades_servidor = resposta["result"].get(
                "capabilities", {}
            )
            self._inicializado = True
            
            # Enviar notificação de initialized
            self.transporte.notificar("notifications/initialized")
            
            return True
        
        return False
    
    def listar_ferramentas(self, forcar_refresh: bool = False
                           ) -> List[FerramentaMCP]:
        """
        Lista todas as ferramentas disponíveis no servidor MCP.
        
        "Descoberta de ferramentas: perguntar pro servidor
         'o que você sabe fazer?' e catalogar as respostas."
        """
        if self._ferramentas_cache and not forcar_refresh:
            return self._ferramentas_cache
        
        resposta = self.transporte.enviar("tools/list", {})
        
        if resposta and "result" in resposta:
            ferramentas = []
            for tool in resposta["result"].get("tools", []):
                f = FerramentaMCP(
                    nome=tool["name"],
                    descricao=tool.get("description", ""),
                    schema_entrada=tool.get("inputSchema", {}),
                    servidor=self.nome
                )
                ferramentas.append(f)
            
            self._ferramentas_cache = ferramentas
            return ferramentas
        
        return []
    
    def chamar_ferramenta(self, nome_ferramenta: str,
                          argumentos: Dict[str, Any]) -> Optional[Any]:
        """
        Chama uma ferramenta no servidor MCP.
        
        "Chamar ferramenta: pedir pro servidor fazer algo.
         Tipo pedir um favor, mas com contrato formal (JSON Schema)."
        """
        resposta = self.transporte.enviar("tools/call", {
            "name": nome_ferramenta,
            "arguments": argumentos
        })
        
        if resposta and "result" in resposta:
            conteudo = resposta["result"].get("content", [])
            # Extrair texto do conteúdo
            textos = []
            for item in conteudo:
                if item.get("type") == "text":
                    textos.append(item.get("text", ""))
                elif item.get("type") == "image":
                    textos.append(f"[imagem: {item.get('mimeType', '')}]")
            
            return "\n".join(textos) if textos else resposta["result"]
        
        if resposta and "error" in resposta:
            erro = resposta["error"]
            raise RuntimeError(
                f"Erro MCP: {erro.get('code', '?')} - {erro.get('message', '?')}"
            )
        
        return None
    
    def listar_recursos(self) -> List[RecursoMCP]:
        """Lista recursos disponíveis no servidor."""
        resposta = self.transporte.enviar("resources/list", {})
        
        if resposta and "result" in resposta:
            recursos = []
            for res in resposta["result"].get("resources", []):
                r = RecursoMCP(
                    uri=res["uri"],
                    nome=res.get("name", ""),
                    descricao=res.get("description", ""),
                    tipo_mime=res.get("mimeType", "text/plain"),
                    servidor=self.nome
                )
                recursos.append(r)
            
            self._recursos_cache = recursos
            return recursos
        
        return []
    
    def ler_recurso(self, uri: str) -> Optional[str]:
        """Lê o conteúdo de um recurso pelo URI."""
        resposta = self.transporte.enviar("resources/read", {"uri": uri})
        
        if resposta and "result" in resposta:
            conteudos = resposta["result"].get("contents", [])
            textos = [c.get("text", "") for c in conteudos
                      if c.get("type", "text") == "text" or "text" in c]
            return "\n".join(textos)
        
        return None
    
    def encerrar(self) -> None:
        """Encerra a conexão com o servidor MCP."""
        if self.transporte:
            self.transporte.desconectar()
        self._inicializado = False
        self._ferramentas_cache = []
        self._recursos_cache = []
    
    @property
    def esta_conectado(self) -> bool:
        return self._inicializado and self.transporte and self.transporte.conectado
    
    def info(self) -> Dict[str, Any]:
        return {
            "nome": self.nome,
            "conectado": self.esta_conectado,
            "capacidades": self._capacidades_servidor,
            "ferramentas": len(self._ferramentas_cache),
            "recursos": len(self._recursos_cache)
        }
