"""Datas com papel semântico: ato, fato, citado, anexo, indefinido.

O carimbo (ato) só pode conhecer o que já existia quando foi carimbado.
Comparações válidas: ato<fato, ato<citado, ato<anexo. Nunca ato<ato de
documentos diferentes e nunca fato<fato.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from .extrair import normalizar, parse_data, sentencas

PAPEIS = ("ato", "fato", "citado", "anexo", "indefinido")

_RE_DATA = re.compile(
    r"\b(?:\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}\s+de\s+[A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]+\s+de\s+\d{4})\b", re.I)

_ANEXO = ("anexo", "anexa", "conversa", "print", "mensagem", "foto", "áudio",
          "audio", "whatsapp", "captura", "tela")
_FATO = ("ocorreu", "ocorrid", "fato", "no dia", "nodia", "protocolou",
         "protocolad", "visita", "compareceu", "comparecimento", "entregou",
         "recebeu", "iniciou", "começou", "deu entrada", "ajuizou")
_CITADO = ("conforme", "citou", "cita", "nos termos", "ofício", "oficio",
           "decisão", "decisao", "sentença", "sentenca", "despacho",
           "juntada", "documento", "processo", "petição", "peticao",
           "anexo", "laudo", "certidão", "certidao")
_NASC = ("nascimento", "nascido", "nascida", "data de nascimento")
_REFERENCIA = ("referencias", "referências", "brasil.", "decreto-lei",
               "lei nº", "lei n°", "código", "codigo")


@dataclass(frozen=True)
class DataPapel:
    data: date
    papel: str
    trecho: str
    secao: str = ""
    linha: int | None = None

    def to_dict(self) -> dict:
        return {"data": self.data.isoformat(), "papel": self.papel,
                "trecho": self.trecho, "secao": self.secao,
                "linha": self.linha}


@dataclass(frozen=True)
class Conflito:
    data_ato: date
    data_interna: date
    papel: str
    trecho: str
    secao: str = ""
    linha: int | None = None

    def to_dict(self) -> dict:
        return {"data_ato": self.data_ato.isoformat(),
                "data_interna": self.data_interna.isoformat(),
                "papel": self.papel, "trecho": self.trecho,
                "secao": self.secao, "linha": self.linha}


def _parse(valor: str) -> date | None:
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", valor.strip())
    if m:
        dia, mes, ano = m.groups()
        if len(ano) == 2:
            a = 2000 + int(ano)
        else:
            a = int(ano)
            if a > 2100 and ano[2:] <= "23":
                a = 2000 + int(ano[:2])
        try:
            return date(a, int(mes), int(dia))
        except ValueError:
            return None
    return parse_data(valor)


def _bundle(texto: str) -> bool:
    low = texto[:1600].lower()
    return "processo inteiro" in low or "processo-inteiro" in low or texto.count("SEEU-Processo:") > 20


def data_ato(texto: str) -> date | None:
    """Data do carimbo (assinatura/protocolo/juntada), não data interna."""
    if _bundle(texto):
        return None
    low = normalizar(texto)
    padrao = re.compile(
        r"(?:data do documento|data da assinatura|assinado em|datado de|"
        r"data do protocolo|protocolo em|juntada em|documento de|"
        r"decisão em|decisao em|sentença em|sentenca em|despacho em)\s*:?\s*"
        r"(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})|\d{1,2}\s+de\s+\w+\s+de\s+\d{4})", re.I)
    m = padrao.search(texto)
    if m:
        d = _parse(m.group(1))
        if d:
            return d
    for linha in reversed([l.strip() for l in texto.splitlines() if l.strip()][-6:]):
        m = re.search(r",\s*(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))\s*\.?\s*$", linha)
        if not m:
            m = re.search(r",\s*(\d{1,2}\s+de\s+\w+\s+de\s+\d{4})\s*\.?\s*$", linha, re.I)
        if m:
            d = _parse(m.group(1))
            if d:
                return d
    candidatos: list[date] = []
    for tr in sentencas(texto):
        for m in _RE_DATA.finditer(tr.texto):
            d = _parse(m.group(0))
            if not d:
                continue
            prefixo = tr.texto[:m.start()].lower()
            if any(k in prefixo for k in _NASC):
                continue
            candidatos.append(d)
    if not candidatos:
        return None
    if any(k in low for k in _REFERENCIA) and not any(
            k in low for k in ("assinado em", "datado de", "protocolo em", "juntada em")):
        return None
    return candidatos[0]


def _papel(trecho: str, pos: int, d: date, ato: date | None) -> str:
    if ato and d == ato:
        return "ato"
    prefixo = trecho[:pos].lower()
    janela = prefixo[-90:]
    if any(k in janela for k in _ANEXO):
        return "anexo"
    if any(k in janela for k in _FATO):
        return "fato"
    if any(k in janela for k in _CITADO):
        return "citado"
    return "indefinido"


def extrair_com_papel(texto: str, ato: date | None = None) -> list[DataPapel]:
    ato = ato if ato is not None else data_ato(texto)
    saida: list[DataPapel] = []
    for tr in sentencas(texto):
        for m in _RE_DATA.finditer(tr.texto):
            d = _parse(m.group(0))
            if not d:
                continue
            prefixo = tr.texto[:m.start()].lower()
            if any(k in prefixo for k in _NASC):
                papel = "indefinido"
            else:
                papel = _papel(tr.texto, m.start(), d, ato)
            saida.append(DataPapel(d, papel, tr.texto, tr.secao, tr.linha))
    return saida


def conflitos(texto: str) -> list[Conflito]:
    ato = data_ato(texto)
    if not ato:
        return []
    saida = []
    for item in extrair_com_papel(texto, ato):
        if item.papel in ("fato", "citado", "anexo") and item.data > ato:
            saida.append(Conflito(ato, item.data, item.papel, item.trecho,
                                  item.secao, item.linha))
    return saida
