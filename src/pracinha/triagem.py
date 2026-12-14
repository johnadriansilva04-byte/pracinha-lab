"""Triagem: amostra mata rápido, mas nunca absolve; bundle nunca executa."""

from __future__ import annotations

from dataclasses import dataclass, field

from .scanner import Achado, Documento

FATAIS = {"CRO", "CTR", "DAT", "FUT", "PRA"}


@dataclass
class Triagem:
    doc_id: str
    status: str
    motivo: str
    paginas: int = 1
    paginas_evitadas: int = 0
    bundle: bool = False
    fatais: list[Achado] = field(default_factory=list)
    outros: list[Achado] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"doc_id": self.doc_id, "status": self.status,
                "motivo": self.motivo, "paginas": self.paginas,
                "paginas_evitadas": self.paginas_evitadas,
                "bundle": self.bundle,
                "fatais": [a.to_dict() for a in self.fatais],
                "outros": [a.to_dict() for a in self.outros]}


def fatal(a: Achado) -> bool:
    return a.padrao in FATAIS


def triar(doc: Documento, achados: list[Achado], paginas: int = 1,
          bundle: bool = False) -> Triagem:
    fatais = [a for a in achados if fatal(a)]
    outros = [a for a in achados if not fatal(a)]
    if bundle:
        return Triagem(doc.id, "VIVO",
                       "bundle: dividir por ato antes de executar; a data do conjunto não é a data de cada ato.",
                       paginas, 0, True, [], achados)
    if fatais:
        return Triagem(doc.id, "MINADO", fatais[0].diz, paginas, paginas,
                       False, fatais, outros)
    if outros:
        return Triagem(doc.id, "VIVO",
                       f"{len(outros)} achado(s) não fatal(is); entra na fila de leitura.",
                       paginas, 0, False, [], outros)
    return Triagem(doc.id, "LIMPO", "nada flagrado pela bateria; leitura opcional.",
                   paginas, 0, False, [], [])


def amostra_paginas(total: int, por_regiao: int = 2) -> list[int]:
    if total <= por_regiao * 3:
        return list(range(1, total + 1))
    primeiro = list(range(1, por_regiao + 1))
    ultimo = list(range(total - por_regiao + 1, total + 1))
    meio = total // 2
    centro = list(range(max(por_regiao + 1, meio - por_regiao // 2),
                        min(total - por_regiao, meio + por_regiao // 2) + 1))
    return sorted(set(primeiro + centro + ultimo))


def render_mapa(triagens: list[Triagem], fonte: str = "") -> str:
    minados = [t for t in triagens if t.status == "MINADO"]
    vivos = [t for t in triagens if t.status == "VIVO"]
    limpos = [t for t in triagens if t.status == "LIMPO"]
    evitadas = sum(t.paginas_evitadas for t in minados)
    linhas = [
        f"MAPA DO BATEDOR — {fonte}" if fonte else "MAPA DO BATEDOR",
        "",
        "ATENÇÃO: conferir as datas atentamente.",
        "",
        "MAPA",
        f"Terreno minado: {len(minados)} documento(s) — {evitadas} página(s) de leitura humana evitada(s)",
        f"Terreno a explorar: {len(vivos)} documento(s) — entram na fila de leitura",
        f"Terreno seguro: {len(limpos)} documento(s) — nada flagrado",
        "",
        "LEGENDA: MINADO = documento morto, não entra na leitura humana;",
        "A EXPLORAR = documento vivo, entra na fila; SEGURO = nada flagrado.",
        "",
    ]
    for t in triagens:
        rotulo = {"MINADO": "MINADO", "VIVO": "A EXPLORAR",
                  "LIMPO": "SEGURO"}.get(t.status, t.status)
        if t.bundle:
            rotulo = "BUNDLE — A EXPLORAR"
        linhas += ["=" * 68, f"DOCUMENTO: {t.doc_id}",
                   f"STATUS: {t.status} ({rotulo})",
                   f"MOTIVO: {t.motivo}",
                   f"PÁGINAS: {t.paginas}",
                   f"LEITURA HUMANA EVITADA: {t.paginas_evitadas} página(s)"]
        if t.bundle:
            linhas.append("NOTA: PDF reúne múltiplos atos; dividir por ato antes de executar.")
        for a in t.fatais:
            linhas.append(f"- {a.codigo} (p. {a.local.linha or '?'}): {a.diz}")
        for a in t.outros:
            linhas.append(f"- {a.codigo} (p. {a.local.linha or '?'}): {a.diz}")
        linhas.append("")
    return "\n".join(linhas)
