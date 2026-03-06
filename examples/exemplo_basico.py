#!/usr/bin/env python3
"""
DM-Orchestrator: Exemplo Básico de Uso
Autor: Eduardo Muniz Alves | DM Technology

"Exemplo: a melhor documentação que existe.
 Código que funciona vale mais que mil palavras."
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dm_orchestrator.execution.executor_dag import Orquestrador
from dm_orchestrator.core.types import ConfiguracaoMCP


def main():
    # Criar orquestrador
    orch = Orquestrador({
        "modelo": "gpt-4.1-mini",
        "temperatura": 0.7,
        "diretorio_dados": "./dados_exemplo"
    })
    
    print("=== DM-Orchestrator ===")
    print(f"Versão: {orch.status()['versao']}")
    print(f"Ferramentas: {len(orch.registro.listar())}")
    
    # Registrar ferramenta personalizada
    @orch.registro.registrar_funcao
    def somar(a: int, b: int) -> int:
        """Soma dois números. Simples assim."""
        return a + b
    
    @orch.registro.registrar_funcao
    def fibonacci(n: int) -> list:
        """Calcula sequência de Fibonacci."""
        fib = [0, 1]
        for i in range(2, n):
            fib.append(fib[-1] + fib[-2])
        return fib[:n]
    
    print(f"\nFerramentas após registro: {len(orch.registro.listar())}")
    
    for f in orch.registro.listar():
        print(f"  - {f.nome}: {f.descricao[:60]}")
    
    # Testar execução de ferramenta
    resultado = orch.registro.executar("somar", {"a": 42, "b": 58})
    print(f"\nSoma 42 + 58 = {resultado.dados}")
    
    resultado = orch.registro.executar("fibonacci", {"n": 10})
    print(f"Fibonacci(10) = {resultado.dados}")
    
    # Status da memória
    print(f"\nMemória: {orch.memoria.estatisticas()}")
    
    print("\n=== Orquestrador pronto para uso! ===")


if __name__ == "__main__":
    main()
