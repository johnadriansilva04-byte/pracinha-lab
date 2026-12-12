"""Dossiê qualitativo e comparação entre casos.

O método é documental e qualitativo: cada achado é uma citação localizada
(documento, seção, linha, trecho). As contagens são de documentos e de
ocorrências citadas — não há estimativa, amostragem ou inferência estatística.
"""

from __future__ import annotations

from .scanner import PADROES, Esteira


def _citacao(local) -> str:
    onde = f"{local.documento}"
    if local.secao:
        onde += f" §{local.secao}"
    if local.linha:
        onde += f", linha {local.linha}"
    trecho = (local.trecho or "").strip()
    return f"{onde} — “{trecho}”" if trecho else onde


def dossie_markdown(est: Esteira) -> str:
    """Relatório citável do caso, no formato de análise documental."""
    r = est.resumo_final()
    L = [f"# Dossiê qualitativo — caso {est.caso_id}", ""]
    L += [
        "**Método.** Análise documental qualitativa. Cada achado é uma citação",
        "localizada (documento, seção, linha e trecho literal). As contagens",
        "abaixo são de documentos e de ocorrências citadas; não há estimativa,",
        "amostragem nem inferência estatística.",
        "",
        "## 1. Corpus",
        "",
        "| documento | tipo | papel | data | título |",
        "|---|---|---|---|---|",
    ]
    for d in est.docs:
        L.append(f"| {d.id} | {d.tipo or '—'} | {d.papel} | "
                 f"{d.data_documento.strftime('%d/%m/%Y') if d.data_documento else '—'} | "
                 f"{(d.titulo or '').replace('|', '/')} |")

    L += ["", "## 2. Achados com citação", ""]
    if not est.achados:
        L.append("Nenhum achado registrado neste caso.")
    for a in est.achados:
        L.append(f"### {a.id} · {a.codigo} · {PADROES.get(a.padrao, a.padrao)} "
                 f"· severidade {a.severidade}")
        L.append("")
        L.append(f"- **citação:** {_citacao(a.local)}")
        L.append(f"- **diz:** {a.diz}")
        for c in a.confronta:
            L.append(f"- **confronta:** {_citacao(c)}")
        if a.porque:
            L.append(f"- **por quê:** {a.porque}")
        L.append(f"- **situação:** {a.status}")
        L.append("")

    L += ["## 3. Padrões por recorrência", "",
          "| padrão | ocorrências | documentos |", "|---|---|---|"]
    for pad, n in sorted(r["achados_por_padrao"].items(), key=lambda kv: -kv[1]):
        docs = sorted({a.local.documento for a in est.achados if a.padrao == pad})
        L.append(f"| {pad} · {PADROES.get(pad, pad)} | {n} | {', '.join(docs)} |")

    conv = r.get("convergencia", {})
    L += ["", "## 4. Convergência (contagem descritiva)", "",
          f"- documentos com ao menos um achado: "
          f"{conv.get('documentos_com_achado', 0)} de {conv.get('documentos', 0)}",
          f"- padrão dominante: {conv.get('padrao_dominante') or '—'} "
          f"em {conv.get('padrao_dominante_ocorrencias', 0)} de "
          f"{conv.get('achados', 0)} achados citados",
          f"- situação: {r['abertos']} aberto(s) · {r['resolvidos']} resolvido(s) por retificação"]

    if r.get("temas"):
        L += ["", "## 5. Temas do corpus (vocabulário dos próprios documentos)", ""]
        for tema, n in sorted(r["temas"].items(), key=lambda kv: -kv[1]):
            L.append(f"- {tema}: {n} documento(s)")

    abertas = [p for p in est.pendencias if p.status == "aberta"]
    if abertas:
        L += ["", "## 6. Pendências abertas", ""]
        for p in abertas:
            L.append(f"- {p.tipo} (desde {p.documento}): {p.texto}")

    return "\n".join(L) + "\n"


def comparar(esteiras: list[Esteira]) -> dict:
    """Compara casos pela recorrência dos mesmos padrões — só contagem."""
    por_caso: dict[str, dict] = {}
    for est in esteiras:
        r = est.resumo_final()
        por_caso[est.caso_id] = {
            "documentos": r["n_documentos"],
            "achados": r["achados_total"],
            "padroes": r["achados_por_padrao"],
            "temas": r.get("temas", {}),
        }

    ocorrencias: dict[str, dict[str, int]] = {}
    for caso, dados in por_caso.items():
        for pad, n in dados["padroes"].items():
            ocorrencias.setdefault(pad, {})[caso] = n

    recorrentes = sorted(
        ({"padrao": pad, "casos": sorted(v), "ocorrencias": sum(v.values())}
         for pad, v in ocorrencias.items() if len(v) >= 2),
        key=lambda x: (-len(x["casos"]), -x["ocorrencias"]))

    exclusivos = {
        caso: sorted(pad for pad, v in ocorrencias.items() if list(v) == [caso])
        for caso in por_caso
    }

    total = len(por_caso)
    if not total:
        leitura = "Nenhum caso na estante."
    elif recorrentes:
        partes = [f"{PADROES.get(x['padrao'], x['padrao'])} em {len(x['casos'])} de {total} casos"
                  for x in recorrentes]
        leitura = ("O que se repete entre os casos: " + "; ".join(partes) +
                   ". É contagem de ocorrências citadas, não inferência estatística.")
    else:
        leitura = (f"Nenhum padrão se repete entre os {total} casos analisados; "
                   "cada caso tem apenas padrões próprios.")

    return {"casos": por_caso, "recorrentes": recorrentes,
            "exclusivos": exclusivos, "leitura": leitura}
