#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Registro de Ferramentas e Adaptadores de Modelos
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# "Ferramentas: as mãos do orquestrador. Sem elas, ele só pensa.
#  Com elas, ele faz."
# =============================================================================

import os
import json
import time
import subprocess
from typing import Any, Dict, List, Optional, Callable, Union
from dataclasses import dataclass, field

import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent.parent.parent))

from dm_orchestrator.core.types import (
    DefinicaoFerramenta, TipoFerramenta, ResultadoExecucao
)


class RegistroFerramentas:
    """
    Registro central de todas as ferramentas disponíveis no sistema.
    
    Gerencia ferramentas locais (funções Python), ferramentas MCP
    (de servidores externos), APIs REST e comandos de shell.
    
    "O registro é o catálogo. Tudo que o sistema sabe fazer
     está listado aqui. Se não está no registro, não existe."
    """
    
    def __init__(self):
        self._ferramentas: Dict[str, DefinicaoFerramenta] = {}
        self._handlers: Dict[str, Callable] = {}
        self._estatisticas: Dict[str, Dict] = {}
    
    def registrar(self, nome: str, descricao: str,
                  handler: Callable = None,
                  tipo: TipoFerramenta = TipoFerramenta.FUNCAO,
                  parametros: Dict[str, Any] = None,
                  requer_confirmacao: bool = False,
                  metadata: Dict[str, Any] = None) -> None:
        """
        Registra uma ferramenta no sistema.
        
        "Registrar ferramenta: dizer pro sistema 'eu sei fazer isso'.
         Com contrato formal — nome, descrição, parâmetros, tudo certinho."
        """
        ferramenta = DefinicaoFerramenta(
            nome=nome,
            descricao=descricao,
            tipo=tipo,
            parametros=parametros or {},
            handler=handler,
            requer_confirmacao=requer_confirmacao,
            metadata=metadata or {}
        )
        
        self._ferramentas[nome] = ferramenta
        if handler:
            self._handlers[nome] = handler
        
        self._estatisticas[nome] = {
            "chamadas": 0,
            "sucessos": 0,
            "falhas": 0,
            "tempo_total": 0.0
        }
    
    def registrar_funcao(self, func: Callable,
                         nome: str = None,
                         descricao: str = None) -> Callable:
        """
        Decorador para registrar uma função Python como ferramenta.
        
        Uso:
            @registro.registrar_funcao
            def minha_ferramenta(texto: str) -> str:
                '''Descrição da ferramenta.'''
                return texto.upper()
        """
        nome_real = nome or func.__name__
        desc_real = descricao or func.__doc__ or f"Ferramenta: {nome_real}"
        
        # Extrair parâmetros da assinatura
        import inspect
        sig = inspect.signature(func)
        params = {}
        for param_nome, param in sig.parameters.items():
            tipo_python = param.annotation
            tipo_json = "string"
            if tipo_python == int:
                tipo_json = "integer"
            elif tipo_python == float:
                tipo_json = "number"
            elif tipo_python == bool:
                tipo_json = "boolean"
            elif tipo_python == list:
                tipo_json = "array"
            elif tipo_python == dict:
                tipo_json = "object"
            
            params[param_nome] = {
                "type": tipo_json,
                "description": f"Parâmetro {param_nome}"
            }
        
        self.registrar(
            nome=nome_real,
            descricao=desc_real,
            handler=func,
            tipo=TipoFerramenta.FUNCAO,
            parametros=params
        )
        
        return func
    
    def executar(self, nome: str, argumentos: Dict[str, Any] = None
                 ) -> ResultadoExecucao:
        """
        Executa uma ferramenta pelo nome.
        
        "Executar: chamar a ferramenta e esperar o resultado.
         Se der erro, registrar e seguir em frente."
        """
        if nome not in self._ferramentas:
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Ferramenta '{nome}' não encontrada no registro",
                ferramenta=nome
            )
        
        ferramenta = self._ferramentas[nome]
        argumentos = argumentos or {}
        inicio = time.time()
        
        try:
            if ferramenta.tipo == TipoFerramenta.FUNCAO:
                resultado = self._executar_funcao(nome, argumentos)
            elif ferramenta.tipo == TipoFerramenta.SHELL:
                resultado = self._executar_shell(argumentos)
            elif ferramenta.tipo == TipoFerramenta.API:
                resultado = self._executar_api(ferramenta, argumentos)
            else:
                resultado = ResultadoExecucao(
                    sucesso=False,
                    erro=f"Tipo de ferramenta não suportado: {ferramenta.tipo}",
                    ferramenta=nome
                )
            
            tempo = time.time() - inicio
            resultado.tempo_execucao = tempo
            resultado.ferramenta = nome
            
            # Atualizar estatísticas
            self._estatisticas[nome]["chamadas"] += 1
            self._estatisticas[nome]["tempo_total"] += tempo
            if resultado.sucesso:
                self._estatisticas[nome]["sucessos"] += 1
            else:
                self._estatisticas[nome]["falhas"] += 1
            
            return resultado
            
        except Exception as e:
            tempo = time.time() - inicio
            self._estatisticas[nome]["chamadas"] += 1
            self._estatisticas[nome]["falhas"] += 1
            self._estatisticas[nome]["tempo_total"] += tempo
            
            return ResultadoExecucao(
                sucesso=False,
                erro=str(e),
                tempo_execucao=tempo,
                ferramenta=nome
            )
    
    def _executar_funcao(self, nome: str,
                         argumentos: Dict) -> ResultadoExecucao:
        """Executa uma função Python registrada."""
        if nome not in self._handlers:
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Handler não encontrado para '{nome}'"
            )
        
        handler = self._handlers[nome]
        resultado = handler(**argumentos)
        
        return ResultadoExecucao(
            sucesso=True,
            dados=resultado
        )
    
    def _executar_shell(self, argumentos: Dict) -> ResultadoExecucao:
        """
        Executa um comando de shell.
        
        "Shell: o canivete suíço do programador.
         Se existe um comando pra isso, por que reinventar a roda?"
        """
        comando = argumentos.get("comando", "")
        timeout = argumentos.get("timeout", 30)
        
        if not comando:
            return ResultadoExecucao(
                sucesso=False,
                erro="Comando não especificado"
            )
        
        try:
            resultado = subprocess.run(
                comando, shell=True, capture_output=True,
                text=True, timeout=timeout
            )
            
            return ResultadoExecucao(
                sucesso=resultado.returncode == 0,
                dados={
                    "stdout": resultado.stdout,
                    "stderr": resultado.stderr,
                    "returncode": resultado.returncode
                },
                erro=resultado.stderr if resultado.returncode != 0 else None
            )
            
        except subprocess.TimeoutExpired:
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Comando excedeu timeout de {timeout}s"
            )
    
    def _executar_api(self, ferramenta: DefinicaoFerramenta,
                      argumentos: Dict) -> ResultadoExecucao:
        """Executa uma chamada de API REST."""
        try:
            import requests
        except ImportError:
            return ResultadoExecucao(
                sucesso=False,
                erro="Pacote 'requests' não instalado"
            )
        
        url = argumentos.get("url", ferramenta.metadata.get("url", ""))
        metodo = argumentos.get("metodo", "GET").upper()
        headers = argumentos.get("headers", {})
        body = argumentos.get("body", {})
        
        try:
            resp = requests.request(
                metodo, url, headers=headers,
                json=body if metodo in ("POST", "PUT", "PATCH") else None,
                params=body if metodo == "GET" else None,
                timeout=30
            )
            
            return ResultadoExecucao(
                sucesso=resp.status_code < 400,
                dados={
                    "status_code": resp.status_code,
                    "body": resp.text[:5000],
                    "headers": dict(resp.headers)
                },
                erro=resp.text if resp.status_code >= 400 else None
            )
            
        except requests.RequestException as e:
            return ResultadoExecucao(sucesso=False, erro=str(e))
    
    def listar(self, tipo: TipoFerramenta = None) -> List[DefinicaoFerramenta]:
        """Lista todas as ferramentas registradas."""
        if tipo:
            return [f for f in self._ferramentas.values() if f.tipo == tipo]
        return list(self._ferramentas.values())
    
    def buscar(self, query: str) -> List[DefinicaoFerramenta]:
        """Busca ferramentas por nome ou descrição."""
        query_lower = query.lower()
        return [f for f in self._ferramentas.values()
                if query_lower in f.nome.lower() or
                query_lower in f.descricao.lower()]
    
    def schema_para_llm(self) -> List[Dict[str, Any]]:
        """
        Retorna schemas de todas as ferramentas no formato
        compatível com function calling de LLMs.
        
        "Traduzir ferramentas pra linguagem de LLM:
         JSON Schema. A língua franca das IAs."
        """
        schemas = []
        for f in self._ferramentas.values():
            schemas.append({
                "type": "function",
                "function": {
                    "name": f.nome,
                    "description": f.descricao,
                    "parameters": {
                        "type": "object",
                        "properties": f.parametros,
                        "required": list(f.parametros.keys())
                    }
                }
            })
        return schemas
    
    def estatisticas(self) -> Dict[str, Dict]:
        """Retorna estatísticas de uso de todas as ferramentas."""
        return self._estatisticas.copy()


class AdaptadorModelo:
    """
    Adaptador para diferentes provedores de modelos de linguagem.
    
    Suporta OpenAI, compatíveis com OpenAI, e modelos locais.
    
    "Adaptador: a camada que esconde a complexidade.
     Pro orquestrador, todo modelo é igual. Por baixo, cada um é diferente."
    """
    
    def __init__(self, nome: str = "gpt-4.1-mini",
                 provedor: str = "openai",
                 api_key_env: str = "OPENAI_API_KEY",
                 base_url: str = None,
                 temperatura: float = 0.7,
                 max_tokens: int = 4096):
        self.nome = nome
        self.provedor = provedor
        self.temperatura = temperatura
        self.max_tokens = max_tokens
        self._api_key = os.environ.get(api_key_env, "")
        self._base_url = base_url
        self._cliente = None
    
    def _get_cliente(self):
        """Inicializa o cliente OpenAI (lazy loading)."""
        if self._cliente is None:
            try:
                from openai import OpenAI
                kwargs = {}
                if self._base_url:
                    kwargs["base_url"] = self._base_url
                self._cliente = OpenAI(**kwargs)
            except ImportError:
                raise RuntimeError(
                    "Pacote 'openai' não instalado. "
                    "Execute: pip install openai"
                )
        return self._cliente
    
    def completar(self, mensagens: List[Dict[str, str]],
                  ferramentas: List[Dict] = None,
                  temperatura: float = None,
                  max_tokens: int = None) -> Dict[str, Any]:
        """
        Envia mensagens para o modelo e retorna a resposta.
        
        "Completar: pedir pro modelo pensar.
         Mandar o contexto e esperar a sabedoria (ou a alucinação)."
        """
        cliente = self._get_cliente()
        
        kwargs = {
            "model": self.nome,
            "messages": mensagens,
            "temperature": temperatura or self.temperatura,
            "max_tokens": max_tokens or self.max_tokens
        }
        
        if ferramentas:
            kwargs["tools"] = ferramentas
            kwargs["tool_choice"] = "auto"
        
        try:
            resposta = cliente.chat.completions.create(**kwargs)
            
            escolha = resposta.choices[0]
            resultado = {
                "conteudo": escolha.message.content or "",
                "role": escolha.message.role,
                "finish_reason": escolha.finish_reason,
                "uso_tokens": {
                    "prompt": resposta.usage.prompt_tokens,
                    "completion": resposta.usage.completion_tokens,
                    "total": resposta.usage.total_tokens
                }
            }
            
            # Processar tool calls se houver
            if escolha.message.tool_calls:
                resultado["tool_calls"] = []
                for tc in escolha.message.tool_calls:
                    resultado["tool_calls"].append({
                        "id": tc.id,
                        "nome": tc.function.name,
                        "argumentos": json.loads(tc.function.arguments)
                    })
            
            return resultado
            
        except Exception as e:
            return {
                "conteudo": "",
                "erro": str(e),
                "finish_reason": "error"
            }
    
    def completar_simples(self, prompt: str,
                          sistema: str = None) -> str:
        """
        Versão simplificada: envia prompt e retorna texto.
        
        "Completar simples: pra quando você só quer uma resposta.
         Sem firula, sem tool calling, sem complicação."
        """
        mensagens = []
        if sistema:
            mensagens.append({"role": "system", "content": sistema})
        mensagens.append({"role": "user", "content": prompt})
        
        resultado = self.completar(mensagens)
        return resultado.get("conteudo", resultado.get("erro", ""))
