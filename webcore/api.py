"""Núcleo HTTP do laboratório, compartilhado entre o servidor local e o deploy."""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "ui"))

import sim_service  # noqa: E402
from pracinha import populacao  # noqa: E402
from pracinha.sources import coletar, datajud  # noqa: E402


def _erro(msg: str, codigo: int = 400, **extra) -> tuple[int, dict]:
    return codigo, {"erro": msg, **extra}


def handle(metodo: str, caminho: str, corpo: dict) -> tuple[int, dict]:
    rota = caminho.split("?", 1)[0].rstrip("/") or "/"
    if rota.endswith(".py"):
        rota = rota[:-3]

    if metodo == "GET" and rota == "/api/casos":
        return 200, sim_service.listar_casos()

    if metodo == "GET" and rota == "/api/fontes":
        return 200, coletar()

    if metodo == "POST" and rota == "/api/sim":
        try:
            return 200, sim_service.rodar(corpo.get("case", "civil_tjsc"),
                                          corpo.get("params", {}))
        except sim_service.DadosInsuficientes as exc:
            return 409, {"erro": str(exc), "faltando": exc.faltando}
        except Exception as exc:
            return 500, {"erro": str(exc)}

    if metodo == "POST" and rota == "/api/populacao":
        try:
            return 200, populacao.simular(int(corpo.get("n", 1000)),
                                          corpo.get("params") or {},
                                          int(corpo.get("seed", 42)))
        except Exception as exc:
            return 500, {"erro": str(exc)}

    if metodo == "POST" and rota == "/api/datajud":
        try:
            return 200, datajud.processo(corpo.get("numero", ""))
        except Exception as exc:
            return 400, {"erro": str(exc)}

    if metodo == "POST" and rota == "/api/casos/novo":
        return _erro("criação de caso exige o servidor local: o deploy roda "
                     "com sistema de arquivos somente leitura", 501)

    return _erro("rota não encontrada", 404)
