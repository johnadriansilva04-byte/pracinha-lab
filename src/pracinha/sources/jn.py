"""Tempo de tramitação — Justiça em Números (DEA), do CNJ.

Enquanto a API pública do Datajud exige chave, o DEA (Dados Estatísticos
Abertos) publica, em arquivo aberto, os indicadores de tempo por tribunal.
É agregado: média do tribunal, não da classe nem da comarca. Serve para o
parâmetro de tempo do motor populacional, com a ressalva escrita ao lado.

Fonte: https://www.cnj.jus.br/pesquisas-judiciarias/justica-em-numeros/
"""

from __future__ import annotations

import csv
import io
import json
import os
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

URL = "https://www.cnj.jus.br/wp-content/uploads/2026/09/17-set-2026.zip"
PAGINA = "https://www.cnj.jus.br/pesquisas-judiciarias/justica-em-numeros/"
EDICAO = "Justiça em Números 2026"
DIR = Path(os.environ.get(
    "PRACINHA_JN", Path(__file__).resolve().parents[3] / "ui" / "dados"))
ZIP = DIR / "jn-dea.zip"
CSV_NOME = "JN_23-Jun-2026.csv"

# chave -> (rótulo, coluna de média, coluna de contagem)
INDICADORES = {
    "baixa": ("até a baixa (todos)", "tpbaixm", "tpbaixp"),
    "baixa_ncrim": ("até a baixa, não criminais", "tpbaixncrimm", "tpbaixncrimp"),
    "sentenca_1g": ("até a sentença, 1º grau", "tpsent1m", "tpsent1p"),
    "sentenca_civel_1g": ("até a sentença, cíveis 1º grau", "tpsentc1m", "tpsentc1p"),
    "decisao": ("até a decisão", "tpdecm", "tpdecp"),
}


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(txt):
    if txt is None:
        return None
    txt = txt.strip()
    if txt in ("", "nd", "n/a"):
        return None
    try:
        return float(txt.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def baixar(forcar: bool = False) -> Path:
    DIR.mkdir(parents=True, exist_ok=True)
    if ZIP.exists() and not forcar and ZIP.stat().st_size > 1_000_000:
        return ZIP
    with urllib.request.urlopen(URL, timeout=180) as r:
        ZIP.write_bytes(r.read())
    return ZIP


def _ler(sigla: str) -> dict:
    with zipfile.ZipFile(baixar()) as z:
        with z.open(CSV_NOME) as fh:
            leitor = csv.DictReader(
                io.TextIOWrapper(fh, encoding="utf-8-sig", errors="ignore"),
                delimiter=";")
            linhas = [l for l in leitor if l.get("sigla") == sigla]
    if not linhas:
        raise LookupError(f"tribunal {sigla} não está no DEA")
    com_dado = [l for l in linhas if _num(l.get("tpbaixm")) is not None]
    return (com_dado or linhas)[-1]


def tempo_tramitacao(sigla: str = "TJSC") -> dict:
    try:
        linha = _ler(sigla)
    except Exception as exc:
        return {"valor": None, "unidade": "dias", "status": "sem_dado",
                "motivo": f"DEA indisponível: {exc}", "fonte": f"CNJ — {EDICAO}",
                "url": PAGINA, "coletado_em": _agora()}

    ind = {}
    for chave, (rotulo, col_m, col_p) in INDICADORES.items():
        valor = _num(linha.get(col_m))
        if valor is not None:
            ind[chave] = {"rotulo": rotulo, "dias": round(valor),
                          "n": _num(linha.get(col_p))}

    baixa = ind.get("baixa")
    if not baixa:
        return {"valor": None, "unidade": "dias", "status": "sem_dado",
                "motivo": "tribunal sem indicador de tempo até a baixa",
                "fonte": f"CNJ — {EDICAO}", "url": PAGINA,
                "coletado_em": _agora()}

    return {
        "valor": baixa["dias"], "unidade": "dias", "status": "ok",
        "tribunal": sigla, "ano": int(linha["ano"]),
        "indicadores": ind,
        "metodo": "tempo médio até a baixa, todos os processos do tribunal",
        "ressalva": "média do tribunal, não da classe nem da comarca",
        "fonte": f"CNJ — {EDICAO} (DEA)", "url": PAGINA, "arquivo": URL,
        "coletado_em": _agora(),
    }


if __name__ == "__main__":
    print(json.dumps(tempo_tramitacao(), ensure_ascii=False, indent=1))
