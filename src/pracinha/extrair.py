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


ROTULOS_LEGIVEIS = {
    "nome": "Nome", "nomecompleto": "Nome completo", "nomecivil": "Nome civil",
    "datanascimento": "Data de nascimento", "datadenascimento": "Data de nascimento",
    "nascimento": "Data de nascimento", "dt naseimento": "Data de nascimento",
    "dt nascimento": "Data de nascimento", "naseimento": "Data de nascimento",
    "cpf": "CPF", "numerodocpf": "CPF", "rg": "RG", "matricula": "Matrícula",
    "filiacao": "Filiação", "naturalidade": "Naturalidade", "mae": "Mãe",
    "pai": "Pai", "cep": "CEP", "endereco": "Endereço", "telefone": "Telefone",
    "processo": "Processo", "numerodoprocesso": "Número do processo",
    "estadocivil": "Estado civil", "profissao": "Profissão",
}


def rotulo_legivel(campo: str) -> str:
    """Rótulo como se lê no documento, não como o OCR colou."""
    chave = re.sub(r"[^a-z]", "", (campo or "").lower())
    return ROTULOS_LEGIVEIS.get(chave, (campo or "").strip()[:1].upper()
                               + (campo or "").strip()[1:])


def limpar_leitura(texto: str) -> str:
    """Trecho citável legível: sem coluna de tabela, sem espaço dobrado."""
    texto = (texto or "").replace("|", " · ")
    texto = re.sub(r"[\x00-\x1f]", " ", texto)
    texto = re.sub(r"\s*·(?:\s*·)+", " · ", texto)
    texto = re.sub(r"\s+", " ", texto).strip(" ·-")
    return texto


def _limpar_valor(valor: str) -> str:
    # OCR de tabela emenda colunas com "|": o valor acaba na primeira
    valor = valor.split("|")[0].strip()
    return valor.rstrip(".;,")[:80]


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


# ------------------------------------------------ contexto (domínio do texto)

TEMAS = {
    "militar": ("guerra", "combate", "combates", "soldado", "soldados", "tropa",
                "tropas", "contingente", "front", "batalha", "batalhao",
                "batalhões", "exercito", "exército", "forca expedicionaria",
                "pracinha", "pracinhas", "feb", "italia", "itália", "artilharia",
                "infantaria", "veterano", "veteranos", "mobilizacao", "mobilização",
                "quartel", "regimento", "campanha"),
    "economia": ("inflacao", "inflação", "pib", "renda", "salario", "salário",
                 "preco", "preço", "preços", "moeda", "orcamento", "orçamento",
                 "deficit", "déficit", "superavit", "superávit", "credito",
                 "crédito", "juros", "cambio", "câmbio", "mercado", "producao",
                 "produção", "industria", "indústria", "agricultura", "exportacao",
                 "exportação", "importacao", "importação", "tributo", "tributos"),
    "eugenia": ("eugenia", "eugenista", "eugenistas", "esterilizacao",
                "esterilização", "racismo", "racial", "higiene racial",
                "hereditariedade", "degenerescencia", "degenerescência",
                "miscigenacao", "miscigenação", "branqueamento", "racista",
                "selecao", "seleção", "aperfeicoamento", "aperfeiçoamento"),
    "saude": ("doenca", "doença", "laudo", "diagnostico", "diagnóstico",
              "tratamento", "hospital", "medico", "médico", "paciente", "cid",
              "deficiencia", "deficiência", "epidemia", "vacina", "pericia",
              "perícia", "atestado"),
    "juridico": ("processo", "autos", "peticao", "petição", "decisao", "decisão",
                 "sentenca", "sentença", "recurso", "lei", "artigo", "direito",
                 "juizo", "juízo", "ministerio publico", "ministério público",
                 "advogado", "defensor", "acusacao", "acusação", "denuncia",
                 "denúncia", "inquerito", "inquérito"),
    "administrativo": ("oficio", "ofício", "requerimento", "protocolo",
                       "portaria", "servidor", "reparticao", "repartição",
                       "orgao", "órgão", "setor", "departamento", "secretaria"),
    "historia": ("seculo", "século", "decada", "década", "epoca", "época",
                 "periodo", "período", "governo", "presidente", "tratado",
                 "revolucao", "revolução", "regime", "ditadura", "colonia",
                 "colônia", "escravidao", "escravidão"),
}

_NUM_PALAVRA = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "três": 3, "quatro": 4,
    "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
    "onze": 11, "doze": 12, "quinze": 15, "vinte": 20, "trinta": 30,
}

_UNIDADE_DIAS = {
    "dia": 1, "dias": 1, "semana": 7, "semanas": 7, "mes": 30, "meses": 30,
    "mês": 30, "ano": 365, "anos": 365, "decada": 3650, "década": 3650,
    "decadas": 3650, "décadas": 3650,
}

_RE_DURACAO = re.compile(
    r"\b(um|uma|dois|duas|tres|três|quatro|cinco|seis|sete|oito|nove|dez|"
    r"onze|doze|quinze|vinte|trinta|\d{1,4})\s+"
    r"(dias?|semanas?|mes(?:es)?|mês|anos?|decadas?|décadas?)\b", re.I)

_RE_IDADE = re.compile(
    r"(?:\b(\d{1,3})\s+anos\s+de\s+idade\b|\bcom\s+(\d{1,3})\s+anos\b)",
    re.I)

_RE_PERCENTUAL = re.compile(r"\b\d{1,3}(?:[.,]\d+)?\s*%")
_RE_MOEDA = re.compile(r"R\$\s*\d[\d\.]*(?:,\d{2})?")
_RE_GRANDEZA = re.compile(
    r"\b\d{1,3}(?:[.,]\d+)?\s*(?:mil|milh(?:ao|ão|oes|ões)|bilh(?:ao|ão|oes|ões)|"
    r"milhoes|milhões|bilhoes|bilhões)\b", re.I)

STOP_ENTIDADE = {
    "o", "a", "os", "as", "em", "no", "na", "nos", "nas", "do", "da", "dos",
    "das", "este", "esta", "esse", "essa", "aquele", "aquela", "apos", "após",
    "depois", "quando", "durante", "segundo", "conforme", "assim", "porem",
    "porém", "mas", "ou", "se", "para", "com", "sem", "sobre", "entre",
    "ainda", "tambem", "também", "nao", "não", "sim", "um", "uma", "dois",
    "duas", "tres", "três", "nove", "dez", "data", "artigo", "lei", "total",
}


def temas(texto: str) -> list[tuple[str, int]]:
    """Temas presentes no vocabulário do próprio texto, com contagem."""
    alvo = normalizar(texto)
    achados = []
    for tema, termos in TEMAS.items():
        n = sum(len(re.findall(rf"\b{re.escape(normalizar(t))}", alvo))
                for t in termos)
        if n:
            achados.append((tema, n))
    return sorted(achados, key=lambda kv: -kv[1])


def entidades(texto: str, limite: int = 8) -> list[str]:
    """Sequências de palavras capitalizadas (nomes, lugares, órgãos)."""
    contagem: dict[str, int] = {}
    padrao = re.compile(
        r"\b([A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]{2,}"
        r"(?:\s+(?:d[aeo]s?\s+)?[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]{2,}){0,3})")
    for tr in sentencas(texto):
        for m in padrao.finditer(tr.texto):
            nome = re.sub(r"\s+", " ", m.group(1)).strip()
            if normalizar(nome.split()[0]) in STOP_ENTIDADE:
                continue
            if texto[m.end():m.end() + 1] == ":":
                continue          # rótulo de campo, não entidade
            if m.start() == 0 and len(nome.split()) == 1:
                continue          # palavra no início da frase: provável verbo
            contagem[nome] = contagem.get(nome, 0) + 1
    return [n for n, _ in sorted(contagem.items(), key=lambda kv: (-kv[1], kv[0]))][:limite]


def numeros(texto: str, limite: int = 10) -> list[str]:
    """Percentuais, valores e grandezas citados — sem interpretação."""
    vistos, saida = set(), []
    for rx in (_RE_PERCENTUAL, _RE_MOEDA, _RE_GRANDEZA):
        for m in rx.finditer(texto):
            v = m.group(0).strip()
            if v not in vistos:
                vistos.add(v)
                saida.append(v)
    return saida[:limite]


def duracoes(texto: str) -> list[tuple[int, Trecho]]:
    """Durações declaradas convertidas em dias (9 meses = 270 dias)."""
    saida = []
    for tr in sentencas(texto):
        for m in _RE_DURACAO.finditer(tr.texto):
            bruto, unidade = normalizar(m.group(1)), normalizar(m.group(2))
            qtd = int(bruto) if bruto.isdigit() else _NUM_PALAVRA.get(bruto, 0)
            fator = _UNIDADE_DIAS.get(unidade, 0)
            if qtd and fator:
                saida.append((qtd * fator, tr))
    return saida


def idades(texto: str) -> list[tuple[int, Trecho]]:
    saida = []
    for tr in sentencas(texto):
        for m in _RE_IDADE.finditer(tr.texto):
            valor = m.group(1) or m.group(2)
            if valor:
                saida.append((int(valor), tr))
    return saida
