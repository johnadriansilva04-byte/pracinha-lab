"""Destrinchamento automático de um documento nas quatro posições do método.

O operador não classifica nada: o documento entra inteiro e sai separado no
que ele trata como fato (A), como tese da parte (B¹), como tese institucional
(B₂) e como decisão ou encaminhamento (D). A separação é por marcador de
superfície — verbo, pessoa, fonte citada — e cada item guarda linha e trecho
para conferência.

O auditor não julga a peça: registra o que ela afirma como realidade e mostra
onde a afirmação não tem documento atrás.
"""

from __future__ import annotations

import re
from typing import Optional

from .extrair import normalizar, sentencas

# decisão ou encaminhamento: ato que encerra, determina ou recomenda
_D = re.compile(
    r"\b(decido|decide|julgo|julga|defiro|defere|indefiro|indefere|determino|"
    r"determina|homologo|homologa|condeno|condena|absolvo|absolve|arquivo|"
    r"arquiva|mando|manda|recomenda-se|recomendo|recomenda|deve-se|"
    r"é preciso|faz-se necessário|encaminhe-se|intime-se|cite-se|"
    r"resta indeferido|resta deferido|condenad\w*|absolvid\w*)\b")

# conclusão que declara o resultado (não a tese causal, que fica em B)
_CONCLUSAO = re.compile(r"\b(conclui-se|concluo|conclui|resulta|resta)\b")

# voz institucional: quem responde em nome do órgão
_B2 = re.compile(
    r"\b(informo|informa-se|esclareço|esclarece|não compete|nos termos|"
    r"considerando|resta indeferido|ao requerente|esta unidade|este órgão|"
    r"a instituição|o órgão|a secretaria|a defensoria|o ministério público|"
    r"o juízo|a vara|autonomia funcional|competência)\b")

# tese ou pedido da parte
_B1 = re.compile(
    r"\b(requer|requeiro|requer-se|solicito|solicita|peço|pede|pretendo|"
    r"pretende|entendo|entende|sustento|sustenta|alego|alega|argumenta|"
    r"defendo|defende|a causa foi|a causa é|"
    r"trata-se de|em razão de|por causa de|devido a)\b")

# fato narrado: estado ou acontecimento, com âncora concreta
_A = re.compile(
    r"\b(foi|foram|consta|constam|registra|registram|encontra-se|encontram-se|"
    r"ocorreu|ocorreram|há|existe|existem|relataram|relatou|informou|"
    r"publicado|publicada|lavrado|lavrada|emitido|emitida|expedido|"
    r"protocolado|protocolada|juntado|juntada|nasceu|faleceu|residente)\b")

_FONTE = re.compile(
    r"conforme|segundo\s+(?:o|a|os|as)\s|de acordo com|consta|registro|certid|"
    r"boletim|protocolo|"
    r"publicad|di[áa]rio|n[úu]meros oficiais|dados oficiais|"
    r"revista|laudo|auto|ata|of[íi]cio|processo|inqu[ée]rito|matr[íi]cula|"
    r"documento|anexo|print|e-mail|mensagem")

_CAUSAL = re.compile(
    r"causou|causaram|por causa|em razão|devido a|trata-se de|"
    r"em decorrência|por conta de")

_DATA = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{4}\b|\b\d+[.,]?\d*\b")

_DATA_COMPLETA = re.compile(r"\b\d{1,2} de \w+ de \d{4}\b|\b\d{1,2}/\d{1,2}/\d{4}\b")

_MODAL = re.compile(r"\b(deve|deveria|poderia|talvez|acho|acredito|"
                    r"possivelmente|provavelmente|seria|parece)\b")


def _item(tr, **extra) -> dict:
    base = {"texto": tr.texto, "linha": tr.linha, "secao": tr.secao}
    base.update(extra)
    return base


def destrinchar(texto: str, voz: Optional[str] = None) -> dict:
    """Separa o documento em A, B¹, B₂ e D, sem julgamento de mérito.

    `voz` diz quem fala: "estado" desloca a tese do documento para B₂ (o que a
    instituição afirma é a tese institucional), "cidadao" mantém em B¹.
    """
    saida = {"A": [], "B1": [], "B2": [], "D": []}
    for tr in sentencas(texto):
        t = tr.texto
        if len(t) < 25:
            continue
        n = normalizar(t)
        if _CONCLUSAO.search(n):
            if _CAUSAL.search(n):
                saida["B1"].append(_item(tr, causal=True,
                                         documentado=bool(_FONTE.search(n))))
            else:
                saida["D"].append(_item(tr))
        elif _D.search(n):
            saida["D"].append(_item(tr))
        elif _B2.search(n):
            saida["B2"].append(_item(tr, causal=bool(_CAUSAL.search(n)),
                                     documentado=bool(_FONTE.search(n))))
        elif _B1.search(n):
            saida["B1"].append(_item(tr, causal=bool(_CAUSAL.search(n)),
                                     documentado=bool(_FONTE.search(n))))
        elif _A.search(n) or (_DATA.search(t) and not _MODAL.search(n)):
            saida["A"].append(_item(
                tr, documentado=bool(_DATA.search(t)) and bool(_FONTE.search(n))))
    if voz in ("estado", "relator"):
        saida["B2"] = saida["B2"] + saida["B1"]
        saida["B1"] = []
    elif voz == "cidadao":
        saida["B1"] = saida["B1"] + saida["B2"]
        saida["B2"] = []

    sem_doc = [i for i in saida["A"] if not i["documentado"]]
    causais = [i for i in saida["B1"] if i.get("causal")]
    if saida["A"]:
        idx = next((i for i, item in enumerate(saida["A"])
                    if _DATA_COMPLETA.search(item["texto"])), 0)
        saida["A"][idx]["principal"] = True
    resumo = {
        "principal": saida["A"][0]["texto"] if saida["A"] else None,
        "A": len(saida["A"]),
        "A_documentado": sum(1 for i in saida["A"] if i["documentado"]),
        "A_sem_documento": len(sem_doc),
        "B1": len(saida["B1"]),
        "B1_causal": len(causais),
        "B2": len(saida["B2"]),
        "D": len(saida["D"]),
    }
    resumo["leitura"] = _leitura(resumo)
    return {"A": saida["A"], "B1": saida["B1"], "B2": saida["B2"],
            "D": saida["D"], "resumo": resumo}


def _leitura(r: dict) -> str:
    partes = []
    if r["A"]:
        partes.append(f"{r['A']} fato(s) narrado(s), {r['A_documentado']} com documento citado")
    if r["B1"]:
        partes.append(f"{r['B1']} tese(s) da parte" +
                      (f", {r['B1_causal']} de causalidade" if r["B1_causal"] else ""))
    if r["B2"]:
        partes.append(f"{r['B2']} manifestação(ões) institucional(is)")
    else:
        partes.append("nenhuma tese institucional (B₂ ausente)")
    if r["D"]:
        partes.append(f"{r['D']} decisão(ões)/encaminhamento(s)")
    return "; ".join(partes) + "."
