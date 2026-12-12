"""Rascunho de relatório técnico — modelo ABNT simplificado.

Não é peça final: é o esqueleto que o pesquisador revisa. Cada afirmação
vem com o documento e a linha de onde saiu, e a fórmula do método aparece
em cada caso para mostrar como o resultado foi alcançado.
"""

from __future__ import annotations

from datetime import date

from .scanner import Esteira, PADROES, texto_final

_ROTULO_PAPEL = {
    "A": "A — registro primário",
    "B1": "B¹ — tese da parte",
    "B2": "B² — manifestação institucional",
    "B3": "B³ — réplica da parte",
    "B4": "B₄ — nova manifestação institucional",
    "D": "D — decisão",
    "INDEFINIDO": "não classificado",
}


def _cita(local: dict) -> str:
    onde = f"linha {local.get('linha')}" if local.get("linha") else "documento"
    secao = f", §{local['secao']}" if local.get("secao") else ""
    return f"{local.get('documento', '?')}{secao}, {onde}"


def _bloco_formula(formula: dict) -> list[str]:
    linhas = ["```"]
    a = formula.get("A") or []
    linhas.append("A  (fatos extraídos do documento)")
    linhas += [f"   · {t[:150]}" for t in a[:6]] or ["   · (nenhum fato extraído)"]
    for chave, rotulo in (("B1", "B¹ (tese da parte)"), ("B2", "B² (instituição)"),
                          ("B3", "B³"), ("B4", "B₄"), ("D", "D  (decisão)")):
        itens = formula.get(chave) or []
        if not itens:
            continue
        linhas.append(f"{rotulo}")
        linhas += [f"   · {t[:150]}" for t in itens[:4]]
    linhas.append("```")
    if formula.get("delta") is not None:
        linhas.append(f"δ da decisão sobre os fatos A: **{formula['delta']}**")
    return linhas


def rascunho(est: Esteira, pesquisa: dict | None = None,
             autor: str = "PESQUISADOR", orgao: str = "AUTORIDADE DESTINATÁRIA",
             cidade: str = "FLORIANÓPOLIS") -> str:
    """Devolve o rascunho em markdown, no modelo ABNT simplificado."""
    pesquisa = pesquisa or {}
    pergunta = est.tese or pesquisa.get("pergunta") or "(pergunta não declarada)"
    hoje = date.today()
    out: list[str] = []

    # capa
    out += [f"# RELATÓRIO TÉCNICO — RASCUNHO", "",
            f"**{pergunta}**", "",
            f"Destinado a **{orgao}**, como suporte de solicitação de providências.", "",
            f"{cidade} — {hoje.year}", "", "---", ""]

    # resumo
    achados = est.achados
    graves = [a for a in achados if a.severidade == "alta" and a.status == "aberto"]
    out += ["## RESUMO", "",
            f"Este rascunho reúne {len(est.docs)} documento(s) do caso "
            f"`{est.caso_id}` e {len(achados)} achado(s) documental(is), "
            f"{len(graves)} deles grave(s). A pergunta que orientou a leitura "
            f"foi: *{pergunta}*. Cada achado abaixo cita o documento e a linha "
            "de onde foi extraído; o mérito é do pesquisador.", "",
            f"**Palavras-chave:** auditoria documental; método A + B¹/B₂ = D; "
            f"fragilidade probatória; {est.caso_id}.", "", "---", ""]

    # 1 introdução
    out += ["## 1 INTRODUÇÃO", "",
            f"O caso `{est.caso_id}` reúne {len(est.docs)} documento(s). "
            f"Os fatos macro declarados no topo da pesquisa são "
            f"{len(est.fatos_macro)}. A esteira leu cada documento na ordem em "
            "que entrou e aplicou a fórmula do método: os fatos que o documento "
            "declara (A), a tese da parte (B¹), a manifestação da instituição "
            "(B₂) e a decisão (D). O que não fecha aparece como achado.", ""]
    for f in est.fatos_macro:
        out.append(f"- fato macro: **{f.get('titulo', '')}**"
                   + (f" ({f.get('data')})" if f.get("data") else "")
                   + (f" — fonte: {f.get('url') or f.get('fonte')}" if (f.get("url") or f.get("fonte")) else ""))
    out += [""]

    # 2 fórmula por documento
    out += ["## 2 A FÓRMULA EM CADA DOCUMENTO", "",
            "A fórmula abaixo é a montagem do caso, não prosa: o que foi "
            "extraído de cada documento, na ordem da esteira.", ""]
    replay = Esteira(est.caso_id, est.tese)
    replay.fatos_macro = list(est.fatos_macro)
    for i, doc in enumerate(est.docs, 1):
        rel = replay.processar(doc.__class__.from_dict(doc.to_dict()))
        out += [f"### 2.{i} {doc.id} — {doc.titulo or doc.tipo}", "",
                f"Papel: {_ROTULO_PAPEL.get(doc.papel, doc.papel)}"
                + (f" · data: {doc.data_documento:%d/%m/%Y}" if doc.data_documento else ""), ""]
        out += _bloco_formula(rel.formula)
        out += [""]

    # 3 achados
    out += ["## 3 ACHADOS — ONDE O DOCUMENTO NÃO SUSTENTA O QUE DIZ", ""]
    if not achados:
        out += ["Nenhum achado registrado nos documentos analisados.", ""]
    for a in achados:
        out += [f"### {a.id} · {a.codigo} — {PADROES.get(a.padrao, a.padrao)} "
                f"(gravidade {a.severidade})", "",
                f"- documento: {_cita(a.local.to_dict())}",
                f"- trecho: “{a.diz}”",
                f"- por que é fragilidade: {a.porque}", ""]

    # 4 síntese
    por_padrao: dict[str, int] = {}
    for a in achados:
        por_padrao[a.codigo[:3]] = por_padrao.get(a.codigo[:3], 0) + 1
    out += ["## 4 SÍNTESE DA FRAGILIDADE", ""]
    if por_padrao:
        for cod, n in sorted(por_padrao.items(), key=lambda kv: -kv[1]):
            out.append(f"- {PADROES.get(cod, cod)} ({cod}): {n}")
    else:
        out.append("- nenhum padrão registrado")
    out += ["", "Contagem de ocorrências citadas. Não é medida estatística.", ""]

    # 5 o que requerer
    out += ["## 5 O QUE REQUERER", "",
            "Derivado dos achados acima — o pesquisador confere e ajusta:", ""]
    vistos = set()
    for a in achados:
        if a.padrao in vistos:
            continue
        vistos.add(a.padrao)
        pedido = {
            "MAC": "juntar aos autos o documento que enfrente o fato macro, ou "
                   "retificar a peça que o afastou",
            "OMS": "suprir a omissão apontada e trazer o documento que a preenche",
            "CTR": "retificar formalmente o dado contraditório",
            "CRO": "refazer a narrativa a partir do fato, não da assinatura",
            "GEN": "substituir a alegação genérica por fato, data, conduta e prova",
            "DES": "responder ao ponto efetivamente formulado",
            "ARI": "corrigir a conta de datas ou durações",
        }.get(a.padrao, "enfrentar o achado apontado")
        out.append(f"- {pedido} ({a.id}).")
    out += [""]

    # 6 referências
    out += ["## 6 REFERÊNCIAS", ""]
    for f in est.fatos_macro:
        fonte = f.get("fonte") or ""
        url = f.get("url") or ""
        out.append(f"- {f.get('titulo', '')}. {fonte}"
                   + (f". Disponível em: {url}" if url else "") + ".")
    if not est.fatos_macro:
        out.append("- (nenhum fato macro declarado)")
    out += ["", "---", "",
            "Rascunho gerado pelo Pracinha Lab a partir dos documentos do caso. "
            "Não é peça processual: o pesquisador revisa, corrige e assume a "
            "redação final.", ""]
    return "\n".join(out)


def pesquisa_completa(casos: list[Esteira], pesquisa: dict, confronto: dict,
                      cidade: str = "FLORIANÓPOLIS") -> str:
    """Relatório da pesquisa inteira: confronto macro + um rascunho por caso."""
    from datetime import date as _date

    pergunta = pesquisa.get("pergunta") or "(pergunta não declarada)"
    out = ["# RELATÓRIO TÉCNICO — PESQUISA COMPLETA (RASCUNHO)", "",
           f"**{pergunta}**", "",
           f"Casos: {len(casos)} · fatos principais: {len(pesquisa.get('fatos', []))}",
           "", f"{cidade} — {_date.today().year}", "", "---", "",
           "## CONFRONTO MACRO — O QUE SUBIU DA MICRO", ""]
    veredito = {"convergente": "enfrenta o A principal",
                "parcial": "enfrenta em parte",
                "silente": "silencia sobre o A principal",
                "divergente": "cita e afasta o A principal",
                "sem A principal": "sem A principal declarado"}
    for caso, dados in sorted((confronto.get("casos") or {}).items()):
        out.append(f"- **{caso}** — {veredito.get(dados['veredito'], dados['veredito'])} "
                   f"({dados['cobertos']}/{dados['total']} fatos)")
        for f in dados.get("fatos", []):
            marca = "≠" if f.get("afastado") else "✓" if f["enfrentado"] else "✗"
            out.append(f"  - {marca} {f['fato']} (cobertura {f['cobertura']})")
    if not confronto.get("casos"):
        out.append("- nenhum caso aprovado ainda")
    out += ["", "### Síntese por fato principal", ""]
    for s in confronto.get("sintese", []):
        out.append(f"- {s['fato']}: enfrentado por {s['n']} de {s['de']} caso(s)"
                   + (f"; afastado por {', '.join(s['afastam'])}" if s.get("afastam") else ""))
    if not confronto.get("sintese"):
        out.append("- (sem fatos principais declarados)")
    out += ["", "Contagem de cobertura textual. Não é medida estatística.", "",
            "---", "", "# CASOS", ""]
    for est in casos:
        out.append(rascunho(est, pesquisa, cidade=cidade))
        out += ["", "---", ""]
    return "\n".join(out)
