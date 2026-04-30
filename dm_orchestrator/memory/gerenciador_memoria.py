#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator: Gerenciador de Memória Compartilhada
# =============================================================================
# Autor: Eduardo Muniz Alves | DM Technology
#
# "Memória: sem ela, cada agente é um amnésico tentando resolver problemas.
#  Com ela, o sistema inteiro aprende e evolui."
#
# Implementa três tipos de memória:
# - Curto prazo: contexto da sessão atual (buffer circular)
# - Longo prazo: conhecimento persistente (key-value com TTL)
# - Episódica: histórico de execuções passadas (log estruturado)
# =============================================================================

import time
import json
import hashlib
import threading
from collections import deque, OrderedDict
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple
from pathlib import Path

from dm_orchestrator.utils.logging import get_logger

log = get_logger(__name__)


@dataclass
class EntradaMemoria:
    """Uma entrada na memória do sistema."""
    chave: str
    valor: Any
    tipo: str = "geral"          # geral, contexto, resultado, ferramenta
    criado_em: float = field(default_factory=time.time)
    acessado_em: float = field(default_factory=time.time)
    ttl: float = 0.0             # 0 = sem expiração
    acessos: int = 0
    origem: str = ""             # Qual agente criou
    tags: List[str] = field(default_factory=list)
    
    @property
    def expirado(self) -> bool:
        if self.ttl is None or self.ttl <= 0:
            return False
        return (time.time() - self.criado_em) > self.ttl
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class MemoriaCurtoPrazo:
    """
    Memória de curto prazo: buffer circular para contexto da sessão.
    
    "Curto prazo: o que aconteceu nos últimos minutos.
     Tipo memória RAM — rápida, limitada, e some quando desliga."
    
    Implementação: deque com tamanho máximo.
    Quando enche, descarta os mais antigos automaticamente.
    """
    
    def __init__(self, capacidade: int = 1000):
        self._buffer: deque = deque(maxlen=capacidade)
        self._lock = threading.Lock()
        self.capacidade = capacidade
    
    def adicionar(self, conteudo: Any, tipo: str = "mensagem",
                  origem: str = "") -> None:
        """Adiciona item à memória de curto prazo."""
        with self._lock:
            self._buffer.append({
                "conteudo": conteudo,
                "tipo": tipo,
                "origem": origem,
                "timestamp": time.time()
            })
    
    def ultimos(self, n: int = 10) -> List[Dict]:
        """Retorna os últimos N itens."""
        with self._lock:
            items = list(self._buffer)
            return items[-n:]
    
    def buscar_por_tipo(self, tipo: str) -> List[Dict]:
        """Filtra itens por tipo."""
        with self._lock:
            return [item for item in self._buffer if item["tipo"] == tipo]
    
    def contexto_para_prompt(self, max_itens: int = 20) -> str:
        """
        Formata a memória recente como contexto para prompt de LLM.
        
        "Transformar memória em texto: a arte de resumir
         sem perder informação. Compressão semântica."
        """
        itens = self.ultimos(max_itens)
        linhas = []
        for item in itens:
            origem = item.get("origem", "sistema")
            conteudo = item.get("conteudo", "")
            linhas.append(f"[{origem}]: {conteudo}")
        return "\n".join(linhas)
    
    def limpar(self) -> None:
        with self._lock:
            self._buffer.clear()
    
    @property
    def tamanho(self) -> int:
        return len(self._buffer)


class MemoriaLongoPrazo:
    """
    Memória de longo prazo: armazenamento key-value com TTL e persistência.
    
    "Longo prazo: o conhecimento que sobrevive entre sessões.
     Tipo HD — mais lento, mas não esquece (até formatar)."
    
    Implementação: OrderedDict com TTL, LRU eviction, e persistência JSON.
    """
    
    def __init__(self, capacidade: int = 10000,
                 caminho_persistencia: Optional[str] = None):
        self._store: OrderedDict[str, EntradaMemoria] = OrderedDict()
        self._lock = threading.Lock()
        self.capacidade = capacidade
        self.caminho = caminho_persistencia
        
        # Carregar dados persistidos se existirem
        if caminho_persistencia:
            self._carregar()
    
    def guardar(self, chave: str, valor: Any, tipo: str = "geral",
                ttl: float = 0.0, origem: str = "",
                tags: Optional[List[str]] = None) -> None:
        """
        Armazena um valor na memória de longo prazo.
        
        "Guardar: salvar pra depois. Mas com inteligência —
         se a memória encher, o menos usado vai embora."
        """
        with self._lock:
            entrada = EntradaMemoria(
                chave=chave,
                valor=valor,
                tipo=tipo,
                ttl=ttl,
                origem=origem,
                tags=tags or []
            )
            
            # Se já existe, atualizar
            if chave in self._store:
                self._store.move_to_end(chave)
            
            self._store[chave] = entrada
            
            # Eviction LRU se exceder capacidade
            while len(self._store) > self.capacidade:
                self._store.popitem(last=False)
    
    def recuperar(self, chave: str) -> Optional[Any]:
        """Recupera valor pela chave. Retorna None se não existir ou expirado."""
        with self._lock:
            if chave not in self._store:
                return None
            
            entrada = self._store[chave]
            
            # Verificar expiração
            if entrada.expirado:
                del self._store[chave]
                return None
            
            # Atualizar acesso (LRU)
            entrada.acessado_em = time.time()
            entrada.acessos += 1
            self._store.move_to_end(chave)
            
            return entrada.valor
    
    def buscar_por_tags(self, tags: List[str]) -> List[EntradaMemoria]:
        """Busca entradas que contenham todas as tags especificadas."""
        with self._lock:
            resultados = []
            tags_set = set(tags)
            for entrada in self._store.values():
                if not entrada.expirado and tags_set.issubset(set(entrada.tags)):
                    resultados.append(entrada)
            return resultados
    
    def buscar_por_tipo(self, tipo: str) -> List[EntradaMemoria]:
        """Busca entradas por tipo."""
        with self._lock:
            return [e for e in self._store.values()
                    if e.tipo == tipo and not e.expirado]
    
    def remover(self, chave: str) -> bool:
        with self._lock:
            if chave in self._store:
                del self._store[chave]
                return True
            return False
    
    def limpar_expirados(self) -> int:
        """Remove todas as entradas expiradas. Retorna quantas removeu."""
        with self._lock:
            expirados = [k for k, v in self._store.items() if v.expirado]
            for k in expirados:
                del self._store[k]
            return len(expirados)
    
    def persistir(self) -> None:
        """
        Salva a memória em disco sem segurar o lock durante I/O.

        Copia os dados enquanto segura o lock (operação rápida),
        libera o lock, e então escreve em disco (operação lenta).
        Evita bloquear leituras/escritas simultâneas durante o flush.
        """
        if not self.caminho:
            return

        # Fase 1 — copiar dados com lock (rápido)
        with self._lock:
            dados = {
                chave: entrada.to_dict()
                for chave, entrada in self._store.items()
                if not entrada.expirado
            }

        # Fase 2 — escrever em disco sem lock (lento)
        Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)
        with open(self.caminho, 'w', encoding='utf-8') as f:
            json.dump(dados, f, ensure_ascii=False, indent=2, default=str)
    
    def _carregar(self) -> None:
        """Carrega memória do disco."""
        if not self.caminho or not Path(self.caminho).exists():
            return
        try:
            with open(self.caminho, 'r', encoding='utf-8') as f:
                dados = json.load(f)
            for chave, d in dados.items():
                entrada = EntradaMemoria(
                    chave=d['chave'],
                    valor=d['valor'],
                    tipo=d.get('tipo', 'geral'),
                    criado_em=d.get('criado_em', time.time()),
                    ttl=d.get('ttl', 0),
                    origem=d.get('origem', ''),
                    tags=d.get('tags', [])
                )
                if not entrada.expirado:
                    self._store[chave] = entrada
        except (json.JSONDecodeError, KeyError):
            pass
    
    @property
    def tamanho(self) -> int:
        return len(self._store)


class MemoriaEpisodica:
    """
    Memória episódica: histórico de execuções e eventos.
    
    "Episódica: lembrar o que aconteceu, quando, e o resultado.
     Tipo diário de bordo — registra tudo pra aprender com o passado."
    
    Cada episódio registra uma execução completa: tarefa, agente,
    ferramentas usadas, resultado, duração, e se deu certo ou não.
    """
    
    def __init__(self, max_episodios: int = 5000,
                 caminho_persistencia: Optional[str] = None):
        self._episodios: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self.max_episodios = max_episodios
        self.caminho = caminho_persistencia
        self._vetor_memoria: Optional[Any] = None  # Injetado pelo GerenciadorMemoria

        if caminho_persistencia:
            self._carregar()
    
    def registrar(self, tarefa_id: str, descricao: str,
                  agente: str, ferramentas: List[str],
                  sucesso: bool, resultado: Any = None,
                  duracao: float = 0.0, erro: Optional[str] = None,
                  contexto: Optional[Dict] = None) -> str:
        """
        Registra um episódio de execução.

        Além de armazenar no log interno, indexa o episódio na
        memória vetorial (se disponível) para busca semântica futura.
        """
        episodio_id = hashlib.md5(
            f"{tarefa_id}:{time.time()}".encode()
        ).hexdigest()[:12]

        episodio = {
            "id": episodio_id,
            "tarefa_id": tarefa_id,
            "descricao": descricao,
            "agente": agente,
            "ferramentas": ferramentas,
            "sucesso": sucesso,
            "resultado": str(resultado)[:500] if resultado else None,
            "erro": erro,
            "duracao": duracao,
            "contexto": contexto or {},
            "timestamp": time.time()
        }

        with self._lock:
            self._episodios.append(episodio)
            if len(self._episodios) > self.max_episodios:
                self._episodios = self._episodios[-self.max_episodios:]

        # Indexar na memória vetorial de forma assíncrona (best-effort)
        if self._vetor_memoria is not None:
            try:
                self._vetor_memoria.adicionar(
                    texto=descricao,
                    colecao="episodios",
                    metadata={
                        "tarefa_id": tarefa_id,
                        "agente": agente,
                        "sucesso": str(sucesso),
                        "duracao": str(duracao),
                    },
                    origem=agente,
                    id_externo=episodio_id,
                )
            except Exception as e:
                log.debug("Falha ao indexar episódio vetorial: %s", e)

        return episodio_id
    
    def buscar_similares(self, descricao: str, top_k: int = 5) -> List[Dict]:
        """
        Busca episódios similares.

        Delega à MemoriaVetorial se disponível (busca semântica real),
        caso contrário usa fallback Jaccard sobre palavras.
        """
        # Tentar busca semântica via vetor
        if self._vetor_memoria is not None:
            try:
                resultados = self._vetor_memoria.buscar(
                    descricao, colecao="episodios", top_k=top_k
                )
                if resultados:
                    # Re-hidratar dados completos do episódio via tarefa_id
                    ids_retornados = {r["metadata"].get("tarefa_id") for r in resultados}
                    with self._lock:
                        eps_mapa = {
                            e["tarefa_id"]: e for e in self._episodios
                            if e["tarefa_id"] in ids_retornados
                        }
                    return [
                        eps_mapa[r["metadata"]["tarefa_id"]]
                        for r in resultados
                        if r["metadata"].get("tarefa_id") in eps_mapa
                    ]
            except Exception as e:
                log.warning("Busca vetorial falhou, usando fallback Jaccard: %s", e)

        # Fallback: Jaccard similarity
        palavras_query = set(descricao.lower().split())
        scores = []
        with self._lock:
            for ep in self._episodios:
                palavras_ep = set(ep["descricao"].lower().split())
                intersecao = len(palavras_query & palavras_ep)
                uniao = len(palavras_query | palavras_ep)
                score = intersecao / uniao if uniao > 0 else 0
                scores.append((score, ep))

        scores.sort(key=lambda x: -x[0])
        return [ep for _, ep in scores[:top_k] if _ > 0]
    
    def taxa_sucesso(self, agente: Optional[str] = None,
                     ultimos_n: int = 100) -> float:
        """Calcula taxa de sucesso (geral ou por agente)."""
        with self._lock:
            episodios = self._episodios[-ultimos_n:]
            if agente:
                episodios = [e for e in episodios if e["agente"] == agente]
            if not episodios:
                return 0.0
            sucessos = sum(1 for e in episodios if e["sucesso"])
            return sucessos / len(episodios)
    
    def tempo_medio(self, agente: Optional[str] = None) -> float:
        """Calcula tempo médio de execução."""
        with self._lock:
            episodios = self._episodios
            if agente:
                episodios = [e for e in episodios if e["agente"] == agente]
            duracoes = [e["duracao"] for e in episodios if e["duracao"] > 0]
            return sum(duracoes) / len(duracoes) if duracoes else 0.0
    
    def erros_frequentes(self, top_k: int = 10) -> List[Tuple[str, int]]:
        """Lista os erros mais frequentes."""
        from collections import Counter
        with self._lock:
            erros = [e["erro"] for e in self._episodios
                     if e["erro"] and not e["sucesso"]]
        contagem = Counter(erros)
        return contagem.most_common(top_k)
    
    def persistir(self) -> None:
        if not self.caminho:
            return
        with self._lock:
            Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)
            with open(self.caminho, 'w', encoding='utf-8') as f:
                json.dump(self._episodios, f, ensure_ascii=False, indent=2)
    
    def _carregar(self) -> None:
        if not self.caminho or not Path(self.caminho).exists():
            return
        try:
            with open(self.caminho, 'r', encoding='utf-8') as f:
                self._episodios = json.load(f)
        except (json.JSONDecodeError, KeyError):
            self._episodios = []
    
    @property
    def total_episodios(self) -> int:
        return len(self._episodios)


class GerenciadorMemoria:
    """
    Gerenciador central de memória do orquestrador.

    Coordena quatro tipos de memória:
    - Curto prazo  : buffer circular (contexto de sessão)
    - Longo prazo  : key-value com TTL e LRU eviction
    - Episódica    : histórico de execuções (com busca semântica vetorial)
    - Vetorial     : embeddings semânticos via ChromaDB
    """

    def __init__(self, diretorio_dados: str = "./dm_orchestrator_data",
                 usar_memoria_vetorial: bool = True):
        self.diretorio = Path(diretorio_dados)
        self.diretorio.mkdir(parents=True, exist_ok=True)

        self.curto_prazo = MemoriaCurtoPrazo(capacidade=1000)
        self.longo_prazo = MemoriaLongoPrazo(
            capacidade=10000,
            caminho_persistencia=str(self.diretorio / "memoria_longo_prazo.json")
        )
        self.episodica = MemoriaEpisodica(
            max_episodios=5000,
            caminho_persistencia=str(self.diretorio / "memoria_episodica.json")
        )

        # Memória vetorial (opcional — graceful degradation)
        self.vetorial: Optional[Any] = None
        if usar_memoria_vetorial:
            try:
                from dm_orchestrator.memory.memoria_vetorial import MemoriaVetorial
                self.vetorial = MemoriaVetorial(
                    diretorio=str(self.diretorio / "vetorial")
                )
                # Injetar referência na memória episódica para busca semântica
                self.episodica._vetor_memoria = self.vetorial
                log.info("Memória vetorial ativada")
            except Exception as e:
                log.warning("Memória vetorial indisponível: %s", e)
        else:
            self.episodica._vetor_memoria = None
    
    def contexto_completo(self, tarefa_descricao: str = "",
                          max_curto_prazo: int = 10,
                          max_episodios: int = 3) -> Dict[str, Any]:
        """
        Monta o contexto completo para uma tarefa, combinando
        os três tipos de memória.

        O histórico de curto prazo é incluído tanto como lista raw
        quanto como string formatada pronta para prompt de LLM.
        """
        contexto: Dict[str, Any] = {
            "historico_recente": self.curto_prazo.ultimos(max_curto_prazo),
            "historico_formatado": self.curto_prazo.contexto_para_prompt(max_curto_prazo),
            "episodios_similares": [],
            "taxa_sucesso_geral": self.episodica.taxa_sucesso()
        }

        if tarefa_descricao:
            contexto["episodios_similares"] = \
                self.episodica.buscar_similares(tarefa_descricao, max_episodios)

        return contexto
    
    def salvar_tudo(self) -> None:
        """Persiste todas as memórias em disco."""
        self.longo_prazo.persistir()
        self.episodica.persistir()
    
    def estatisticas(self) -> Dict[str, Any]:
        """Retorna estatísticas de uso da memória."""
        stats: Dict[str, Any] = {
            "curto_prazo": {
                "itens": self.curto_prazo.tamanho,
                "capacidade": self.curto_prazo.capacidade
            },
            "longo_prazo": {
                "itens": self.longo_prazo.tamanho,
                "capacidade": self.longo_prazo.capacidade
            },
            "episodica": {
                "total_episodios": self.episodica.total_episodios,
                "taxa_sucesso": self.episodica.taxa_sucesso(),
                "tempo_medio": self.episodica.tempo_medio()
            },
        }
        if self.vetorial is not None:
            stats["vetorial"] = self.vetorial.estatisticas()
        return stats
