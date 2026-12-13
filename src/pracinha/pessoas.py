"""Quem é quem no documento: nome e nascimento, presos um ao outro.

O leitor de rótulos só entende "Campo: valor". Peça redigida diz "nascido em
02/06/1972"; certidão escaneada traz a tabela quebrada pelo OCR
("Datadenascimento ... 06 | 06 | ... | 1972"). Aqui a data é presa ao nome que
o texto lhe dá, para que a comparação entre documentos saiba de quem se fala.
"""

from __future__ import annotations

import difflib
import re
import unicodedata

RE_DATA_NASC = re.compile(
    r"(?:nascid[oa]\s+em|data\s*(?:de\s*)?nascimento\s*:?|dt\.?\s*nasc(?:imento)?\s*:?"
    r"|datanascimento\s*:?|naseimento\s*:?)\s*(\d{2}/\d{2}/\d{2,4})", re.I)

RE_TABELA = re.compile(
    r"datadenascimento\s*\|?\s*mes\s*\|?\s*ano\s*\|\s*(\d{2})\s*\|\s*(\d{2})\s*\|"
    r"[^|]{0,120}\|\s*(\d{4})", re.I)

RE_NOME_ROTULO = re.compile(r"\bnome\s*[:\-|]\s*([A-Za-zÀ-Ú][A-Za-zÀ-Ú\s\.]{4,70})")
RE_MAIUSCULO = re.compile(r"\b([A-ZÀ-Ú]{4,}(?:\s+(?:D[AEOS]|DE|DA|DO|DOS|DAS)?\s*[A-ZÀ-Ú]{2,}){1,6})\b")
RE_NOME_CERTIDAO = re.compile(r"\bnome\b\s*\|[^|]{0,20}\|\s*([A-ZÀ-Ú]{8,})", re.I)

PARTICULAS = {"DE", "DA", "DO", "DAS", "DOS", "E"}
NAO_E_NOME = {"CERTIDAO", "NASCIMENTO", "REGISTRO", "REPUBLICA", "FEDERATIVA",
              "BRASIL", "ESTADO", "SECRETARIA", "DELEGACIA", "POLICIA", "CIVIL",
              "PROCESSO", "DOCUMENTACAO", "PAGINA", "TERMO", "DECLARACAO"}


def _chave_nome(nome: str) -> str:
    limpo = unicodedata.normalize("NFKD", (nome or "").upper())
    return re.sub(r"[^A-Z]", "", limpo)


def _serve(token: str) -> bool:
    letras = _chave_nome(token)
    return len(letras) >= 6 and not any(p in letras for p in NAO_E_NOME)


def _nome_antes(texto: str, pos: int) -> str:
    janela = texto[max(0, pos - 400):pos]
    for bruto in reversed([m.group(1) for m in RE_MAIUSCULO.finditer(janela)]):
        partes = [p for p in bruto.split() if p not in PARTICULAS]
        if len(partes) >= 2 and _serve("".join(partes)):
            return " ".join(partes)
    for bruto in reversed([m.group(1) for m in RE_MAIUSCULO.finditer(janela)]):
        if _serve(bruto):
            return bruto
    for m in reversed(list(RE_NOME_ROTULO.finditer(janela))):
        if _serve(m.group(1)):
            return m.group(1).strip()
    return ""


def _nome_certidao(texto: str, pos: int) -> str:
    janela = texto[max(0, pos - 500):pos]
    achados = [m.group(1) for m in RE_NOME_CERTIDAO.finditer(janela)]
    if achados:
        return achados[-1]
    return _nome_antes(texto, pos)


def _linha(texto: str, pos: int) -> int:
    return texto.count("\n", 0, pos) + 1


def pessoas(texto: str) -> list[dict]:
    """Cada nascimento declarado, com o nome que o texto lhe atribui."""
    texto = texto or ""
    saida, vistos = [], set()

    for m in RE_DATA_NASC.finditer(texto):
        nome = _nome_antes(texto, m.start())
        if not nome:
            continue
        chave = (_chave_nome(nome), m.group(1))
        if chave in vistos:
            continue
        vistos.add(chave)
        saida.append({"nome": nome, "nascimento": m.group(1),
                      "linha": _linha(texto, m.start()),
                      "trecho": " ".join(texto[max(0, m.start() - 90):m.end() + 15].split())})

    for m in RE_TABELA.finditer(texto):
        dia, mes, ano = m.groups()
        nome = _nome_certidao(texto, m.start())
        if not nome:
            continue
        br = f"{dia}/{mes}/{ano}"
        chave = (_chave_nome(nome), br)
        if chave in vistos:
            continue
        vistos.add(chave)
        saida.append({"nome": nome, "nascimento": br,
                      "linha": _linha(texto, m.start()),
                      "trecho": " ".join(texto[max(0, m.start() - 120):m.end()].split())})
    return saida


def mesmo_sujeito(a: str, b: str) -> float:
    """Semelhança entre dois nomes, de 0 a 1, sem depender de espaços."""
    return difflib.SequenceMatcher(None, _chave_nome(a), _chave_nome(b)).ratio()


def mesma_pessoa(a: str, b: str) -> bool:
    """Nome escrito com ou sem espaço, abreviado ou truncado, é a mesma pessoa.

    O OCR cola o nome inteiro num token ("JOAODEDEUSDOROSARIO"); a peça escreve
    com espaços. Prefixo e sufixo em comum resolvem o caso sem confundir pai e
    filho, que só compartilham o sobrenome.
    """
    ka, kb = _chave_nome(a), _chave_nome(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    if ka[:4] == kb[:4] and ka[-6:] == kb[-6:]:
        return True
    if ka[:5] == kb[:5] and (ka[-6:] in kb or kb[-6:] in ka):
        return True
    return mesmo_sujeito(a, b) >= 0.85


def data_iso(br: str) -> str:
    d, m, a = br.split("/")
    if len(a) == 2:
        a = ("19" if int(a) > 30 else "20") + a
    return f"{a}-{m}-{d}"


PARTICULAS_BAIXAS = {"de", "da", "do", "das", "dos", "e"}


def formatar_nome(nome: str) -> str:
    """Nome como se lê no documento, não como o OCR colou."""
    partes = (nome or "").split()
    if not partes:
        return ""
    if len(partes) == 1:
        return nome.strip()
    saida = []
    for i, parte in enumerate(partes):
        minuscula = parte.lower()
        if i > 0 and minuscula in PARTICULAS_BAIXAS:
            saida.append(minuscula)
        elif parte.isupper() or parte.islower():
            saida.append(parte[:1].upper() + parte[1:].lower())
        else:
            saida.append(parte)
    return " ".join(saida)


def nome_legivel(*candidatos: str) -> str:
    """Prefere a grafia com espaços e acentos; a colada pelo OCR fica de reserva."""
    com_espaco = [c for c in candidatos if c and " " in c.strip()]
    escolhido = com_espaco[0] if com_espaco else (candidatos[0] if candidatos else "")
    return formatar_nome(escolhido)
