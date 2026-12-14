"""Split por fase e por ato.

Processo/bundle nunca é documento único: os marcos processuais viram fases
e cada ato dentro da fase vira um documento com a sua própria data.
Documento pequeno (sem marcos) é fase única.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from . import datas as datas_mod

_RE_ATO = re.compile(r"(?m)(?=^\[\d+\.\d+\])")
_RE_PAG = re.compile(r"^---\s*pag\s+(\d+)", re.I | re.M)

_FASES = (
    ("autuação", ("autuacao", "autuação", "distribuicao", "distribuição", "capa")),
    ("proposta", ("proposta", "anpp", "acordo de não persecução", "acordo de nao persecucao",
                  "requerimento", "readequacao", "readequação")),
    ("homologação", ("homologacao", "homologação", "homologado", "homologada")),
    ("cumprimento", ("cumprimento", "execucao", "execução", "relatorio", "relatório",
                     "relatórios", "relatorios")),
    ("rescisão", ("rescisao", "rescisão", "descumprimento", "revogacao", "revogação")),
    ("decisão", ("decisao", "decisão", "sentenca", "sentença", "despacho", "decisões", "decisoes")),
    ("recurso", ("recurso", "apelacao", "apelação", "agravo", "embargos")),
)


@dataclass
class Ato:
    id: str
    titulo: str
    texto: str
    fase: str = "única"
    data: date | None = None
    paginas: int = 1
    bundle: bool = False
    ordem: int = 0
    metadados: dict | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "titulo": self.titulo, "fase": self.fase,
                "data": self.data.isoformat() if self.data else None,
                "paginas": self.paginas, "bundle": self.bundle,
                "ordem": self.ordem, "metadados": self.metadados or {}}


def _slug(valor: str) -> str:
    limpo = "".join(c for c in valor.lower() if c.isalnum() or c in "_-")
    return limpo or "documento"


def _paginas(texto: str) -> int:
    marcas = list(_RE_PAG.finditer(texto))
    return len(marcas) if marcas else 1


def _fase(texto: str) -> str:
    low = texto.lower()
    for nome, chaves in _FASES:
        if any(k in low for k in chaves):
            return nome
    return "única"


def _titulo(texto: str, fallback: str) -> str:
    for linha in texto.splitlines():
        s = linha.strip()
        if not s or _RE_PAG.match(s):
            continue
        if len(s) > 4 and not s.startswith("---"):
            return s[:120]
    return fallback


def dividir(nome: str, texto: str, paginas: int | None = None) -> list[Ato]:
    texto = (texto or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    total_paginas = paginas or _paginas(texto)
    base = _slug(nome)
    blocos = [b.strip() for b in _RE_ATO.split(texto) if b.strip()]
    if len(blocos) < 2:
        blocos = [texto] if texto else []
    bundle = total_paginas > 30 and len(blocos) <= 1
    atos: list[Ato] = []
    for i, bloco in enumerate(blocos, 1):
        pag = _paginas(bloco) if len(blocos) > 1 else total_paginas
        ato = Ato(
            id=f"{base}#ato{i:02d}" if len(blocos) > 1 else base,
            titulo=_titulo(bloco, nome),
            texto=bloco,
            fase=_fase(bloco),
            data=datas_mod.data_ato(bloco),
            paginas=max(1, pag),
            bundle=bundle,
            ordem=i,
            metadados={"origem": nome, "total_paginas": total_paginas,
                       "blocos": len(blocos)},
        )
        atos.append(ato)
    return atos
