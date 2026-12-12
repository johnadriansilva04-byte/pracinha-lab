"""Extração determinística de estrutura de textos documentais.

Nada aqui infere conteúdo: só localiza datas, dispositivos, valores,
rótulos e trechos no texto enviado, sempre com seção e número de linha,
para que qualquer pessoa confira no próprio documento.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Iterable

MESES = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5,
    "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10,
    "novembro": 11, "dezembro": 12,
}


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e com espaços colapsados — só para comparação."""
    sem = "".join(c for c in unicodedata.normalize("NFD", texto)
                  if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sem).strip().lower()


def parse_data(valor: str) -> date | None:
    """Converte 06/06/1972, 1972-06-06 ou 6 de junho de 1972 em date."""
    valor = valor.strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", valor)
    if m:
        d, mo, a = (int(g) for g in m.groups())
    else:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", valor)
        if m:
            a, mo, d = (int(g) for g in m.groups())
        else:
            m = re.fullmatch(r"(\d{1,2})\s+de\s+([A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]+)"
                             r"(?:\s+de\s+(\d{4}))?", valor, re.I)
            if not m:
                return None
            d = int(m.group(1))
            mo = MESES.get(normalizar(m.group(2)), 0)
            a = int(m.group(3)) if m.group(3) else date.today().year
    try:
        return date(a, mo, d)
    except ValueError:
        return None


@dataclass(frozen=True)
class Trecho:
    """Fragmento localizável de um documento."""
    secao: str
    linha: int
    texto: str

    def __str__(self) -> str:
        onde = f"§{self.secao}, " if self.secao else ""
        return f'{onde}linha {self.linha} — "{self.texto}"'


_RE_HEADING_MD = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$")
_RE_HEADING_NUM = re.compile(r"^\s*(?:\d+(?:\.\d+)*|[IVXLC]+)\s*[\.\)\-–—]\s+\S")
_RE_ROTULO = re.compile(
    r"^\s*([A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]"
    r"[A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç0-9 \./º°ª\-]{1,48})\s*:\s*(.+?)\s*$")
_RE_SPLIT = re.compile(
    r"(?<!art)(?<!fls)(?<!p)(?<!n)(?<!Dr)(?<!Dra)(?<!Sr)(?<!Sra)"
    r"(?<=[\.\!\?\;])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9\"“(])")

CAMPOS_CONHECIDOS = (
    "nome completo", "nome civil", "nome", "data de nascimento", "nascimento",
    "cpf", "rg", "registro geral", "órgão expedidor", "filiacao", "filiação",
    "mãe", "pai", "naturalidade", "estado civil", "profissão", "endereço",
    "cep", "telefone", "número do processo", "numero do processo", "processo",
    "valor", "benefício", "beneficio", "matrícula", "matricula",
    "data do fato", "data do óbito", "data do obito", "data do casamento",
    "data da decisão", "data da decisao", "data do protocolo",
)

DISPOSITIVOS = re.compile(
    r"\b(?:art\.?\s*\d+[º°]?(?:\s*,\s*(?:§\s*\d+[º°]?|inciso\s+[IVXLC]+|[IVXLC]+))?"
    r"|lei\s+(?:n[º°]?\.?\s*)?[\d\.]+(?:/\d{2,4})?"
    r"|§\s*\d+[º°]?|inciso\s+[IVXLC]+|súmula\s+\d+"
    r"|resolução\s+(?:n[º°]?\.?\s*)?[\d\.]+"
    r"|portaria\s+(?:n[º°]?\.?\s*)?[\d\.]+)", re.I)

_RE_CNJ = re.compile(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")
_RE_PROC = re.compile(
    r"\b(?:processo|proc\.?|autos)\s*(?:n[º°]?\.?)?\s*([0-9][\w\.\-/]{3,})", re.I)
_RE_VALOR = re.compile(r"R\$\s*\d[\d\.]*(?:,\d{2})?")
_RE_DATA = re.compile(
    r"\b(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}\s+de\s+[A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]+\s+de\s+\d{4})\b", re.I)

PROVA = re.compile(
    r"\b(fls\.?|doc\.?|documento|anexo|certid[aã]o|laudo|comprovante|recibo|"
    r"protocolo|boletim de ocorr[eê]ncia|b\.?o\.?|prontu[aá]rio|ata|termo)\b", re.I)
NUMERO = re.compile(r"\b\d[\d\.\-/]{2,}\b")


def _eh_titulo(linha: str) -> bool:
    if _RE_HEADING_MD.match(linha):
        return True
    letras = [c for c in linha if c.isalpha()]
    if len(letras) < 3 or len(linha) > 72:
        return False
    maiusculas = sum(1 for c in letras if c.isupper()) / len(letras)
    if maiusculas >= 0.85 and not linha.rstrip().endswith((".", "?", "!")):
        return True
    return bool(_RE_HEADING_NUM.match(linha)) and len(linha.split()) <= 10


def secoes(texto: str) -> list[tuple[int, str, str, bool]]:
    """(linha, seção corrente, conteúdo, é_título) por linha do documento."""
    atual = ""
    saida = []
    for i, linha in enumerate(texto.splitlines(), 1):
        s = linha.strip()
        if s and _eh_titulo(s):
            atual = s.lstrip("#").strip()
            saida.append((i, atual, s, True))
        else:
            saida.append((i, atual, s, False))
    return saida


def sentencas(texto: str) -> list[Trecho]:
    """Sentenças com seção e linha — unidade de citação dos achados."""
    saida: list[Trecho] = []
    for linha, secao, s, titulo in secoes(texto):
        if titulo or not s:
            continue
        for parte in _RE_SPLIT.split(s):
            parte = parte.strip()
            if parte:
                saida.append(Trecho(secao, linha, parte))
    return saida


def datas(texto: str) -> list[tuple[date, Trecho]]:
    saida = []
    vistos = set()
    for tr in sentencas(texto):
        for m in _RE_DATA.finditer(tr.texto):
            d = parse_data(m.group(0))
            if d is None:
                continue
            chave = (d, tr.linha)
            if chave in vistos:
                continue
            vistos.add(chave)
            saida.append((d, tr))
    return saida


def dispositivos(texto: str) -> list[tuple[str, Trecho]]:
    return [(m.group(0), tr) for tr in sentencas(texto)
            for m in DISPOSITIVOS.finditer(tr.texto)]


def processos(texto: str) -> list[tuple[str, Trecho]]:
    saida = []
    for tr in sentencas(texto):
        for rx in (_RE_CNJ, _RE_PROC):
            for m in rx.finditer(tr.texto):
                saida.append((m.group(m.lastindex or 0), tr))
    return saida


def valores(texto: str) -> list[tuple[str, Trecho]]:
    return [(m.group(0), tr) for tr in sentencas(texto)
            for m in _RE_VALOR.finditer(tr.texto)]


def _limpar_valor(valor: str) -> str:
    return valor.strip().rstrip(".;,")


def rotulos(texto: str) -> list[tuple[str, str, Trecho]]:
    """Pares campo/valor declarados no texto, com localização."""
    saida: list[tuple[str, str, Trecho]] = []
    for linha, secao, s, titulo in secoes(texto):
        if titulo or not s:
            continue
        m = _RE_ROTULO.match(s)
        if m:
            campo = re.sub(r"\s+", " ", m.group(1)).strip()
            valor = _limpar_valor(m.group(2))
            if valor and normalizar(campo) not in {"obs", "observacao", "fonte"}:
                saida.append((campo, valor, Trecho(secao, linha, s)))
        for campo in CAMPOS_CONHECIDOS:
            padrao = re.compile(rf"\b{re.escape(campo)}\s*:\s*([^;,\n]+)", re.I)
            for m2 in padrao.finditer(s):
                if m and m.start() <= m2.start() <= m.end():
                    continue
                valor = _limpar_valor(m2.group(1))
                if valor:
                    saida.append((campo, valor, Trecho(secao, linha, s)))
    # remove duplicatas exatas mantendo a primeira ocorrência
    vistos, unicos = set(), []
    for campo, valor, tr in saida:
        chave = (normalizar(campo), normalizar(valor), tr.linha)
        if chave not in vistos:
            vistos.add(chave)
            unicos.append((campo, valor, tr))
    return unicos


# marcadores: palavra exata; sufixo "*" indica radical (prende no início da palavra)
CONCLUSAO = (
    "indefir*", "indefer*", "defir*", "defer*", "arquiv*", "julgo",
    "homologo", "determino", "nao se aplica", "sem amparo", "nao atende",
    "improcedente*", "procedente*", "extingo", "declaro extinta",
    "nego provimento", "dou provimento", "nao conheco", "rejeito", "acolho",
)
ALEGACAO = (
    "alega*", "sustenta*", "afirma*", "informa*", "requer", "requereu",
    "pleiteia*", "pede", "pretende*", "argumenta*", "invoca*", "relata*",
)
PEDIDO = ("requer", "requereu", "pleiteia*", "pede", "pretende*", "solicita*")
IMPUTACAO = (
    "nao comprovou", "deixou de", "omit*", "nao apresentou",
    "nao demonstrou", "faltou", "descumpriu", "nao cumpriu",
    "nao localizou", "nao consta",
)
CONDICAO = (
    "deficien*", "pcd", "doenca*", "laudo*", "cid", "autis*", "hipossufic*",
    "vulnerab*", "gestante*", "idoso*", "incapacid*",
)
RETIFICACAO = ("retific", "corrijo", "corrig", "ratifico a correcao",
               "retifico", "emenda")


def contem(texto: str, marcadores: Iterable[str]) -> bool:
    """Marcador de palavra inteira; sufixo '*' casa o início da palavra."""
    alvo = normalizar(texto)
    for m in marcadores:
        if m.endswith("*"):
            if re.search(rf"\b{re.escape(m[:-1])}", alvo):
                return True
        elif re.search(rf"\b{re.escape(m)}\b", alvo):
            return True
    return False


def tem_especificidade(texto: str) -> bool:
    """A frase traz data, dispositivo, prova referenciada ou número?"""
    return bool(_RE_DATA.search(texto) or DISPOSITIVOS.search(texto)
                or PROVA.search(texto) or NUMERO.search(texto))


def termos_de(texto: str, limite: int = 8) -> tuple[str, ...]:
    """Palavras distintivas do texto, para checar menção em outra peça."""
    vazias = {
        "para", "pelo", "pela", "como", "sobre", "entre", "ainda", "desde",
        "apos", "antes", "quando", "onde", "porque", "portanto", "assim",
        "tambem", "apenas", "muito", "todos", "todas", "cada", "esse", "essa",
        "este", "esta", "aquele", "aquela", "seu", "sua", "nos", "nas", "dos",
        "das", "que", "com", "sem", "por", "aos", "uma", "foi", "ser",
        "tem", "ter", "sao", "nao", "mais", "conforme", "artigo", "requer",
        "requereu", "requerente", "pedido", "pedidos", "pede", "pleiteia",
        "solicita", "pretende", "constar", "apresentar", "juntada", "juntar",
        "documento", "documentos", "autos", "processo", "processual",
    }
    palavras = re.findall(r"[A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]{5,}", texto)
    saida = []
    for p in palavras:
        n = normalizar(p)
        if n not in vazias and n not in saida:
            saida.append(n)
        if len(saida) >= limite:
            break
    return tuple(saida)
