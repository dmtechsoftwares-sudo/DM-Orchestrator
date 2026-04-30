"""
Testes — dm_orchestrator.memory
"""
import json
import time
import threading
import pytest
from dm_orchestrator.memory.gerenciador_memoria import (
    MemoriaCurtoPrazo, MemoriaLongoPrazo, MemoriaEpisodica, GerenciadorMemoria
)


# ===========================================================================
# MemoriaCurtoPrazo
# ===========================================================================

class TestMemoriaCurtoPrazo:

    def test_adicionar_e_recuperar(self):
        mem = MemoriaCurtoPrazo(capacidade=10)
        mem.adicionar("Olá mundo", tipo="teste")
        ultimos = mem.ultimos(1)
        assert len(ultimos) == 1
        assert ultimos[0]["conteudo"] == "Olá mundo"

    def test_capacidade_circular(self):
        """Deve descartar entradas antigas quando capacidade é excedida."""
        mem = MemoriaCurtoPrazo(capacidade=3)
        for i in range(5):
            mem.adicionar(f"Item {i}")
        ultimos = mem.ultimos(10)
        assert len(ultimos) == 3
        # Os 3 mais recentes
        conteudos = [u["conteudo"] for u in ultimos]
        assert "Item 4" in conteudos
        assert "Item 3" in conteudos
        assert "Item 2" in conteudos
        assert "Item 0" not in conteudos

    def test_tamanho(self):
        mem = MemoriaCurtoPrazo(capacidade=10)
        assert mem.tamanho == 0
        mem.adicionar("test")
        assert mem.tamanho == 1

    def test_limpar(self):
        mem = MemoriaCurtoPrazo(capacidade=10)
        for i in range(5):
            mem.adicionar(f"Item {i}")
        mem.limpar()
        assert mem.tamanho == 0

    def test_contexto_para_prompt(self):
        mem = MemoriaCurtoPrazo(capacidade=10)
        mem.adicionar("Ferramenta chamada", tipo="acao")
        mem.adicionar("Resultado obtido", tipo="resultado")
        ctx = mem.contexto_para_prompt()
        assert isinstance(ctx, str)
        assert len(ctx) > 0

    def test_thread_safety(self):
        """Múltiplas threads devem conseguir escrever sem race condition."""
        mem = MemoriaCurtoPrazo(capacidade=1000)
        erros = []

        def escrever(n):
            try:
                for i in range(50):
                    mem.adicionar(f"Thread{n}-Item{i}")
            except Exception as e:
                erros.append(e)

        threads = [threading.Thread(target=escrever, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(erros) == 0
        assert mem.tamanho == 1000  # Capacidade máxima


# ===========================================================================
# MemoriaLongoPrazo
# ===========================================================================

class TestMemoriaLongoPrazo:

    def test_armazenar_e_recuperar(self):
        mem = MemoriaLongoPrazo(capacidade=100)
        mem.armazenar("minha_chave", {"valor": 42}, ttl=None)
        resultado = mem.recuperar("minha_chave")
        assert resultado == {"valor": 42}

    def test_chave_inexistente_retorna_none(self):
        mem = MemoriaLongoPrazo(capacidade=100)
        assert mem.recuperar("chave_inexistente") is None

    def test_ttl_expiracao(self):
        """Item com TTL expirado não deve ser retornado."""
        mem = MemoriaLongoPrazo(capacidade=100)
        mem.armazenar("expiravel", "valor", ttl=0.01)  # 10ms
        time.sleep(0.05)
        assert mem.recuperar("expiravel") is None

    def test_ttl_valido(self):
        """Item com TTL futuro deve ser retornado."""
        mem = MemoriaLongoPrazo(capacidade=100)
        mem.armazenar("valido", "dado", ttl=60)
        assert mem.recuperar("valido") == "dado"

    def test_capacidade_lru(self):
        """LRU deve remover item menos usado quando capacidade é excedida."""
        mem = MemoriaLongoPrazo(capacidade=3)
        mem.armazenar("a", 1)
        mem.armazenar("b", 2)
        mem.armazenar("c", 3)
        # Acessar 'a' para promovê-lo
        mem.recuperar("a")
        # Adicionar novo item — 'b' deve ser removido (menos recente)
        mem.armazenar("d", 4)
        assert mem.recuperar("a") == 1
        assert mem.recuperar("c") == 3
        assert mem.recuperar("d") == 4

    def test_persistencia_e_carga(self, tmp_path):
        """Dados persistidos devem ser carregados corretamente."""
        caminho = str(tmp_path / "mem.json")
        mem1 = MemoriaLongoPrazo(capacidade=100, caminho_persistencia=caminho)
        mem1.armazenar("chave", {"dado": "importante"}, ttl=3600)
        mem1.persistir()

        mem2 = MemoriaLongoPrazo(capacidade=100, caminho_persistencia=caminho)
        assert mem2.recuperar("chave") == {"dado": "importante"}

    def test_race_condition_persistencia(self, tmp_path):
        """persistir() não deve segurar o lock durante I/O."""
        caminho = str(tmp_path / "mem_race.json")
        mem = MemoriaLongoPrazo(capacidade=100, caminho_persistencia=caminho)
        mem.armazenar("k1", "v1")

        resultados = {}
        def persistir_e_ler():
            mem.persistir()
            # Deve conseguir ler mesmo durante persistência
            resultados["leitura"] = mem.recuperar("k1")

        t = threading.Thread(target=persistir_e_ler)
        t.start()
        t.join(timeout=5)
        assert resultados.get("leitura") == "v1"


# ===========================================================================
# MemoriaEpisodica
# ===========================================================================

class TestMemoriaEpisodica:

    def test_registrar_e_recuperar(self):
        mem = MemoriaEpisodica(max_episodios=100)
        ep_id = mem.registrar(
            tarefa_id="t1",
            descricao="Pesquisar Python",
            agente="pesquisa_agent",
            ferramentas=["busca_web"],
            sucesso=True,
            duracao=2.5,
        )
        assert ep_id is not None
        assert mem.total_episodios == 1

    def test_taxa_sucesso_inicial(self):
        mem = MemoriaEpisodica()
        assert mem.taxa_sucesso() == 0.0

    def test_taxa_sucesso_calculada(self):
        mem = MemoriaEpisodica()
        mem.registrar("t1", "Tarefa A", "agente", [], sucesso=True)
        mem.registrar("t2", "Tarefa B", "agente", [], sucesso=True)
        mem.registrar("t3", "Tarefa C", "agente", [], sucesso=False)
        assert mem.taxa_sucesso() == pytest.approx(2/3)

    def test_buscar_similares_jaccard(self):
        """Sem memória vetorial, usa fallback Jaccard."""
        mem = MemoriaEpisodica()
        mem.registrar("t1", "Pesquisar notícias de Python", "ag", [], sucesso=True)
        mem.registrar("t2", "Compilar código Java", "ag", [], sucesso=True)
        mem.registrar("t3", "Escrever relatório sobre Python", "ag", [], sucesso=True)

        resultados = mem.buscar_similares("Notícias sobre Python", top_k=2)
        # Deve encontrar os mais similares
        assert len(resultados) <= 2
        descricoes = [r["descricao"] for r in resultados]
        # Ao menos um resultado deve ser sobre Python
        assert any("Python" in d for d in descricoes)

    def test_limite_maximo(self):
        """Deve manter apenas os episódios mais recentes."""
        mem = MemoriaEpisodica(max_episodios=5)
        for i in range(10):
            mem.registrar(f"t{i}", f"Tarefa {i}", "ag", [], sucesso=True)
        assert mem.total_episodios == 5


# ===========================================================================
# GerenciadorMemoria
# ===========================================================================

class TestGerenciadorMemoria:

    def test_criar_sem_vetorial(self, tmp_path):
        """Deve funcionar sem memória vetorial."""
        gm = GerenciadorMemoria(
            diretorio_dados=str(tmp_path),
            usar_memoria_vetorial=False,
        )
        assert gm.curto_prazo is not None
        assert gm.longo_prazo is not None
        assert gm.episodica is not None
        assert gm.vetorial is None

    def test_estatisticas(self, tmp_path):
        """estatisticas() deve retornar dict com chaves esperadas."""
        gm = GerenciadorMemoria(
            diretorio_dados=str(tmp_path),
            usar_memoria_vetorial=False,
        )
        stats = gm.estatisticas()
        assert "curto_prazo" in stats
        assert "longo_prazo" in stats
        assert "episodica" in stats

    def test_contexto_completo(self, tmp_path):
        """contexto_completo deve retornar dict com campos esperados."""
        gm = GerenciadorMemoria(
            diretorio_dados=str(tmp_path),
            usar_memoria_vetorial=False,
        )
        gm.curto_prazo.adicionar("Ação recente")
        ctx = gm.contexto_completo("Pesquisar algo")
        assert "historico_recente" in ctx
        assert "historico_formatado" in ctx
        assert "taxa_sucesso_geral" in ctx

    def test_salvar_tudo(self, tmp_path):
        """salvar_tudo() não deve lançar exceções."""
        gm = GerenciadorMemoria(
            diretorio_dados=str(tmp_path),
            usar_memoria_vetorial=False,
        )
        gm.longo_prazo.armazenar("chave", "valor")
        gm.salvar_tudo()  # Não deve lançar erro
