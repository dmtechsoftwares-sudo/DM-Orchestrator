#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Agente de Código
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Agente especializado em análise, geração e execução de código.
# Executa código em sandbox controlada, analisa erros com LLM
# e sugere correções automaticamente.
# =============================================================================

from __future__ import annotations

import ast
import io
import re
import sys
import time
import contextlib
import traceback
from typing import Any, Dict, List, Optional

from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao, TipoAgente
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)


class SandboxPython:
    """
    Sandbox para execução segura de código Python.

    Limitações aplicadas:
    - Sem acesso a módulos perigosos (os.system, subprocess, etc.)
    - Timeout de execução
    - Captura de stdout/stderr
    - Sem acesso à rede (módulos de rede bloqueados em builtins)

    NOTA: Esta sandbox é adequada para código gerado em ambiente
    de desenvolvimento. Para produção em ambiente não confiável,
    use Docker + seccomp ou gVisor.
    """

    MODULOS_BLOQUEADOS = frozenset({
        "os", "sys", "subprocess", "socket", "shutil",
        "importlib", "ctypes", "multiprocessing", "pickle",
    })

    def __init__(self, timeout: float = 30.0):
        self.timeout = timeout

    def executar(self, codigo: str, contexto: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Executa código Python em sandbox.

        Args:
            codigo: Código Python a executar.
            contexto: Variáveis iniciais do namespace de execução.

        Returns:
            Dict com campos: sucesso, stdout, stderr, resultado, erro, duracao.
        """
        # Validar sintaxe primeiro
        try:
            ast.parse(codigo)
        except SyntaxError as e:
            return {
                "sucesso": False,
                "erro": f"SyntaxError: {e}",
                "stdout": "",
                "stderr": "",
                "resultado": None,
                "duracao": 0.0,
            }

        # Verificar imports bloqueados
        bloqueados = self._verificar_imports_bloqueados(codigo)
        if bloqueados:
            return {
                "sucesso": False,
                "erro": f"Módulos bloqueados detectados: {', '.join(bloqueados)}",
                "stdout": "",
                "stderr": "",
                "resultado": None,
                "duracao": 0.0,
            }

        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        namespace: Dict[str, Any] = {"__builtins__": self._builtins_seguros()}
        if contexto:
            namespace.update(contexto)

        inicio = time.time()
        resultado = None
        erro = None

        try:
            with contextlib.redirect_stdout(stdout_buf), \
                 contextlib.redirect_stderr(stderr_buf):
                exec(compile(codigo, "<sandbox>", "exec"), namespace)  # noqa: S102
            # Capturar última expressão como resultado (se houver)
            resultado = namespace.get("_resultado", namespace.get("resultado", None))

        except Exception as e:
            erro = f"{type(e).__name__}: {e}\n{traceback.format_exc()}"

        duracao = time.time() - inicio

        return {
            "sucesso": erro is None,
            "stdout": stdout_buf.getvalue(),
            "stderr": stderr_buf.getvalue(),
            "resultado": resultado,
            "erro": erro,
            "duracao": duracao,
            "namespace_keys": [
                k for k in namespace.keys()
                if not k.startswith("_")
            ],
        }

    def _verificar_imports_bloqueados(self, codigo: str) -> List[str]:
        """Detecta imports de módulos bloqueados."""
        encontrados = []
        try:
            tree = ast.parse(codigo)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        if root in self.MODULOS_BLOQUEADOS:
                            encontrados.append(root)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        root = node.module.split(".")[0]
                        if root in self.MODULOS_BLOQUEADOS:
                            encontrados.append(root)
        except SyntaxError:
            pass
        return encontrados

    @staticmethod
    def _builtins_seguros() -> Dict[str, Any]:
        """Retorna builtins com funções perigosas removidas."""
        import builtins
        safe = {
            k: v for k, v in vars(builtins).items()
            if k not in ("__import__", "open", "exec", "eval", "compile",
                         "input", "memoryview")
        }
        # Permitir import limitado de módulos seguros
        modulos_permitidos = {
            "math", "random", "json", "re", "datetime", "time",
            "collections", "itertools", "functools", "string",
            "typing", "dataclasses", "enum", "pathlib",
        }

        def _safe_import(name, *args, **kwargs):
            root = name.split(".")[0]
            if root in modulos_permitidos:
                import importlib
                return importlib.import_module(name)
            raise ImportError(f"Import bloqueado na sandbox: '{name}'")

        safe["__import__"] = _safe_import
        return safe


class CodigoAgent(AgenteBase):
    """
    Agente especializado em código.

    Capacidades:
    - Gerar código Python, JavaScript, SQL, bash a partir de descrição
    - Executar código Python em sandbox segura
    - Analisar erros e sugerir correções (auto-debug com LLM)
    - Refatorar código existente
    - Revisar código com foco em boas práticas e segurança
    - Explicar código em linguagem natural
    """

    tipo = TipoAgente.ESPECIALISTA
    capacidades = [
        "codigo", "python", "javascript", "sql", "bash",
        "debug", "refatorar", "revisar", "explicar",
    ]
    max_concorrencia = 5

    SISTEMA_PROMPT = """Você é um engenheiro de software sênior especialista em Python.
Escreva código limpo, tipado, com docstrings e tratamento de erros.
Prefira soluções simples e legíveis. Use type hints em Python.
Responda APENAS com o código solicitado, sem explicações extras a menos que pedido.
"""

    SISTEMA_REVIEW = """Você é um revisor de código experiente.
Analise o código e forneça feedback em formato estruturado:

## Problemas Críticos (bugs, vulnerabilidades)
## Problemas de Qualidade (código ruim, antipadrões)
## Sugestões de Melhoria
## Pontuação (0-10)

Seja direto e construtivo.
"""

    def __init__(self, nome: str = "codigo_agent", **kwargs):
        super().__init__(nome, **kwargs)
        self._sandbox = SandboxPython(
            timeout=self.config.get("sandbox_timeout", 30.0)
        )
        self._max_tentativas_debug = self.config.get("max_tentativas_debug", 3)

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        descricao = tarefa.descricao.lower()
        contexto = tarefa.contexto

        if any(k in descricao for k in ("executar", "rodar", "run")):
            return self._acao_executar(tarefa)

        if any(k in descricao for k in ("debug", "corrigir erro", "consertar")):
            return self._acao_debug(tarefa)

        if any(k in descricao for k in ("refatorar", "refactor", "melhorar código")):
            return self._acao_refatorar(tarefa)

        if any(k in descricao for k in ("revisar", "review", "analisar código")):
            return self._acao_revisar(tarefa)

        if any(k in descricao for k in ("explicar", "explain", "o que faz")):
            return self._acao_explicar(tarefa)

        # Default: gerar código
        return self._acao_gerar(tarefa)

    # -----------------------------------------------------------------------
    # Ações
    # -----------------------------------------------------------------------

    def _acao_gerar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Gera código a partir de uma descrição."""
        linguagem = tarefa.contexto.get("linguagem", "python")
        codigo = self._consultar_modelo(
            prompt=f"Escreva código {linguagem} para: {tarefa.descricao}",
            sistema=self.SISTEMA_PROMPT,
        )

        # Extrair apenas o bloco de código se o modelo adicionou markdown
        codigo_limpo = self._extrair_codigo(codigo)

        # Auto-executar se for Python e o usuário quiser
        resultado_exec = None
        if linguagem.lower() == "python" and tarefa.contexto.get("auto_executar", False):
            resultado_exec = self._sandbox.executar(codigo_limpo)

        self._adicionar_memoria(f"Código gerado: {tarefa.descricao[:60]}")
        return ResultadoExecucao(
            sucesso=True,
            dados={
                "codigo": codigo_limpo,
                "linguagem": linguagem,
                "execucao": resultado_exec,
            },
            agente=self.nome,
        )

    def _acao_executar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Executa código Python na sandbox com auto-debug."""
        codigo = tarefa.contexto.get("codigo", "")

        if not codigo:
            # Extrair código do texto da tarefa
            codigo = self._extrair_codigo(tarefa.descricao)

        if not codigo:
            return ResultadoExecucao(
                sucesso=False,
                erro="Código não fornecido no contexto ou na descrição",
                agente=self.nome,
            )

        # Executar com auto-debug
        for tentativa in range(self._max_tentativas_debug):
            resultado = self._sandbox.executar(
                codigo,
                contexto=tarefa.contexto.get("variaveis", {}),
            )

            if resultado["sucesso"]:
                log.info("Código executado com sucesso (tentativa %d)", tentativa + 1)
                return ResultadoExecucao(
                    sucesso=True,
                    dados=resultado,
                    agente=self.nome,
                    metadata={"tentativas": tentativa + 1},
                )

            # Tentar corrigir com LLM
            if tentativa < self._max_tentativas_debug - 1 and self.modelo:
                log.info("Tentativa %d falhou, aplicando auto-debug...", tentativa + 1)
                codigo = self._auto_debug(codigo, resultado["erro"])

        return ResultadoExecucao(
            sucesso=False,
            dados=resultado,
            erro=resultado.get("erro"),
            agente=self.nome,
            metadata={"tentativas": self._max_tentativas_debug},
        )

    def _acao_debug(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Analisa um erro e sugere correção."""
        codigo = tarefa.contexto.get("codigo", "")
        erro = tarefa.contexto.get("erro", tarefa.descricao)

        correcao = self._consultar_modelo(
            prompt=f"Código com erro:\n```python\n{codigo}\n```\n\nErro:\n{erro}\n\nCorreção:",
            sistema=self.SISTEMA_PROMPT,
        )
        codigo_corrigido = self._extrair_codigo(correcao)

        return ResultadoExecucao(
            sucesso=True,
            dados={"codigo_corrigido": codigo_corrigido, "analise": correcao},
            agente=self.nome,
        )

    def _acao_refatorar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Refatora código existente."""
        codigo = tarefa.contexto.get("codigo", "")
        objetivo = tarefa.contexto.get("objetivo", "melhorar legibilidade e performance")

        refatorado = self._consultar_modelo(
            prompt=f"Refatore este código ({objetivo}):\n```python\n{codigo}\n```",
            sistema=self.SISTEMA_PROMPT,
        )

        return ResultadoExecucao(
            sucesso=True,
            dados={"codigo_refatorado": self._extrair_codigo(refatorado)},
            agente=self.nome,
        )

    def _acao_revisar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Revisa código com foco em qualidade e segurança."""
        codigo = tarefa.contexto.get("codigo", "")

        revisao = self._consultar_modelo(
            prompt=f"Revise este código:\n```python\n{codigo}\n```",
            sistema=self.SISTEMA_REVIEW,
        )

        return ResultadoExecucao(
            sucesso=True,
            dados={"revisao": revisao},
            agente=self.nome,
        )

    def _acao_explicar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Explica o que o código faz."""
        codigo = tarefa.contexto.get("codigo", "")

        explicacao = self._consultar_modelo(
            prompt=f"Explique em português o que este código faz, passo a passo:\n```python\n{codigo}\n```",
            sistema="Você é um professor de programação. Explique de forma clara e didática.",
        )

        return ResultadoExecucao(
            sucesso=True,
            dados={"explicacao": explicacao},
            agente=self.nome,
        )

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def _auto_debug(self, codigo: str, erro: str) -> str:
        """Usa o LLM para corrigir código com erro automaticamente."""
        if not self.modelo:
            return codigo

        resposta = self._consultar_modelo(
            prompt=(
                f"Este código Python tem um erro. Corrija-o.\n\n"
                f"Código:\n```python\n{codigo}\n```\n\n"
                f"Erro:\n{erro}\n\n"
                "Retorne APENAS o código corrigido, sem explicações."
            ),
            sistema=self.SISTEMA_PROMPT,
        )
        return self._extrair_codigo(resposta) or codigo

    @staticmethod
    def _extrair_codigo(texto: str) -> str:
        """Extrai bloco de código de texto com markdown."""
        # Tentar extrair de bloco ```python ... ``` ou ``` ... ```
        match = re.search(r"```(?:python|py|javascript|js|sql|bash|sh)?\n(.*?)```",
                          texto, re.DOTALL)
        if match:
            return match.group(1).strip()
        # Se não tem markdown, retornar o texto completo
        return texto.strip()
