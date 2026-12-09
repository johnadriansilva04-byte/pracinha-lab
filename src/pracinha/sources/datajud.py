"""Tempo de tramitação — API Pública do Datajud/CNJ.

A API exige chave institucional e um recorte de processos (tribunal, classe,
assunto). Sem chave e sem recorte definido, o parâmetro é declarado SEM DADO:
o modelo não inventa tempo de tramitação.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

API = "https://api-publica.datajud.cnj.jus.br"
DOC = "https://datajud-wiki.cnj.jus.br/api-publica/"


def _rec(motivo, status="sem_dado", **extra):
    return {
        "valor": None,
        "unidade": "dias",
        "status": status,
        "motivo": motivo,
        "fonte": "CNJ — Datajud (API Pública)",
        "url": DOC,
        "coletado_em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **extra,
    }


def tempo_tramitacao():
    chave = os.environ.get("DATAJUD_API_KEY")
    tribunal = os.environ.get("DATAJUD_TRIBUNAL")
    if not chave:
        return _rec("Requer chave da API Datajud/CNJ (defina DATAJUD_API_KEY) "
                    "e recorte de processos (tribunal/classe/assunto).")
    if not tribunal:
        return _rec("Chave presente, mas falta o recorte: defina DATAJUD_TRIBUNAL "
                    "(ex.: tjsc) para medir tempo de tramitação.")
    return _rec("Integração com o Datajud ainda não implementada: a consulta precisa "
                "de agregação por classe/assunto e validação do recorte amostral.")
