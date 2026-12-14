"""16 detectores matemáticos da esteira.

Cada detector devolve Achado com proveniência (documento, seção, linha,
trecho) e a regra aplicada. Não estima, não infere: só compara o que está
escrito com o que a aritmética/documento permite.
"""

from __future__ import annotations

import re
from datetime import date

from . import datas as datas_mod
from .extrair import normalizar, parse_data, secoes, sentencas
from .scanner import Achado, Documento, Local, PADROES

PADROES.update({
    "CNJ": "número de processo inválido",
    "CPF": "CPF inválido",
    "CNP": "CNPJ inválido",
    "SOM": "soma/valor incompatível",
    "PER": "percentual incompatível",
    "PRA": "prazo vencido",
    "IDA": "idade incompatível",
    "DAT": "data inválida",
    "FUT": "data futura",
    "MUL": "múltiplos processos",
    "TEM": "tempo alegado incompatível",
})

_RE_CNJ = re.compile(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")
_RE_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_RE_CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_RE_MONEY = re.compile(r"R\$\s*\d[\d\.]*(?:,\d{2})?")
_RE_PERCENT = re.compile(r"\b(\d{1,3}(?:[.,]\d+)?)\s*%")
_RE_DATA = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_RE_IDADE = re.compile(r"\b(\d{1,3})\s*anos?\b", re.I)
_RE_PRAZO = re.compile(r"prazo\s+de\s+(\d{1,3})\s+dias?", re.I)
_RE_GRANT = re.compile(r"\b(defiro|deferido|concedo|concedido|provido)\b", re.I)
_RE_DENY = re.compile(r"\b(indefiro|indeferido|nego|negado|improvido)\b", re.I)
_RE_TEMPO = re.compile(r"(\d{1,3})\s*meses?", re.I)


def _digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor)


def _cnj_dv(numero: str) -> int | None:
    d = _digitos(numero)
    if len(d) != 20:
        return None
    base = d[:7] + d[9:]
    return 98 - ((int(base) * 100) % 97)


def _cpf_ok(cpf: str) -> bool:
    d = _digitos(cpf)
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for i in (9, 10):
        soma = sum(int(d[j]) * ((i + 1) - j) for j in range(i))
        dv = (soma * 10) % 11
        dv = 0 if dv == 10 else dv
        if dv != int(d[i]):
            return False
    return True


def _cnpj_ok(cnpj: str) -> bool:
    d = _digitos(cnpj)
    if len(d) != 14 or len(set(d)) == 1:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, pos in ((pesos1, 12), (pesos2, 13)):
        soma = sum(int(d[i]) * pesos[i] for i in range(pos))
        dv = soma % 11
        dv = 0 if dv < 2 else 11 - dv
        if dv != int(d[pos]):
            return False
    return True


def _money(valor: str) -> float:
    v = valor.replace("R$", "").strip().replace(".", "").replace(",", ".")
    try:
        return float(v)
    except ValueError:
        return 0.0


def _brl(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def _local(doc: Documento, trecho: str) -> Local:
    trecho = " ".join((trecho or "").split())[:180]
    idx = doc.texto.find(trecho[:50]) if trecho else -1
    linha = doc.texto[:idx].count("\n") + 1 if idx >= 0 else None
    secao = ""
    if idx >= 0 and linha:
        for l, s, _, _ in secoes(doc.texto):
            if l <= linha:
                secao = s
    return Local(doc.id, secao, linha, trecho)


def _achado(doc: Documento, padrao: str, sev: str, trecho: str, diz: str,
            porque: str, detector: str, contador: dict,
            metadados: dict | None = None) -> Achado:
    contador[padrao] = contador.get(padrao, 0) + 1
    return Achado(
        n=0,
        codigo=f"{padrao}-{contador[padrao]:02d}",
        padrao=padrao,
        severidade=sev,
        local=_local(doc, trecho),
        diz=diz,
        porque=porque,
        metadados={"detector": detector, **(metadados or {})},
    )


def _is_decision(doc: Documento) -> bool:
    blob = (doc.id + " " + doc.titulo + " " + doc.texto[:400]).lower()
    return any(k in blob for k in ("decis", "senten", "despacho", "manifesta"))


def detectar(doc: Documento, referencia: date | None = None) -> list[Achado]:
    ref = referencia or date.today()
    texto = doc.texto or ""
    low = texto.lower()
    contador: dict[str, int] = {}
    out: list[Achado] = []

    # 1-3. dígitos verificadores
    for m in _RE_CNJ.finditer(texto):
        dv = _cnj_dv(m.group(0))
        atual = int(_digitos(m.group(0))[7:9])
        if dv is not None and dv != atual:
            out.append(_achado(doc, "CNJ", "alta", m.group(0),
                               f"Número CNJ com dígito verificador inválido: {m.group(0)}",
                               f"Dígito esperado {dv:02d}, encontrado {atual:02d}.",
                               "cnj_dv", contador))
    for m in _RE_CPF.finditer(texto):
        if not _cpf_ok(m.group(0)):
            out.append(_achado(doc, "CPF", "alta", m.group(0),
                               "CPF com dígito verificador inválido.",
                               "A soma de verificação não fecha; o número não identifica a pessoa.",
                               "cpf_dv", contador))
    for m in _RE_CNPJ.finditer(texto):
        if not _cnpj_ok(m.group(0)):
            out.append(_achado(doc, "CNP", "alta", m.group(0),
                               "CNPJ com dígito verificador inválido.",
                               "A soma de verificação não fecha; o número não identifica o órgão.",
                               "cnpj_dv", contador))

    # 4. datas futuras
    for item in datas_mod.extrair_com_papel(texto):
        if item.data > ref:
            out.append(_achado(doc, "FUT", "alta", item.trecho,
                               f"Data futura: {item.data.isoformat()} (referência {ref.isoformat()}).",
                               "A data é posterior à data de referência; conferir se é erro de digitação ou documento produzido depois do fato.",
                               "data_futura", contador, {"papel_data": item.papel}))

    # 5. datas inválidas
    for m in _RE_DATA.finditer(texto):
        d = parse_data(m.group(0))
        if d is None:
            out.append(_achado(doc, "DAT", "alta", m.group(0),
                               f"Data inválida: {m.group(0)}.",
                               "O calendário não tem essa data; o documento não pode ser lido como registro válido.",
                               "data_invalida", contador))

    # 6. soma de valores
    valores = [(m.group(0), _money(m.group(0))) for m in _RE_MONEY.finditer(texto)]
    if len(valores) >= 2:
        alegado = re.search(r"(?:alegado|declarado|informado)\D{0,20}(R\$\s*[\d\.,]+)", texto, re.I)
        soma = re.search(r"(?:soma|total|documentad[oa])\D{0,20}(R\$\s*[\d\.,]+)", texto, re.I)
        if alegado and soma:
            a, s = _money(alegado.group(1)), _money(soma.group(1))
            if abs(a - s) > 0.01:
                out.append(_achado(doc, "SOM", "media", alegado.group(0),
                                   f"Valor alegado {_brl(a)}; soma documentada {_brl(s)}; diferença {_brl(abs(a - s))}.",
                                   "A conta não fecha: o valor afirmado não é o que os componentes somam.",
                                   "soma", contador))

    # 7. percentual
    percentuais = [(m.group(0), float(m.group(1).replace(",", "."))) for m in _RE_PERCENT.finditer(texto)]
    if percentuais and len(valores) >= 2:
        a, b = valores[0][1], valores[1][1]
        if b:
            calc = a / b * 100
            for bruto, alegado in percentuais:
                if abs(calc - alegado) > 1:
                    out.append(_achado(doc, "PER", "media", bruto,
                                       f"Percentual alegado {alegado:g}%; cálculo {_brl(a)} / {_brl(b)} = {calc:.1f}%.",
                                       "O percentual não corresponde à razão entre os valores declarados.",
                                       "percentual", contador))
                    break

    # 8. prazo
    m = _RE_PRAZO.search(texto)
    if m:
        dias = int(m.group(1))
        inicio = re.search(r"a partir de\s*(\d{1,2}/\d{1,2}/\d{4})", texto, re.I)
        decisao = re.search(r"(?:decis[ãa]o|conclus[ãa]o|despacho)\s+em\s*(\d{1,2}/\d{1,2}/\d{4})", texto, re.I)
        if inicio and decisao:
            d0 = parse_data(inicio.group(1))
            d1 = parse_data(decisao.group(1))
            if d0 and d1:
                from datetime import timedelta
                venc = d0 + timedelta(days=dias)
                if d1 > venc:
                    out.append(_achado(doc, "PRA", "alta", m.group(0),
                                       f"Prazo de {dias} dias a partir de {d0:%d/%m/%Y} venceu em {venc:%d/%m/%Y}; decisão em {d1:%d/%m/%Y}.",
                                       f"A decisão veio {(d1 - venc).days} dia(s) após o prazo.",
                                       "prazo", contador))

    # 9. idade
    m = _RE_IDADE.search(texto)
    nasc = re.search(r"(?:nascimento|nascid[oa] em)\D{0,20}(\d{1,2}/\d{1,2}/\d{4})", texto, re.I)
    if m and nasc:
        dn = parse_data(nasc.group(1))
        todas = [d for d in (parse_data(x.group(0)) for x in _RE_DATA.finditer(texto)) if d]
        dr = max(todas) if todas else ref
        if dn and dr:
            idade = dr.year - dn.year - ((dr.month, dr.day) < (dn.month, dn.day))
            declarada = int(m.group(1))
            if idade != declarada:
                out.append(_achado(doc, "IDA", "media", m.group(0),
                                   f"Idade declarada {declarada} anos; calculada {idade} anos ({dn:%d/%m/%Y} → {dr:%d/%m/%Y}).",
                                   "A idade declarada não fecha com a data de nascimento e a data de referência.",
                                   "idade", contador))

    # 10. contradição
    if _RE_GRANT.search(low) and _RE_DENY.search(low):
        out.append(_achado(doc, "CTR", "alta", "concessão e negação no mesmo documento",
                           "Documento contém ao mesmo tempo concessão e negação do mesmo pedido.",
                           "A parte dispositiva não pode deferir e indeferir o mesmo pedido.",
                           "contradicao", contador))

    # 11. múltiplos processos
    cnjs = sorted(set(_RE_CNJ.findall(texto)))
    if len(cnjs) > 1:
        out.append(_achado(doc, "MUL", "baixa", ", ".join(cnjs),
                           f"Documento cita múltiplos números de processo: {', '.join(cnjs)}.",
                           "A peça mistura processos distintos; conferir a que autos pertence.",
                           "multiplos_processos", contador))

    # 12-14. cronologia com papel semântico
    for c in datas_mod.conflitos(texto):
        if _is_decision(doc) and c.papel == "fato":
            detector = "decisao_antes_do_fato"
            diz = (f"Decisão/manifestação datada de {c.data_ato:%d/%m/%Y} responde a "
                   f"fato de {c.data_interna:%d/%m/%Y} (posterior à data do documento).")
        else:
            detector = {"fato": "cronologia_ato_fato",
                        "citado": "cronologia_ato_citado",
                        "anexo": "cronologia_ato_anexo"}[c.papel]
            verbo = {"fato": "narra fato", "citado": "cita documento/ato",
                     "anexo": "anexa prova"}[c.papel]
            diz = (f"Documento datado de {c.data_ato:%d/%m/%Y} {verbo} de "
                   f"{c.data_interna:%d/%m/%Y} (posterior à data do documento).")
        out.append(_achado(doc, "CRO", "alta", c.trecho, diz,
                           "O carimbo do ato não pode conhecer fato/documento/prova que ainda não existia quando foi carimbado.",
                           detector, contador,
                           {"papel_data": c.papel,
                            "data_ato": c.data_ato.isoformat(),
                            "data_interna": c.data_interna.isoformat()}))

    # 15. tempo alegado
    for m in _RE_TEMPO.finditer(texto):
        alegado = int(m.group(1))
        datas = [d for d in (parse_data(x.group(0)) for x in _RE_DATA.finditer(texto)) if d]
        if len(datas) >= 2:
            dias = (max(datas) - min(datas)).days
            meses = round(dias / 30.4375)
            if abs(meses - alegado) >= 2:
                out.append(_achado(doc, "TEM", "alta", m.group(0),
                                   f"Alegados {alegado} meses; intervalo bruto entre as datas do documento: {meses} meses.",
                                   "O tempo alegado não corresponde ao intervalo das datas registradas.",
                                   "tempo_alegado", contador,
                                   {"alegado_meses": alegado, "intervalo_meses": meses}))
                break

    return out
