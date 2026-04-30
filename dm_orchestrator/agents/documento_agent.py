#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Agente de Documentos
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Agente especializado em leitura, extração e indexação de documentos.
# Suporta Markdown, texto plano, e PDFs (com dependência opcional).
# =============================================================================

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from dm_orchestrator.agents.base_agent import AgenteBase
from dm_orchestrator.core.types import Tarefa, ResultadoExecucao, TipoAgente
from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

try:
    import pypdf
    TEM_PYPDF = True
except ImportError:
    TEM_PYPDF = False

try:
    import requests as _requests
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False


class DocumentoAgent(AgenteBase):
    """
    Agente de processamento de documentos.

    Capacidades:
    - Ler arquivos Markdown, TXT, JSON, CSV
    - Extrair texto de PDFs (requer pypdf: pip install pypdf)
    - Indexar documentos na memória vetorial
    - Responder perguntas sobre o conteúdo
    - Gerar sumários automáticos
    - Extrair entidades e estruturas (tabelas, listas, código)
    - Busca semântica em documentos indexados
    """

    tipo = TipoAgente.ESPECIALISTA
    capacidades = [
        "documentos", "pdf", "markdown", "txt", "csv",
        "leitura", "indexacao", "sumario", "extracao",
    ]

    SISTEMA_SUMARIO = """Você é um especialista em análise de documentos.
Produza um sumário executivo estruturado com:

## Resumo (3-5 frases)
## Tópicos Principais
## Informações-Chave (fatos, números, datas importantes)
## Conclusão ou Próximos Passos (se aplicável)
"""

    def _executar_interno(self, tarefa: Tarefa) -> ResultadoExecucao:
        descricao = tarefa.descricao.lower()
        contexto = tarefa.contexto

        if any(k in descricao for k in ("indexar", "ingerir", "indexação")):
            return self._acao_indexar(tarefa)

        if any(k in descricao for k in ("resumir", "sumário", "sumarizar")):
            return self._acao_sumarizar(tarefa)

        if any(k in descricao for k in ("perguntar", "responder", "o que diz", "qual")):
            return self._acao_perguntar(tarefa)

        if any(k in descricao for k in ("extrair", "tabela", "lista", "entidade")):
            return self._acao_extrair(tarefa)

        # Default: ler e retornar conteúdo
        return self._acao_ler(tarefa)

    # -----------------------------------------------------------------------
    # Ações
    # -----------------------------------------------------------------------

    def _acao_ler(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Lê um documento e retorna seu conteúdo."""
        caminho = tarefa.contexto.get("caminho", "")
        url = tarefa.contexto.get("url", "")

        if caminho:
            conteudo, tipo = self._ler_arquivo(caminho)
        elif url:
            conteudo, tipo = self._ler_url(url)
        else:
            return ResultadoExecucao(
                sucesso=False,
                erro="'caminho' ou 'url' deve ser fornecido no contexto",
                agente=self.nome,
            )

        if conteudo is None:
            return ResultadoExecucao(
                sucesso=False,
                erro=f"Não foi possível ler o documento",
                agente=self.nome,
            )

        return ResultadoExecucao(
            sucesso=True,
            dados={
                "fonte": caminho or url,
                "tipo": tipo,
                "tamanho_chars": len(conteudo),
                "conteudo": conteudo[:10000],  # Limitar resposta
            },
            agente=self.nome,
        )

    def _acao_indexar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Indexa um documento ou pasta de documentos na memória vetorial."""
        caminho = tarefa.contexto.get("caminho", "")
        colecao = tarefa.contexto.get("colecao", "conhecimento")
        recursivo = tarefa.contexto.get("recursivo", False)

        if not caminho:
            return ResultadoExecucao(
                sucesso=False,
                erro="'caminho' é obrigatório",
                agente=self.nome,
            )

        path = Path(caminho)
        indexados = 0
        erros = []

        if path.is_file():
            ok, err = self._indexar_arquivo(path, colecao)
            if ok:
                indexados += 1
            elif err:
                erros.append(err)

        elif path.is_dir():
            padroes = ["*.md", "*.txt", "*.pdf", "*.json"]
            arquivos = []
            for padrao in padroes:
                if recursivo:
                    arquivos.extend(path.rglob(padrao))
                else:
                    arquivos.extend(path.glob(padrao))

            for arq in arquivos:
                ok, err = self._indexar_arquivo(arq, colecao)
                if ok:
                    indexados += 1
                elif err:
                    erros.append(str(err)[:100])

        return ResultadoExecucao(
            sucesso=indexados > 0,
            dados={
                "caminho": caminho,
                "indexados": indexados,
                "erros": erros[:10],
                "colecao": colecao,
            },
            agente=self.nome,
        )

    def _acao_sumarizar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Gera um sumário do documento."""
        conteudo = self._obter_conteudo(tarefa)
        if not conteudo:
            return ResultadoExecucao(
                sucesso=False,
                erro="Não foi possível obter conteúdo do documento",
                agente=self.nome,
            )

        # Para documentos grandes, sumarizar em chunks
        if len(conteudo) > 12000:
            sumario = self._sumarizar_chunks(conteudo)
        else:
            sumario = self._consultar_modelo(
                prompt=conteudo[:10000],
                sistema=self.SISTEMA_SUMARIO,
            )

        return ResultadoExecucao(
            sucesso=True,
            dados={"sumario": sumario},
            agente=self.nome,
        )

    def _acao_perguntar(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Responde uma pergunta sobre o documento (RAG simples)."""
        pergunta = tarefa.contexto.get("pergunta", tarefa.descricao)
        colecao = tarefa.contexto.get("colecao", "conhecimento")

        # Buscar trechos relevantes na memória vetorial
        contexto_docs = ""
        if self.memoria and self.memoria.vetorial:
            resultados = self.memoria.vetorial.buscar(
                pergunta, colecao=colecao, top_k=5
            )
            contexto_docs = "\n\n".join(
                f"[Fonte: {r.get('metadata', {}).get('fonte', '?')}]\n{r['texto'][:500]}"
                for r in resultados
            )

        if not contexto_docs:
            # Fallback: usar conteúdo direto do contexto
            contexto_docs = self._obter_conteudo(tarefa)[:8000]

        if not contexto_docs:
            return ResultadoExecucao(
                sucesso=False,
                erro="Nenhum conteúdo disponível para responder a pergunta",
                agente=self.nome,
            )

        resposta = self._consultar_modelo(
            prompt=f"Baseado nos documentos abaixo, responda: {pergunta}\n\n{contexto_docs}",
            sistema="Você é um assistente preciso. Responda apenas com base no conteúdo fornecido. "
                    "Se não souber, diga que a informação não está disponível.",
        )

        return ResultadoExecucao(
            sucesso=True,
            dados={"pergunta": pergunta, "resposta": resposta},
            agente=self.nome,
        )

    def _acao_extrair(self, tarefa: Tarefa) -> ResultadoExecucao:
        """Extrai estruturas específicas do documento."""
        conteudo = self._obter_conteudo(tarefa)
        tipo_extracao = tarefa.contexto.get("tipo", "estruturas")

        if not conteudo:
            return ResultadoExecucao(
                sucesso=False,
                erro="Não foi possível obter conteúdo",
                agente=self.nome,
            )

        prompt = (
            f"Extraia do documento: {tipo_extracao}\n\n"
            f"Formato JSON quando possível.\n\n"
            f"Documento:\n{conteudo[:8000]}"
        )
        extraido = self._consultar_modelo(
            prompt=prompt,
            sistema="Você é especialista em extração de informação estruturada. "
                    "Retorne JSON válido quando solicitado.",
        )

        return ResultadoExecucao(
            sucesso=True,
            dados={"tipo": tipo_extracao, "resultado": extraido},
            agente=self.nome,
        )

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def _obter_conteudo(self, tarefa: Tarefa) -> str:
        """Obtém conteúdo do documento a partir do contexto da tarefa."""
        if "conteudo" in tarefa.contexto:
            return tarefa.contexto["conteudo"]

        caminho = tarefa.contexto.get("caminho", "")
        url = tarefa.contexto.get("url", "")

        if caminho:
            conteudo, _ = self._ler_arquivo(caminho)
            return conteudo or ""
        if url:
            conteudo, _ = self._ler_url(url)
            return conteudo or ""
        return ""

    def _ler_arquivo(self, caminho: str) -> tuple:
        """Lê um arquivo e retorna (conteudo, tipo)."""
        path = Path(caminho)
        if not path.exists():
            log.warning("Arquivo não encontrado: %s", caminho)
            return None, "desconhecido"

        sufixo = path.suffix.lower()

        if sufixo in (".md", ".txt", ".py", ".js", ".ts", ".html", ".css", ".yaml", ".yml"):
            try:
                return path.read_text(encoding="utf-8"), sufixo.lstrip(".")
            except Exception as e:
                return None, "erro"

        if sufixo == ".json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return json.dumps(data, ensure_ascii=False, indent=2), "json"
            except Exception:
                return path.read_text(encoding="utf-8", errors="ignore"), "json"

        if sufixo == ".csv":
            try:
                return path.read_text(encoding="utf-8", errors="ignore"), "csv"
            except Exception:
                return None, "csv"

        if sufixo == ".pdf":
            return self._ler_pdf(path), "pdf"

        return None, sufixo.lstrip(".")

    def _ler_pdf(self, path: Path) -> Optional[str]:
        """Extrai texto de PDF usando pypdf."""
        if not TEM_PYPDF:
            log.warning(
                "pypdf não instalado. Para ler PDFs: pip install pypdf. "
                "Arquivo: %s", path
            )
            return None
        try:
            reader = pypdf.PdfReader(str(path))
            textos = [page.extract_text() or "" for page in reader.pages]
            return "\n\n".join(textos)
        except Exception as e:
            log.error("Erro ao ler PDF '%s': %s", path, e)
            return None

    def _ler_url(self, url: str) -> tuple:
        """Faz download de conteúdo de uma URL."""
        if not TEM_REQUESTS:
            return None, "url"
        try:
            resp = _requests.get(
                url,
                headers={"User-Agent": "DM-Orchestrator/2.0"},
                timeout=15,
            )
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            if "html" in content_type:
                # Remover tags HTML de forma simples
                texto = re.sub(r"<[^>]+>", " ", resp.text)
                texto = re.sub(r"\s+", " ", texto).strip()
                return texto[:50000], "html"
            return resp.text[:50000], "text"
        except Exception as e:
            log.error("Erro ao baixar URL '%s': %s", url, e)
            return None, "url"

    def _indexar_arquivo(self, path: Path, colecao: str) -> tuple:
        """Indexa um arquivo na memória vetorial. Retorna (sucesso, erro)."""
        if not (self.memoria and self.memoria.vetorial):
            return False, "Memória vetorial não disponível"

        conteudo, tipo = self._ler_arquivo(str(path))
        if not conteudo:
            return False, f"Não foi possível ler {path.name}"

        # Chunkar documentos grandes
        chunks = self._chunkar(conteudo, tamanho=1500, sobreposicao=150)
        for i, chunk in enumerate(chunks):
            self.memoria.vetorial.adicionar(
                texto=chunk,
                colecao=colecao,
                metadata={
                    "fonte": str(path),
                    "nome": path.name,
                    "tipo": tipo,
                    "chunk": str(i),
                    "total_chunks": str(len(chunks)),
                },
                origem=self.nome,
            )

        log.debug("Indexado: %s (%d chunks)", path.name, len(chunks))
        return True, None

    @staticmethod
    def _chunkar(texto: str, tamanho: int = 1500,
                 sobreposicao: int = 150) -> List[str]:
        """Divide texto em chunks com sobreposição."""
        if len(texto) <= tamanho:
            return [texto]
        chunks = []
        inicio = 0
        while inicio < len(texto):
            fim = inicio + tamanho
            chunks.append(texto[inicio:fim])
            inicio = fim - sobreposicao
        return chunks

    def _sumarizar_chunks(self, conteudo: str) -> str:
        """Sumariza documento grande em múltiplos chunks."""
        if not self.modelo:
            return conteudo[:1000] + "..."

        chunks = self._chunkar(conteudo, tamanho=6000, sobreposicao=200)
        sumarios_parciais = []

        for i, chunk in enumerate(chunks[:5]):  # Máximo 5 chunks
            sumario = self._consultar_modelo(
                prompt=f"Sumarize esta seção ({i+1}/{len(chunks)}):\n\n{chunk}",
                sistema="Sumarize de forma concisa em 3-5 parágrafos.",
            )
            sumarios_parciais.append(sumario)

        if len(sumarios_parciais) == 1:
            return sumarios_parciais[0]

        # Síntese final
        return self._consultar_modelo(
            prompt="Combine estes sumários parciais em um sumário executivo final:\n\n" +
                   "\n\n---\n\n".join(sumarios_parciais),
            sistema=self.SISTEMA_SUMARIO,
        )
