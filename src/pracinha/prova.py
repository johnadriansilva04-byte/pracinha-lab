"""Portão de prova: nenhum achado sai sem ser conferível no texto.

A regra do método é simples — o motor pode errar para menos (não achar tudo),
nunca para mais (afirmar o que o documento não sustenta). Então todo achado
passa por aqui antes de virar achado: se a prova mecânica não fecha, ele vira
"a conferir", com o motivo, e não conta como vício.

Cada conferidor refaz a conta que o detector fez, do zero, com o texto na mão.
Não confia no que o detector disse: reconfere.
"""

from __future__ import annotations

import re

from .extrair import normalizar, parse_data


def _texto_doc(esteira, doc_id: str) -> str:
    atual = getattr(esteira, "_atual", None)
    if atual is not None and atual.id == doc_id:
        return atual.texto or ""
    for d in esteira.docs:
        if d.id == doc_id:
            return d.texto or ""
    return ""


def _doc(esteira, doc_id: str):
    atual = getattr(esteira, "_atual", None)
    if atual is not None and atual.id == doc_id:
        return atual
    return next((d for d in esteira.docs if d.id == doc_id), None)


def _tem_valor(esteira, doc_id: str, valor) -> bool:
    """O valor está no texto ou nos campos estruturados do documento."""
    doc = _doc(esteira, doc_id)
    if doc is None:
        return False
    if _contem(doc.texto or "", str(valor)):
        return True
    if parse_data(str(valor)):
        # data com máscara de OCR ("06 /06 /1972") se confere pelos dígitos
        digitos = re.sub(r"\D", "", str(valor))
        if digitos and digitos in re.sub(r"\D", "", doc.texto or ""):
            return True
        for d in (doc.data_fato, doc.data_documento):
            if d is not None and d.strftime("%d%m%Y") == digitos:
                return True
    return any(_valor_chave(str(r.valor)) == _valor_chave(str(valor))
               for r in doc.registros)


def _contem(texto: str, trecho: str) -> bool:
    alvo = normalizar(trecho or "")[:70].strip()
    if not alvo:
        return False
    return alvo in normalizar(texto or "")


def _linha_existe(texto: str, linha) -> bool:
    if not linha:
        return True
    return 1 <= linha <= max(1, len((texto or "").splitlines()))


def _valor_chave(valor: str) -> str:
    valor = re.sub(r"\s*[/-]\s*[A-Za-z]{2}\s*$", "", (valor or "").strip())
    return re.sub(r"[^0-9a-z]", "", normalizar(valor))


def _tipo(a) -> str:
    tipo = (a.metadados or {}).get("prova_tipo")
    if tipo:
        return tipo
    if a.origem == "declarado":
        return "declarado"
    if (a.metadados or {}).get("valor") is not None:
        return "valor"
    if (a.metadados or {}).get("termos_do_fato"):
        return "ausencia"
    return "citacao"


def _confere_trecho(a, esteira) -> tuple[bool, str]:
    """Prova padrão: o trecho citado está no documento citado, na linha citada."""
    texto = _texto_doc(esteira, a.local.documento)
    if not texto:
        return False, f"documento {a.local.documento} não está no caso"
    if not _linha_existe(texto, a.local.linha):
        return False, f"linha {a.local.linha} não existe em {a.local.documento}"
    if a.local.trecho and not _contem(texto, a.local.trecho):
        return False, "o trecho citado não está no texto do documento"
    return True, ""


def _confere_declarado(a, esteira) -> tuple[bool, str]:
    """O dado vem de campo estruturado do documento, não de citação."""
    atual = getattr(esteira, "_atual", None)
    doc = atual if atual is not None and atual.id == a.local.documento else \
        next((d for d in esteira.docs if d.id == a.local.documento), None)
    if doc is None:
        return False, f"documento {a.local.documento} não está no caso"
    if a.metadados.get("campo") == "data_fato" and doc.data_fato is None:
        return False, "o documento não declara data do fato"
    if a.codigo.startswith("DES") and not (doc.objeto or "").strip():
        return False, "o documento não declara objeto"
    return True, ""


def _confere_ausencia(a, esteira) -> tuple[bool, str]:
    """O vício é silêncio: a prova é o termo do fato NÃO estar no texto."""
    texto = normalizar(_texto_doc(esteira, a.local.documento))
    if not texto:
        return False, f"documento {a.local.documento} não está no caso"
    termos = [t for t in (a.metadados or {}).get("termos_do_fato", []) if t]
    if not termos:
        return False, "sem os termos do fato para conferir o silêncio"
    presentes = sum(1 for t in termos if t in texto)
    if presentes / len(termos) >= 0.4:
        return False, (f"o documento cita {presentes} de {len(termos)} termos do "
                       "fato — não há silêncio")
    return True, ""


def _confere_valor(a, esteira) -> tuple[bool, str]:
    valor = (a.metadados or {}).get("valor")
    anterior = (a.metadados or {}).get("anterior")
    if valor is None or anterior is None:
        return False, "sem os dois valores para comparar"
    if _valor_chave(str(valor)) == _valor_chave(str(anterior)):
        return False, "os dois valores são iguais depois de normalizar"
    if not _tem_valor(esteira, a.local.documento, valor):
        return False, "o valor novo não aparece no documento"
    for c in a.confronta:
        if _doc(esteira, c.documento) is None:
            return False, f"documento de confronto {c.documento} não está no caso"
        if not _tem_valor(esteira, c.documento, anterior):
            return False, f"o valor anterior não aparece em {c.documento}"
    return True, ""


CONFERIDORES_DE_TIPO = {
    "citacao": _confere_trecho,
    "declarado": _confere_declarado,
    "ausencia": _confere_ausencia,
    "valor": _confere_valor,
}


def ctr(a, esteira) -> tuple[bool, str]:
    return _confere_valor(a, esteira)


def cro(a, esteira) -> tuple[bool, str]:
    texto = _texto_doc(esteira, a.local.documento)
    datas_diz = re.findall(r"\b\d{2}/\d{2}/\d{4}\b", a.diz or "")
    if not datas_diz:
        return False, "o achado de cronologia não cita data alguma"
    outros = " ".join(_texto_doc(esteira, c.documento) for c in a.confronta)
    faltando = [d for d in datas_diz
                if d not in texto and d not in outros
                and not _tem_valor(esteira, a.local.documento, d)
                and not any(_tem_valor(esteira, c.documento, d)
                            for c in a.confronta)]
    if faltando:
        return False, f"data citada não está no documento: {faltando[0]}"
    # refaz a comparação que o achado afirma, a partir das datas do documento
    doc = _doc(esteira, a.local.documento)
    if a.codigo == "CRO-01":
        if not (doc.data_fato and doc.data_documento
                and doc.data_fato > doc.data_documento):
            return False, "a data do fato não é posterior à data do documento"
    elif a.codigo in ("CRO-02", "CRO-03"):
        ref = _doc(esteira, (a.metadados or {}).get("ref", ""))
        if ref is None:
            return False, "a peça citada não está no caso"
        if not (ref.data_documento and doc.data_documento
                and ref.data_documento > doc.data_documento):
            return False, "a peça citada não é posterior a este documento"
    return True, ""


def oms06(a, esteira) -> tuple[bool, str]:
    rotulo = (a.diz or "").split(":", 1)[0].strip().lower()
    if not rotulo:
        return False, "sem rótulo da necessidade"
    corpus = getattr(esteira, "_pedidos_b2", "")
    from .vozes import NECESSIDADES
    alvo = next((n for n in NECESSIDADES if n["rotulo"].lower() == rotulo), None)
    if alvo is None:
        return False, f"necessidade desconhecida: {rotulo}"
    if re.search(alvo["pedido"], corpus):
        return False, "o pedido da peça contém a necessidade — não há omissão"
    if not re.search(alvo["relato"], normalizar(a.local.trecho or "")):
        return False, "o trecho citado não registra a necessidade"
    return True, ""


def oms(a, esteira) -> tuple[bool, str]:
    prova = (a.metadados or {}).get("prova")
    if prova:
        texto = _texto_doc(esteira, a.local.documento)
        if re.search(rf"\bdoc[_ ]?0*{re.escape(str(prova).lstrip('doc_0'))}\b",
                     texto, re.I):
            return False, f"o documento cita {prova} — não há omissão"
    return True, ""


def gen(a, esteira) -> tuple[bool, str]:
    if re.search(r"\b\d{2}/\d{2}/\d{4}\b|\b\d{1,2} de \w+ de \d{4}", a.local.trecho or ""):
        return False, "o trecho imputado cita data — não é alegação genérica"
    return True, ""


CONFERIDORES = {"CTR": ctr, "CRO": cro, "OMS-06": oms06, "OMS": oms, "GEN": gen}


def conferir(a, esteira) -> tuple[bool, str]:
    tipo = _tipo(a)
    ok, motivo = CONFERIDORES_DE_TIPO[tipo](a, esteira)
    if not ok:
        return ok, motivo
    conferidor = CONFERIDORES.get(a.codigo) or CONFERIDORES.get(a.padrao)
    if conferidor is None:
        return True, ""
    return conferidor(a, esteira)
