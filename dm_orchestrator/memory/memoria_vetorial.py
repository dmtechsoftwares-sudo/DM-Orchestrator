#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Memória Vetorial com ChromaDB
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# Quarto nível de memória — semântico e persistente.
# Armazena conhecimento como vetores de embedding para busca
# por similaridade real (cosine), substituindo a heurística
# frágil de Jaccard sobre palavras.
#
# Fallback gracioso: se chromadb não estiver instalado,
# a classe opera em modo degradado (in-memory com Jaccard).
# =============================================================================

from __future__ import annotations

import json
import time
import hashlib
import threading
import os
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass, field

from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Verificar dependências opcionais
# ---------------------------------------------------------------------------
try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    TEM_CHROMA = True
except ImportError:
    TEM_CHROMA = False
    log.warning(
        "ChromaDB não instalado. MemoriaVetorial operará em modo degradado. "
        "Instale com: pip install chromadb"
    )

try:
    from openai import OpenAI as _OpenAI
    TEM_OPENAI = True
except ImportError:
    TEM_OPENAI = False


# ---------------------------------------------------------------------------
# Gerador de Embeddings
# ---------------------------------------------------------------------------

class GeradorEmbedding:
    """
    Gera embeddings vetoriais para textos.

    Estratégia:
    1. Se OpenAI disponível e OPENAI_API_KEY definida → text-embedding-3-small
    2. Fallback: embedding TF-IDF esparso (sem dependências extras)
    """

    MODELO_OPENAI = "text-embedding-3-small"
    DIM_OPENAI = 1536
    DIM_FALLBACK = 512

    def __init__(self, usar_openai: bool = True):
        self._usar_openai = usar_openai and TEM_OPENAI and bool(
            os.environ.get("OPENAI_API_KEY")
        )
        self._cliente: Optional[Any] = None
        self._vocab: Dict[str, int] = {}  # Para fallback TF-IDF
        self._lock = threading.Lock()

        if self._usar_openai:
            log.info("GeradorEmbedding: usando OpenAI %s", self.MODELO_OPENAI)
        else:
            log.info("GeradorEmbedding: usando fallback TF-IDF (dim=%d)", self.DIM_FALLBACK)

    @property
    def dimensao(self) -> int:
        return self.DIM_OPENAI if self._usar_openai else self.DIM_FALLBACK

    def gerar(self, texto: str) -> List[float]:
        """Gera embedding para um texto."""
        if self._usar_openai:
            return self._gerar_openai(texto)
        return self._gerar_fallback(texto)

    def gerar_batch(self, textos: List[str]) -> List[List[float]]:
        """Gera embeddings para uma lista de textos."""
        if self._usar_openai:
            return self._gerar_openai_batch(textos)
        return [self._gerar_fallback(t) for t in textos]

    def _get_cliente(self) -> Any:
        if self._cliente is None:
            self._cliente = _OpenAI()
        return self._cliente

    def _gerar_openai(self, texto: str) -> List[float]:
        """Gera embedding via API OpenAI."""
        try:
            resp = self._get_cliente().embeddings.create(
                model=self.MODELO_OPENAI,
                input=texto[:8191],  # limite do modelo
            )
            return resp.data[0].embedding
        except Exception as e:
            log.warning("Falha ao gerar embedding OpenAI: %s. Usando fallback.", e)
            return self._gerar_fallback(texto)

    def _gerar_openai_batch(self, textos: List[str]) -> List[List[float]]:
        """Gera embeddings em batch via API OpenAI."""
        try:
            resp = self._get_cliente().embeddings.create(
                model=self.MODELO_OPENAI,
                input=[t[:8191] for t in textos],
            )
            return [item.embedding for item in resp.data]
        except Exception as e:
            log.warning("Falha ao gerar embeddings batch OpenAI: %s. Usando fallback.", e)
            return [self._gerar_fallback(t) for t in textos]

    def _gerar_fallback(self, texto: str) -> List[float]:
        """
        Embedding TF esparso como fallback.

        Projeta o texto em um vetor de dimensão fixa usando
        hashing trick (sem vocabulário fixo, sem dependências extras).
        """
        palavras = texto.lower().split()
        vetor = [0.0] * self.DIM_FALLBACK

        for palavra in palavras:
            # Hash da palavra → índice no vetor
            h = int(hashlib.md5(palavra.encode()).hexdigest(), 16)
            idx = h % self.DIM_FALLBACK
            vetor[idx] += 1.0

        # Normalizar L2
        norma = (sum(x * x for x in vetor) ** 0.5) or 1.0
        return [x / norma for x in vetor]


# ---------------------------------------------------------------------------
# MemoriaVetorial
# ---------------------------------------------------------------------------

@dataclass
class EntradaVetorial:
    """Uma entrada na memória vetorial."""
    id: str
    texto: str
    embedding: List[float]
    metadata: Dict[str, Any] = field(default_factory=dict)
    criado_em: float = field(default_factory=time.time)
    origem: str = ""
    tags: List[str] = field(default_factory=list)


class MemoriaVetorial:
    """
    Memória vetorial persistente para busca semântica.

    Armazena conhecimento, episódios e contexto como embeddings
    e permite busca por similaridade de cosseno.

    Suporta múltiplas coleções:
    - "episodios"    : histórico de execuções
    - "conhecimento" : fatos e documentos indexados
    - "vault"        : notas do Obsidian e documentos externos

    Se ChromaDB não estiver disponível, opera em modo in-memory
    com busca cosine manual (sem persistência em disco).
    """

    def __init__(
        self,
        diretorio: str = "./dm_orch_data/vetorial",
        usar_openai_embeddings: bool = True,
    ):
        self.diretorio = diretorio
        self._gerador = GeradorEmbedding(usar_openai=usar_openai_embeddings)
        self._lock = threading.Lock()

        if TEM_CHROMA:
            self._client = chromadb.PersistentClient(
                path=diretorio,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            self._colecoes: Dict[str, Any] = {}
            log.info("MemoriaVetorial: ChromaDB ativo em '%s'", diretorio)
        else:
            # Fallback in-memory
            self._client = None
            self._dados_memory: Dict[str, List[EntradaVetorial]] = {}
            log.warning("MemoriaVetorial: modo fallback in-memory (sem persistência)")

    # -----------------------------------------------------------------------
    # Interface pública
    # -----------------------------------------------------------------------

    def adicionar(
        self,
        texto: str,
        colecao: str = "conhecimento",
        metadata: Optional[Dict[str, Any]] = None,
        origem: str = "",
        tags: Optional[List[str]] = None,
        id_externo: Optional[str] = None,
    ) -> str:
        """
        Adiciona um texto à memória vetorial.

        Args:
            texto: Conteúdo a indexar.
            colecao: Coleção de destino (episodios, conhecimento, vault, etc.)
            metadata: Metadados arbitrários.
            origem: Identificador da fonte (agente, arquivo, etc.)
            tags: Tags para filtro adicional.
            id_externo: ID customizado (gerado automaticamente se None).

        Returns:
            ID da entrada criada.
        """
        entrada_id = id_externo or hashlib.sha256(
            f"{texto[:100]}:{time.time()}".encode()
        ).hexdigest()[:16]

        embedding = self._gerador.gerar(texto)
        meta = {
            "texto": texto[:1000],   # ChromaDB armazena metadata como string
            "origem": origem,
            "tags": json.dumps(tags or []),
            "criado_em": str(time.time()),
            **(metadata or {}),
        }

        if TEM_CHROMA:
            col = self._get_colecao(colecao)
            col.upsert(
                ids=[entrada_id],
                embeddings=[embedding],
                metadatas=[meta],
                documents=[texto[:2000]],
            )
        else:
            with self._lock:
                if colecao not in self._dados_memory:
                    self._dados_memory[colecao] = []
                self._dados_memory[colecao].append(
                    EntradaVetorial(
                        id=entrada_id,
                        texto=texto,
                        embedding=embedding,
                        metadata=meta,
                        origem=origem,
                        tags=tags or [],
                    )
                )

        log.debug("Entrada '%s' adicionada à coleção '%s'", entrada_id[:8], colecao)
        return entrada_id

    def buscar(
        self,
        query: str,
        colecao: str = "conhecimento",
        top_k: int = 5,
        filtro_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Busca as entradas mais similares à query por cosine similarity.

        Returns:
            Lista de dicts com campos: id, texto, score, metadata, origem.
        """
        if not query.strip():
            return []

        query_embedding = self._gerador.gerar(query)

        if TEM_CHROMA:
            return self._buscar_chroma(query_embedding, colecao, top_k, filtro_metadata)
        return self._buscar_fallback(query_embedding, colecao, top_k)

    def buscar_multi_colecao(
        self,
        query: str,
        colecoes: List[str],
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """Busca em múltiplas coleções e retorna resultados unificados."""
        todos: List[Dict[str, Any]] = []
        per_col = max(1, top_k // len(colecoes))
        for col in colecoes:
            todos.extend(self.buscar(query, colecao=col, top_k=per_col))
        # Re-ordenar por score
        todos.sort(key=lambda x: x.get("score", 0), reverse=True)
        return todos[:top_k]

    def remover(self, entrada_id: str, colecao: str = "conhecimento") -> bool:
        """Remove uma entrada da memória vetorial."""
        if TEM_CHROMA:
            try:
                col = self._get_colecao(colecao)
                col.delete(ids=[entrada_id])
                return True
            except Exception as e:
                log.warning("Erro ao remover '%s': %s", entrada_id, e)
                return False
        else:
            with self._lock:
                lista = self._dados_memory.get(colecao, [])
                antes = len(lista)
                self._dados_memory[colecao] = [
                    e for e in lista if e.id != entrada_id
                ]
                return len(self._dados_memory[colecao]) < antes

    def contar(self, colecao: str = "conhecimento") -> int:
        """Retorna número de entradas em uma coleção."""
        if TEM_CHROMA:
            try:
                return self._get_colecao(colecao).count()
            except Exception:
                return 0
        return len(self._dados_memory.get(colecao, []))

    def listar_colecoes(self) -> List[str]:
        """Lista coleções disponíveis."""
        if TEM_CHROMA:
            return [c.name for c in self._client.list_collections()]
        return list(self._dados_memory.keys())

    def estatisticas(self) -> Dict[str, Any]:
        """Retorna estatísticas da memória vetorial."""
        return {
            "backend": "chromadb" if TEM_CHROMA else "fallback_memory",
            "embedding_model": (
                GeradorEmbedding.MODELO_OPENAI
                if self._gerador._usar_openai else "tfidf_hashing"
            ),
            "dimensao": self._gerador.dimensao,
            "colecoes": {
                col: self.contar(col)
                for col in self.listar_colecoes()
            },
        }

    # -----------------------------------------------------------------------
    # Internos
    # -----------------------------------------------------------------------

    def _get_colecao(self, nome: str) -> Any:
        """Retorna ou cria uma coleção ChromaDB."""
        if nome not in self._colecoes:
            self._colecoes[nome] = self._client.get_or_create_collection(
                name=nome,
                metadata={"hnsw:space": "cosine"},
            )
        return self._colecoes[nome]

    def _buscar_chroma(
        self,
        embedding: List[float],
        colecao: str,
        top_k: int,
        filtro: Optional[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        try:
            col = self._get_colecao(colecao)
            kwargs: Dict[str, Any] = {
                "query_embeddings": [embedding],
                "n_results": min(top_k, col.count() or 1),
                "include": ["documents", "metadatas", "distances"],
            }
            if filtro:
                kwargs["where"] = filtro

            res = col.query(**kwargs)
            resultados = []
            for i, doc in enumerate(res["documents"][0]):
                meta = res["metadatas"][0][i] if res["metadatas"] else {}
                dist = res["distances"][0][i] if res["distances"] else 1.0
                resultados.append({
                    "id": res["ids"][0][i],
                    "texto": doc,
                    "score": 1.0 - dist,   # ChromaDB retorna distância cosine [0,2]
                    "metadata": meta,
                    "origem": meta.get("origem", ""),
                })
            return resultados
        except Exception as e:
            log.error("Erro na busca ChromaDB: %s", e)
            return []

    def _buscar_fallback(
        self,
        query_embedding: List[float],
        colecao: str,
        top_k: int,
    ) -> List[Dict[str, Any]]:
        """Busca cosine manual sobre dados in-memory."""
        with self._lock:
            entradas = list(self._dados_memory.get(colecao, []))

        scores = []
        for entrada in entradas:
            score = self._cosine(query_embedding, entrada.embedding)
            scores.append((score, entrada))

        scores.sort(key=lambda x: -x[0])
        return [
            {
                "id": e.id,
                "texto": e.texto,
                "score": s,
                "metadata": e.metadata,
                "origem": e.origem,
            }
            for s, e in scores[:top_k]
            if s > 0.0
        ]

    @staticmethod
    def _cosine(a: List[float], b: List[float]) -> float:
        """Cosine similarity entre dois vetores."""
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = sum(x * x for x in a) ** 0.5
        norm_b = sum(x * x for x in b) ** 0.5
        if not norm_a or not norm_b:
            return 0.0
        return dot / (norm_a * norm_b)
