#!/usr/bin/env python3
# =============================================================================
# DM-Orchestrator — Entrypoint CLI
# =============================================================================
import sys
import os


def main():
    import argparse
    parser = argparse.ArgumentParser(
        prog="dm-orchestrator",
        description="DM-Orchestrator — Sistema de Orquestração de IA",
    )
    subparsers = parser.add_subparsers(dest="comando")

    # Subcomando: api
    api_p = subparsers.add_parser("api", help="Iniciar servidor FastAPI")
    api_p.add_argument("--host", default=os.environ.get("DM_API_HOST", "0.0.0.0"))
    api_p.add_argument("--port", type=int, default=int(os.environ.get("DM_API_PORT", "8000")))
    api_p.add_argument("--reload", action="store_true", default=False)
    api_p.add_argument("--workers", type=int, default=1)

    # Subcomando: executar
    exec_p = subparsers.add_parser("executar", help="Executar uma tarefa diretamente")
    exec_p.add_argument("descricao", help="Descrição da tarefa em linguagem natural")

    args = parser.parse_args()

    if args.comando == "api":
        _cmd_api(args)
    elif args.comando == "executar":
        _cmd_executar(args)
    else:
        parser.print_help()
        sys.exit(0)


def _cmd_api(args):
    try:
        import uvicorn
    except ImportError:
        print("uvicorn não instalado. Execute: pip install 'dm-orchestrator[api]'")
        sys.exit(1)

    from dm_orchestrator.api.server import criar_app
    app = criar_app()
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        reload=args.reload,
        workers=args.workers if not args.reload else 1,
    )


def _cmd_executar(args):
    from dm_orchestrator.execution.executor_dag import Orquestrador
    orch = Orquestrador()
    resultado = orch.executar(args.descricao)
    if resultado.sucesso:
        print("✓ Sucesso:")
        import json
        print(json.dumps(resultado.dados, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"✗ Erro: {resultado.erro}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
