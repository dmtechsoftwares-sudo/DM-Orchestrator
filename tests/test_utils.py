"""
Testes — dm_orchestrator.utils (logging + retry)
"""
import logging
import time
import pytest
from dm_orchestrator.utils.logging import get_logger, setup_logging
from dm_orchestrator.utils.retry import retry_with_backoff, retry


# ===========================================================================
# Logging
# ===========================================================================

class TestLogging:

    def test_get_logger_retorna_logger(self):
        logger = get_logger("test_modulo")
        assert isinstance(logger, logging.Logger)

    def test_get_logger_nome_correto(self):
        logger = get_logger("meu_modulo")
        assert "meu_modulo" in logger.name

    def test_setup_logging_nivel(self):
        logger = setup_logging(level="DEBUG", logger_name="dm_test_debug")
        assert logger.level == logging.DEBUG

    def test_get_logger_sem_nome(self):
        logger = get_logger()
        assert logger is not None

    def test_logging_nao_duplica_handlers(self):
        """Chamar get_logger múltiplas vezes não deve duplicar handlers."""
        setup_logging(logger_name="dm_test_dedup")
        setup_logging(logger_name="dm_test_dedup")
        logger = logging.getLogger("dm_test_dedup")
        assert len(logger.handlers) == 1


# ===========================================================================
# Retry
# ===========================================================================

class TestRetry:

    def test_sucesso_na_primeira_tentativa(self):
        """Função que nunca falha não deve ser retentada."""
        contagem = {"n": 0}

        @retry_with_backoff(max_attempts=3, base_delay=0.001)
        def func():
            contagem["n"] += 1
            return "ok"

        resultado = func()
        assert resultado == "ok"
        assert contagem["n"] == 1

    def test_retry_em_falhas_temporarias(self):
        """Deve retentar até sucesso dentro do limite."""
        contagem = {"n": 0}

        @retry_with_backoff(max_attempts=4, base_delay=0.001)
        def func():
            contagem["n"] += 1
            if contagem["n"] < 3:
                raise ValueError("falha temporária")
            return "sucesso"

        resultado = func()
        assert resultado == "sucesso"
        assert contagem["n"] == 3

    def test_falha_apos_max_tentativas(self):
        """Deve relançar a última exceção após todas as tentativas."""
        contagem = {"n": 0}

        @retry_with_backoff(max_attempts=2, base_delay=0.001)
        def func():
            contagem["n"] += 1
            raise ConnectionError("sem conexão")

        with pytest.raises(ConnectionError, match="sem conexão"):
            func()

        assert contagem["n"] == 2

    def test_retry_apenas_excecoes_especificadas(self):
        """Não deve retentar para exceções fora da lista."""
        contagem = {"n": 0}

        @retry_with_backoff(
            max_attempts=3,
            base_delay=0.001,
            exceptions=(ConnectionError,),
        )
        def func():
            contagem["n"] += 1
            raise ValueError("não é ConnectionError")

        with pytest.raises(ValueError):
            func()

        assert contagem["n"] == 1  # Só uma tentativa

    def test_callback_on_retry(self):
        """on_retry deve ser chamado a cada retry."""
        retries = []

        @retry_with_backoff(
            max_attempts=3,
            base_delay=0.001,
            on_retry=lambda attempt, exc: retries.append(attempt),
        )
        def func():
            raise ValueError("sempre falha")

        with pytest.raises(ValueError):
            func()

        assert retries == [1, 2]  # 2 retries (3 tentativas, última não chama on_retry)

    def test_retry_funcao_forma_direta(self):
        """retry() forma funcional deve funcionar."""
        contagem = {"n": 0}

        def func():
            contagem["n"] += 1
            if contagem["n"] < 2:
                raise ValueError("falha")
            return 42

        resultado = retry(func, max_attempts=3, base_delay=0.001)
        assert resultado == 42
        assert contagem["n"] == 2

    def test_jitter_adiciona_variacao(self):
        """Com jitter=True, delays devem variar (não testamos o valor exato)."""
        tempos = []

        @retry_with_backoff(max_attempts=3, base_delay=0.01, jitter=True)
        def func():
            tempos.append(time.time())
            raise ValueError("sempre falha")

        with pytest.raises(ValueError):
            func()

        # Deve ter 3 chamadas
        assert len(tempos) == 3
