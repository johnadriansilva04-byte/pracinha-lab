"""Camada de fontes reais do Pracinha Lab.

Regra da casa: todo parâmetro exibido pelo laboratório carrega origem,
período de referência e URL. O que não existe vira `SEM DADO` — nunca um
número escolhido no slider.

Uso:
    from pracinha.sources import coletar, populacao_sintetica
    fontes = coletar()                 # lê o snapshot auditável (rápido)
    fontes = coletar(forcar=True)      # refaz a coleta no IBGE e regrava
"""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from . import datajud, ibge, jn

SNAPSHOT = Path(os.environ.get(
    "PRACINHA_FONTES",
    Path(__file__).resolve().parents[3] / "ui" / "dados" / "fontes.json",
))

NOTA_186 = ("18,6 é o número de PESSOAS (milhões), não de percentual: "
            "PNAD Contínua 2022 estima 18,6 milhões de PCD (8,9% de 2+ anos). "
            "O Censo 2022, com outro critério, estima 14,4 milhões (7,3%).")


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sem_dado(motivo, fonte=""):
    return {"valor": None, "unidade": None, "status": "sem_dado",
            "motivo": motivo, "fonte": fonte, "coletado_em": _agora()}


# ------------------------------------------------------------------ coleta

def _coletar_ibge() -> dict:
    def seguro(fn):
        try:
            return fn()
        except ibge.FonteIndisponivel as exc:
            return _sem_dado(str(exc), "IBGE — API de Agregados v3")

    return {
        "populacao": {
            "total": seguro(ibge.populacao_total),
            "por_regiao": seguro(ibge.populacao_por_regiao),
        },
        "pcd": {
            "censo_pct": seguro(ibge.pcd_censo_pct),
            "censo_pessoas": seguro(ibge.pcd_censo),
            "pnadc": seguro(ibge.pcd_pnadc),
            "por_idade_censo": seguro(ibge.pcd_por_idade),
            "por_regiao_pnadc": seguro(ibge.pcd_por_regiao),
            "nota": NOTA_186,
        },
        "renda": seguro(ibge.renda_por_deficiencia),
    }


def _montar(fontes: dict) -> dict:
    fontes["gerado_em"] = _agora()
    fontes["metodo"] = ("Coleta automática na API de Agregados v3 do IBGE; "
                        "snapshot gravado para reprodução e auditoria.")
    fontes["tramitacao"] = datajud.tempo_tramitacao()
    fontes["tempo_jn"] = jn.tempo_tramitacao()
    fontes["omissao"] = _sem_dado(
        "Sem fonte oficial: medir na amostra documental de processos "
        "(Datajud + dossiês) antes de qualquer afirmação.",
        "Amostra documental")
    fontes["ui"] = _linhas_ui(fontes)
    return fontes


def _fmt_int(valor) -> str:
    return f"{int(round(valor)):,}".replace(",", ".") if valor is not None else "—"


def _fmt_dec(valor, casas=2) -> str:
    if valor is None:
        return "—"
    texto = f"{valor:.{casas}f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def _valor(rec):
    return rec.get("valor") if rec.get("status") == "ok" else None


def _linhas_ui(fontes: dict) -> list[dict]:
    pop = _valor(fontes["populacao"]["total"])
    pcd_censo = _valor(fontes["pcd"]["censo_pct"])
    pcd_censo_n = _valor(fontes["pcd"]["censo_pessoas"])
    pnadc = fontes["pcd"]["pnadc"]
    pnadc_pct = pnadc.get("percentual") if pnadc.get("status") == "ok" else None
    pnadc_n = pnadc.get("valor") if pnadc.get("status") == "ok" else None
    renda = fontes["renda"]
    idade = fontes["pcd"]["por_idade_censo"]
    regiao = fontes["pcd"]["por_regiao_pnadc"]

    linhas = [
        {
            "id": "populacao", "rotulo": "População residente",
            "valor": _fmt_int(pop), "unidade": "pessoas",
            "detalhe": "Brasil · Censo 2022",
            "fonte": fontes["populacao"]["total"].get("fonte", ""),
            "url": fontes["populacao"]["total"].get("url", ""),
            "status": fontes["populacao"]["total"].get("status", "sem_dado"),
        },
        {
            "id": "pcd_censo", "rotulo": "Pessoas com deficiência (Censo 2022)",
            "valor": f"{_fmt_dec(pcd_censo)}%" if pcd_censo is not None else "SEM DADO",
            "unidade": "%", "detalhe": f"{_fmt_int(pcd_censo_n)} pessoas de 2+ anos",
            "fonte": "IBGE · Censo 2022 · tabelas 10128/10130",
            "url": "https://sidra.ibge.gov.br/tabela/10128",
            "status": "ok" if pcd_censo is not None else "sem_dado",
        },
        {
            "id": "pcd_pnadc", "rotulo": "Pessoas com deficiência (PNAD Contínua 2022)",
            "valor": f"{_fmt_dec(pnadc_pct)}%" if pnadc_pct is not None else "SEM DADO",
            "unidade": "%",
            "detalhe": f"{_fmt_dec((pnadc_n or 0) / 1000, 2)} milhões de pessoas",
            "fonte": "IBGE · PNAD Contínua 2022 · tabela 9299",
            "url": "https://sidra.ibge.gov.br/tabela/9299",
            "status": "ok" if pnadc_pct is not None else "sem_dado",
            "nota": NOTA_186,
        },
    ]

    if renda.get("status") == "ok" and renda.get("valor") is not None:
        linhas.append({
            "id": "renda", "rotulo": "Renda média mensal real",
            "valor": f"R$ {_fmt_int(renda['valor'])}",
            "unidade": "R$/mês",
            "detalhe": f"sem deficiência: R$ {_fmt_int(renda.get('sem_deficiencia'))}"
                       f" · razão {_fmt_dec(renda.get('razao'))}",
            "fonte": "IBGE · PNAD Contínua 2022 · tabela 9374",
            "url": "https://sidra.ibge.gov.br/tabela/9374",
            "status": "ok",
        })
    else:
        linhas.append({"id": "renda", "rotulo": "Renda média mensal real",
                       "valor": "SEM DADO", "unidade": None,
                       "detalhe": renda.get("motivo", ""),
                       "fonte": renda.get("fonte", ""), "status": "sem_dado"})

    if idade.get("status") == "ok" and isinstance(idade.get("valor"), dict):
        v = idade["valor"]
        linhas.append({
            "id": "idade", "rotulo": "Prevalência por idade",
            "valor": (f"{_fmt_dec(v.get('2 a 14 anos'))}% · "
                      f"{_fmt_dec(v.get('15 a 59 anos'))}% · "
                      f"{_fmt_dec(v.get('60 anos ou mais'))}%"),
            "unidade": "%", "detalhe": "2–14 · 15–59 · 60+ anos",
            "fonte": "IBGE · Censo 2022 · tabela 10125",
            "url": "https://sidra.ibge.gov.br/tabela/10125",
            "status": "ok",
        })
    else:
        linhas.append({"id": "idade", "rotulo": "Prevalência por idade",
                       "valor": "SEM DADO", "unidade": None,
                       "detalhe": idade.get("motivo", ""),
                       "fonte": idade.get("fonte", ""), "status": "sem_dado"})

    if regiao.get("status") == "ok" and isinstance(regiao.get("valor"), dict):
        v = regiao["valor"]
        ordem = [("Norte", "N"), ("Nordeste", "NE"), ("Sudeste", "SE"),
                 ("Sul", "S"), ("Centro-Oeste", "CO")]
        texto = " · ".join(f"{sigla} {_fmt_dec(v[nome], 1)}%"
                           for nome, sigla in ordem if nome in v)
        linhas.append({"id": "regiao", "rotulo": "Prevalência por região",
                       "valor": texto, "unidade": "%",
                       "detalhe": "Grandes Regiões · PNAD Contínua 2022",
                       "fonte": "IBGE · PNAD Contínua 2022 · tabela 9299",
                       "url": "https://sidra.ibge.gov.br/tabela/9299",
                       "status": "ok"})
    else:
        linhas.append({"id": "regiao", "rotulo": "Prevalência por região",
                       "valor": "SEM DADO", "unidade": None,
                       "detalhe": regiao.get("motivo", ""),
                       "fonte": regiao.get("fonte", ""), "status": "sem_dado"})

    tram = fontes["tramitacao"]
    linhas.append({"id": "tramitacao", "rotulo": "Tempo de tramitação",
                   "valor": "SEM DADO" if tram.get("status") != "ok" else tram["valor"],
                   "unidade": tram.get("unidade"), "detalhe": tram.get("motivo", ""),
                   "fonte": tram.get("fonte", ""), "url": tram.get("url", ""),
                   "status": tram.get("status", "sem_dado")})

    tj = fontes["tempo_jn"]
    if tj.get("status") == "ok":
        ind = tj["indicadores"]
        partes = [f"{v['dias']} dias {v['rotulo']}"
                  for k, v in ind.items() if k != "baixa"]
        linhas.append({
            "id": "tempo_jn", "rotulo": "Tempo até a baixa (média do tribunal)",
            "valor": f"{tj['valor']} dias", "unidade": "dias",
            "detalhe": " · ".join(partes) + f" · TJSC {tj['ano']} · " + tj["ressalva"],
            "fonte": tj["fonte"], "url": tj["url"], "status": "ok",
        })
    else:
        linhas.append({"id": "tempo_jn", "rotulo": "Tempo até a baixa (média do tribunal)",
                       "valor": "SEM DADO", "unidade": None,
                       "detalhe": tj.get("motivo", ""), "fonte": tj.get("fonte", ""),
                       "status": "sem_dado"})

    omi = fontes["omissao"]
    linhas.append({"id": "omissao", "rotulo": "Taxa de omissão / indeferimento",
                   "valor": "SEM DADO" if omi.get("status") != "ok" else omi["valor"],
                   "unidade": omi.get("unidade"), "detalhe": omi.get("motivo", ""),
                   "fonte": omi.get("fonte", ""), "status": omi.get("status", "sem_dado")})

    return linhas


# ------------------------------------------------------------------ API

def atualizar(caminho: Path | None = None) -> dict:
    """Refaz a coleta no IBGE e regrava o snapshot."""
    caminho = Path(caminho or SNAPSHOT)
    fontes = _montar(_coletar_ibge())
    fontes["origem"] = "coleta"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(fontes, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    return fontes


def coletar(forcar: bool = False, caminho: Path | None = None) -> dict:
    """Retorna o snapshot auditável; com `forcar=True`, refaz a coleta."""
    caminho = Path(caminho or SNAPSHOT)
    if forcar:
        return atualizar(caminho)
    if caminho.exists():
        fontes = json.loads(caminho.read_text("utf-8"))
        fontes["origem"] = "snapshot"
        return fontes
    return atualizar(caminho)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de confiança 95% para proporção (Wilson)."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    margem = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centro - margem), min(1.0, centro + margem))


def populacao_sintetica(n: int, base: str = "censo") -> dict:
    """Quantos PCD uma população sintética de `n` pessoas deve ter.

    A proporção vem do IBGE; o intervalo é binomial (Wilson 95%).
    """
    fontes = coletar()
    if base == "pnadc":
        rec = fontes["pcd"]["pnadc"]
        p = (rec.get("percentual") or 0) / 100 if rec.get("status") == "ok" else None
        rotulo = "PNAD Contínua 2022"
    else:
        rec = fontes["pcd"]["censo_pct"]
        p = (rec.get("valor") or 0) / 100 if rec.get("status") == "ok" else None
        rotulo = "Censo 2022"
    if not p:
        return {"n": n, "base": rotulo, "status": "sem_dado",
                "motivo": "prevalência de PCD indisponível"}
    esperado = round(n * p)
    lo, hi = wilson(esperado, n)
    return {"n": n, "base": rotulo, "p": p, "esperado": esperado,
            "ic95": [round(lo * n), round(hi * n)], "status": "ok"}


def resumo_texto(fontes: dict | None = None) -> str:
    fontes = fontes or coletar()
    linhas = [f"FONTES — {fontes.get('gerado_em', '')} ({fontes.get('origem', '')})"]
    for r in fontes["ui"]:
        marca = "OK " if r["status"] == "ok" else "SEM DADO"
        linhas.append(f"[{marca:8}] {r['rotulo']}: {r['valor']}"
                      f" — {r.get('detalhe', '')} ({r.get('fonte', '')})")
    return "\n".join(linhas)
