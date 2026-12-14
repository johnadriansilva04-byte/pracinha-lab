"""Cadeia de impacto: do erro mais grave aos atos que dependem dele."""

from __future__ import annotations

from .scanner import Achado
from .triagem import FATAIS


def _data(doc: dict):
    from .extrair import parse_data
    return parse_data(str(doc.get("data_documento") or "")) if doc.get("data_documento") else None


def cadeia(docs: list[dict], achados: list[Achado]) -> list[dict]:
    por_doc = {d.get("id"): d for d in docs}
    saida = []
    for a in achados:
        if a.padrao not in FATAIS:
            continue
        doc = por_doc.get(a.local.documento) or {}
        data = _data(doc)
        dependentes = []
        for outro in docs:
            if outro.get("id") == a.local.documento:
                continue
            d2 = _data(outro)
            if data and d2 and d2 > data:
                dependentes.append({"id": outro.get("id"),
                                    "titulo": outro.get("titulo", ""),
                                    "data": outro.get("data_documento")})
        saida.append({
            "achado": a.codigo,
            "padrao": a.padrao,
            "documento": a.local.documento,
            "data": doc.get("data_documento"),
            "motivo": a.diz,
            "dependentes": dependentes,
        })
    saida.sort(key=lambda x: (x["data"] or "", x["documento"]))
    return saida


def render_impacto(itens: list[dict]) -> str:
    linhas = ["CADEIA DE IMPACTO — do erro mais grave aos atos dependentes", ""]
    if not itens:
        linhas.append("Nenhum defeito fatal localizado; não há cadeia a marcar.")
        return "\n".join(linhas)
    for i, item in enumerate(itens, 1):
        linhas += [f"{i}. {item['achado']} · {item['documento']} ({item['data'] or 'sem data'})",
                   f"   motivo: {item['motivo']}"]
        if item["dependentes"]:
            linhas.append("   atos posteriores comprometidos:")
            for dep in item["dependentes"]:
                linhas.append(f"   - {dep['id']} ({dep['data'] or 'sem data'}) — {dep['titulo']}")
        else:
            linhas.append("   sem ato posterior identificado no lote.")
        linhas.append("")
    linhas.append("A cadeia é indicação de dependência documental; a conclusão jurídica é humana.")
    return "\n".join(linhas)
