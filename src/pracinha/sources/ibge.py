"""Coleta de parâmetros populacionais no IBGE (API de Agregados v3 / Sidra).

Nenhum número é digitado à mão: cada valor vem de uma tabela identificada,
com período de referência, variável e URL de origem. Valores ausentes na API
viram `status="sem_dado"` — nunca um chute.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = "https://servicodados.ibge.gov.br/api/v3/agregados"
TIMEOUT = 45
UA = "pracinha-lab/0.1 (+https://github.com/johnadriansilva04-byte/pracinha-lab)"


class FonteIndisponivel(RuntimeError):
    """A API do IBGE não respondeu ou devolveu payload inválido."""


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _buscar(agregado, variavel, periodo, localidade, classificacao=None):
    url = (f"{BASE}/{agregado}/periodos/{periodo}/variaveis/{variavel}"
           f"?localidades={urllib.parse.quote(localidade, safe='[]')}")
    if classificacao:
        url += f"&classificacao={urllib.parse.quote(classificacao, safe='[]')}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            payload = json.load(r)
    except Exception as exc:  # rede, HTTP, JSON
        raise FonteIndisponivel(f"IBGE agregado {agregado}: {exc}") from exc

    linhas = []
    for var in payload:
        for resultado in var.get("resultados", []):
            categorias = {c["nome"]: " / ".join(c["categoria"].values())
                          for c in resultado.get("classificacoes", [])}
            for serie in resultado.get("series", []):
                linhas.append({
                    "localidade": serie["localidade"]["nome"],
                    "categorias": categorias,
                    "valor": serie["serie"].get(str(periodo)),
                })
    return linhas


def _num(valor):
    if valor in (None, "", "..", "-", "X", "..."):
        return None
    try:
        return float(valor)
    except ValueError:
        return None


def _rec(valor, unidade, fonte, tabela, variavel, periodo):
    return {
        "valor": valor,
        "unidade": unidade,
        "status": "ok" if valor is not None else "sem_dado",
        "fonte": fonte,
        "tabela": str(tabela),
        "variavel": str(variavel),
        "periodo": str(periodo),
        "url": f"https://sidra.ibge.gov.br/tabela/{tabela}",
        "coletado_em": _agora(),
    }


def _sem_dado(motivo, fonte="", url=""):
    return {"valor": None, "unidade": None, "status": "sem_dado",
            "motivo": motivo, "fonte": fonte, "url": url, "coletado_em": _agora()}


def _filtrar(linhas, categoria=None, valor_categoria=None, localidade=None):
    for linha in linhas:
        if localidade and linha["localidade"] != localidade:
            continue
        if categoria and linha["categorias"].get(categoria) != valor_categoria:
            continue
        return _num(linha["valor"])
    return None


# ------------------------------------------------------------------ Censo 2022

def populacao_total():
    """População residente, Censo 2022 (tabela 4714, variável 93)."""
    valor = _filtrar(_buscar(4714, 93, 2022, "N1[all]"), localidade="Brasil")
    return _rec(valor, "pessoas", "IBGE — Censo Demográfico 2022, população residente",
                4714, 93, 2022)


def populacao_por_regiao():
    linhas = _buscar(4714, 93, 2022, "N2[all]")
    valor = {l["localidade"]: _num(l["valor"]) for l in linhas}
    return _rec(valor, "pessoas", "IBGE — Censo Demográfico 2022, população por Grande Região",
                4714, 93, 2022)


def pcd_censo():
    """Pessoas com deficiência — Censo 2022 (tabela 10130, variável 11852)."""
    valor = _filtrar(_buscar(10130, 11852, 2022, "N1[all]", "839[all]"),
                     categoria="Existência de deficiência",
                     valor_categoria="Pessoa com deficiência", localidade="Brasil")
    return _rec(valor, "pessoas", "IBGE — Censo Demográfico 2022, pessoas com deficiência",
                10130, 11852, 2022)


def pcd_censo_pct():
    """Percentual de PCD no total de pessoas de 2+ anos — Censo 2022 (tabela 10128)."""
    valor = _filtrar(_buscar(10128, 13403, 2022, "N1[all]", "1506[all]"),
                     categoria="Quantidade de dificuldades funcionais",
                     valor_categoria="Total", localidade="Brasil")
    return _rec(valor, "%", "IBGE — Censo Demográfico 2022, percentual de pessoas com deficiência",
                10128, 13403, 2022)


def pcd_por_idade():
    """Prevalência de deficiência por grupo de idade — Censo 2022 (tabela 10125)."""
    linhas = _buscar(10125, 13403, 2022, "N1[all]", "58[all]")
    valor = {l["categorias"].get("Grupo de idade"): _num(l["valor"])
             for l in linhas if l["localidade"] == "Brasil"}
    return _rec(valor, "%", "IBGE — Censo Demográfico 2022, prevalência por grupo de idade",
                10125, 13403, 2022)


# ------------------------------------------------------- PNAD Contínua 2022

def pcd_pnadc():
    """PCD e população de 2+ anos — PNAD Contínua 2022 (tabela 9299, em mil pessoas)."""
    linhas = _buscar(9299, 11852, 2022, "N1[all]", "839[all]")
    total = _filtrar(linhas, categoria="Existência de deficiência",
                     valor_categoria="Total", localidade="Brasil")
    pcd = _filtrar(linhas, categoria="Existência de deficiência",
                   valor_categoria="Pessoa com deficiência", localidade="Brasil")
    rec = _rec(pcd, "mil pessoas", "IBGE — PNAD Contínua 2022, pessoas com deficiência",
               9299, 11852, 2022)
    rec["populacao_2mais_mil"] = total
    rec["percentual"] = round(100 * pcd / total, 2) if pcd and total else None
    return rec


def pcd_por_regiao():
    """Prevalência de deficiência por Grande Região — PNAD Contínua 2022 (tabela 9299)."""
    linhas = _buscar(9299, 11852, 2022, "N2[all]", "839[all]")
    total, pcd = {}, {}
    for linha in linhas:
        categoria = linha["categorias"].get("Existência de deficiência")
        if categoria == "Total":
            total[linha["localidade"]] = _num(linha["valor"])
        elif categoria == "Pessoa com deficiência":
            pcd[linha["localidade"]] = _num(linha["valor"])
    valor = {reg: round(100 * pcd[reg] / total[reg], 2)
             for reg in total if total.get(reg) and pcd.get(reg) is not None}
    return _rec(valor, "%", "IBGE — PNAD Contínua 2022, prevalência por Grande Região",
                9299, 11852, 2022)


def renda_por_deficiencia():
    """Rendimento médio mensal real — PNAD Contínua 2022 (tabela 9374, variável 5933)."""
    linhas = _buscar(9374, 5933, 2022, "N1[all]", "839[all]")
    com = _filtrar(linhas, categoria="Existência de deficiência",
                   valor_categoria="Pessoa com deficiência", localidade="Brasil")
    sem = _filtrar(linhas, categoria="Existência de deficiência",
                   valor_categoria="Pessoa sem deficiência", localidade="Brasil")
    rec = _rec(com, "R$/mês", "IBGE — PNAD Contínua 2022, rendimento médio mensal real",
               9374, 5933, 2022)
    rec["sem_deficiencia"] = sem
    rec["razao"] = round(com / sem, 3) if com and sem else None
    return rec
