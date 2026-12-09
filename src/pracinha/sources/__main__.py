"""CLI da camada de fontes.

    python -m pracinha.sources              # tabela a partir do snapshot
    python -m pracinha.sources --refresh    # coleta no IBGE e regrava o snapshot
    python -m pracinha.sources --json       # JSON completo (com proveniência)
    python -m pracinha.sources --pop 100000 # quantos PCD numa população de N
"""

from __future__ import annotations

import argparse
import json
import sys

from . import coletar, populacao_sintetica, resumo_texto


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="pracinha.sources")
    parser.add_argument("--refresh", action="store_true",
                        help="refaz a coleta no IBGE e regrava o snapshot")
    parser.add_argument("--json", action="store_true", help="imprime o JSON completo")
    parser.add_argument("--pop", type=int, help="calcula PCD esperados para N pessoas")
    parser.add_argument("--base", choices=("censo", "pnadc"), default="censo",
                        help="critério de prevalência para --pop")
    args = parser.parse_args(argv)

    fontes = coletar(forcar=args.refresh)

    if args.pop:
        print(json.dumps(populacao_sintetica(args.pop, args.base),
                         ensure_ascii=False, indent=2))
        return 0
    if args.json:
        print(json.dumps(fontes, ensure_ascii=False, indent=2))
        return 0

    print(resumo_texto(fontes))
    faltando = [r["rotulo"] for r in fontes["ui"] if r["status"] != "ok"]
    if faltando:
        print("\nSEM DADO: " + "; ".join(faltando))
    return 0


if __name__ == "__main__":
    sys.exit(main())
