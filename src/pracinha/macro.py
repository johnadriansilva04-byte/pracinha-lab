"""Confronto: o que sobe de cada caso contra os fatos declarados.

Cada caso aprovado sobe a sua B¹ (tese) e a sua B₂ (manifestação institucional).
Aqui esses pares são confrontados com os fatos declarados no topo da pesquisa —
os fatos declarados. O veredito é textual: cobre, cobre em parte ou silencia.
"""

from __future__ import annotations

import re

from .extrair import normalizar

NEGA = re.compile(
    r"\bnao (?:se aplica|se aplicam|compete|ha previsao|ha|existe|"
    r"prev[eê]|cabe|incide|se submete|obedec|observ)|\binexiste\b|"
    r"\bdispensad[oa]s?\b|\bisent[oa]s?\b|\bdesobrigad[oa]s?\b")

_STOP = {"sobre", "entre", "desde", "contra", "depois", "antes", "pelos", "pelas",
         "como", "onde", "ainda", "mesmo", "todos", "todas", "outros", "outras",
         "federal", "estadual", "brasil", "para", "pelo", "pela"}


def termos(texto: str) -> set[str]:
    achados = {t.strip(".") for t in re.findall(r"[a-z0-9.]{4,}", normalizar(texto or ""))}
    return {t for t in achados if t and t not in _STOP}


def confrontar(fatos: list[dict], subidas: list[dict]) -> dict:
    """Devolve o veredito por caso e a síntese por fato principal."""
    casos: dict[str, dict] = {}
    for s in subidas:
        caso = s.get("caso", "?")
        camadas = [(nome, list(s.get(chave) or []))
                   for nome, chave in (("B¹", "B1"), ("B₂", "B2"), ("A", "A"))]
        textos = [t for _, itens in camadas for t in itens]
        base = "+".join(nome for nome, itens in camadas if itens) or "vazio"
        texto = normalizar(" ".join(textos))
        frases = [normalizar(t) for t in textos]
        linhas = []
        cobertos = 0
        for f in fatos:
            t = termos(f.get("titulo", ""))
            if not t:
                continue
            razao = sum(1 for x in t if x in texto) / len(t)
            afastado = any(any(x in fr for x in t) and NEGA.search(fr) for fr in frases)
            enfrentado = razao >= 0.4 and not afastado
            cobertos += 1 if enfrentado else 0
            linhas.append({"fato": f.get("titulo", ""),
                           "cobertura": round(razao, 2),
                           "enfrentado": enfrentado,
                           "afastado": afastado,
                           "faltando": sorted(t - {x for x in t if x in texto})[:6]})
        total = len(linhas)
        if not fatos:
            veredito = "sem pergunta"
        elif any(x["afastado"] for x in linhas):
            veredito = "divergente"
        elif total and cobertos == total:
            veredito = "convergente"
        elif cobertos:
            veredito = "parcial"
        else:
            veredito = "silente"
        casos[caso] = {"veredito": veredito, "cobertos": cobertos,
                       "total": total, "fatos": linhas, "base": base,
                       "B1": (s.get("B1") or [])[:4], "B2": (s.get("B2") or [])[:4]}

    sintese = []
    for f in fatos:
        titulo = f.get("titulo", "")
        enfrentam = [c for c, d in casos.items()
                     if any(x["fato"] == titulo and x["enfrentado"] for x in d["fatos"])]
        afastam = [c for c, d in casos.items()
                   if any(x["fato"] == titulo and x.get("afastado") for x in d["fatos"])]
        sintese.append({"fato": titulo, "casos": sorted(enfrentam),
                        "afastam": sorted(afastam),
                        "n": len(enfrentam), "de": len(casos)})

    contagem = {"convergente": 0, "parcial": 0, "silente": 0, "divergente": 0}
    for d in casos.values():
        if d["veredito"] in contagem:
            contagem[d["veredito"]] += 1
    return {"casos": casos, "sintese": sintese, "contagem": contagem,
            "fechado": bool(casos) and contagem["silente"] == 0
                        and contagem["parcial"] == 0 and contagem["divergente"] == 0}
