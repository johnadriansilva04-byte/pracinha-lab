"""Porta de recepção e catalogador de documentos.

Recebe arquivos, extrai texto (txt, md, csv, json, html, docx e pdf simples),
faz a triagem — tipo provável, tema, papel no método, métricas e sinais com
linha e trecho — e guarda a estante. A estante vive em SQLite local ou no
Supabase (PostgREST), sem dependências externas.
"""

from __future__ import annotations

import argparse
import html
import io
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import nuvem
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .extrair import (datas, entidades, normalizar, numeros, rotulos,
                      sentencas, temas as temas_texto)
from .scanner import Documento, Esteira, inferir_papel

STATUS = ("na_estante", "selecionado", "analisado")

SINAIS = {
    "artigo_cientifico": ("resumo", "abstract", "palavras-chave", "doi",
                          "revista", "metodologia", "resultados", "conclusão",
                          "referências", "referencias", "universidade",
                          "amostra", "hipótese", "hipotese"),
    "decisao": ("decisão", "decido", "julgo", "sentença", "acórdão", "acordao",
                "despacho", "indefiro", "defiro", "homologo", "arquive",
                "determino"),
    "peticao": ("petição", "peticao", "requer", "requerimento",
                "excelentíssimo", "excelentissimo", "pleiteia", "solicita",
                "vem requerer"),
    "certidao": ("certidão", "certidao", "certifico", "assento",
                 "registro civil", "lavrado"),
    "oficio": ("ofício", "oficio", "protocolo", "of. nº", "of. n."),
    "laudo": ("laudo", "perícia", "pericia", "diagnóstico", "diagnostico",
              "cid", "atestado"),
    "relato": ("whatsapp", "mensagem", "áudio", "audio", "transcrição",
               "transcricao", "chat", "conversa", "print"),
    "relatorio": ("relatório", "relatorio", "informe", "balanço", "balanco",
                  "prestação de contas", "prestacao de contas"),
    "lei_norma": ("lei nº", "lei n.", "decreto", "portaria", "resolução",
                  "resolucao", "medida provisória", "medida provisoria",
                  "constituição", "constituicao"),
    "noticia": ("jornal", "publicado em", "edição", "edicao", "repórter",
                "reporter", "reportagem", "manchete"),
    "contrato": ("contrato", "cláusula", "clausula", "contratante",
                 "contratado", "objeto do contrato"),
}

PAPEIS_POR_TIPO = {
    # peça ao juízo é voz institucional (B₂), mesmo escrita pelo próprio
    # assistido; o que ele contou fora do processo é B¹
    "decisao": "D", "peticao": "B2", "oficio": "B2", "artigo_cientifico": "A",
    "relato": "B1",
    "certidao": "A", "laudo": "A", "relatorio": "A", "lei_norma": "A",
    "noticia": "A", "contrato": "A",
}

SCHEMA_SQLITE = """
create table if not exists documentos (
  id text primary key,
  caso text not null,
  nome_arquivo text,
  titulo text,
  tipo text,
  papel text,
  autor text,
  data_documento text,
  data_fato text,
  texto text,
  triagem text,
  temas text,
  acervo text default 'pessoal',
  origem_id text,
  status text default 'na_estante',
  achados integer default 0,
  criado_em text,
  analisado_em text
);
create index if not exists documentos_caso_idx on documentos (caso);
"""


# ------------------------------------------------------------ extração

def _decodificar(dados: bytes) -> str:
    for codec in ("utf-8", "utf-16", "latin-1"):
        try:
            return dados.decode(codec)
        except UnicodeDecodeError:
            continue
    return dados.decode("utf-8", "ignore")


def _texto_de_pdf(dados: bytes) -> str:
    import zlib
    partes = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", dados, re.S):
        bruto = m.group(1)
        try:
            bruto = zlib.decompress(bruto)
        except Exception:
            pass
        for s in re.findall(rb"\(((?:\\.|[^\\()])*)\)", bruto):
            try:
                txt = s.decode("latin-1")
            except Exception:
                continue
            txt = (txt.replace("\\(", "(").replace("\\)", ")")
                   .replace("\\\\", "\\"))
            if txt.strip():
                partes.append(txt)
    return "\n".join(partes)


def _texto_de_docx(dados: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def _texto_de_html(dados: bytes) -> str:
    bruto = _decodificar(dados)
    bruto = re.sub(r"(?is)<(script|style).*?</\1>", " ", bruto)
    bruto = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h\d>|</li>", "\n", bruto)
    return html.unescape(re.sub(r"<[^>]+>", " ", bruto))


def extrair_texto(nome: str, dados: bytes,
                  com_ocr: bool = True) -> tuple[str, list[str]]:
    """Texto do arquivo + avisos de extração. Usa OCR em imagem e PDF sem texto."""
    from . import ocr

    ext = nome.lower().rsplit(".", 1)[-1] if "." in nome else ""
    avisos: list[str] = []
    if ext in ocr.EXTENSOES_IMAGEM:
        texto, avisos = ocr.texto_de_imagem(nome, dados) if com_ocr else ("", [])
        if not texto:
            avisos = avisos or ["Imagem sem texto lido."]
        return texto.replace("\x00", " ").strip(), avisos
    if ext == "pdf":
        texto = _texto_de_pdf(dados)
        if com_ocr and len(texto.strip()) < ocr.MINIMO_TEXTO_PDF:
            lido, avisos = ocr.texto_de_pdf_escaneado(dados)
            if lido:
                texto = lido
            else:
                avisos = ["PDF sem camada de texto; OCR não leu nada."]
        else:
            avisos.append("PDF lido de forma aproximada; confira o texto extraído.")
    elif ext == "docx":
        try:
            texto = _texto_de_docx(dados)
        except Exception:
            texto = ""
            avisos.append("DOCX ilegível; cole o texto manualmente.")
    elif ext in ("html", "htm"):
        texto = _texto_de_html(dados)
    elif ext in ("json",):
        try:
            obj = json.loads(_decodificar(dados))
        except Exception:
            obj = None
        if isinstance(obj, dict):
            texto = str(obj.get("texto") or obj.get("conteudo") or
                        json.dumps(obj, ensure_ascii=False, indent=2))
        else:
            texto = json.dumps(obj, ensure_ascii=False, indent=2)
    else:
        texto = _decodificar(dados)
    texto = texto.replace("\x00", " ").strip()
    if not texto:
        avisos.append("Nenhum texto extraído — documento pode ser imagem escaneada.")
    return texto, avisos


# ------------------------------------------------------------ triagem

def _pontuar(nome: str, texto: str) -> tuple[dict, dict]:
    baixo = normalizar(texto)
    nome_n = normalizar(nome)
    pontos: dict[str, int] = {}
    evidencias: dict[str, dict] = {}
    linhas = texto.splitlines()

    for tipo, termos in SINAIS.items():
        for termo in termos:
            t = normalizar(termo)
            n = len(re.findall(rf"\b{re.escape(t)}", baixo))
            if not n:
                continue
            pontos[tipo] = pontos.get(tipo, 0) + n
            if tipo not in evidencias:
                for i, linha in enumerate(linhas, 1):
                    if t in normalizar(linha):
                        evidencias[tipo] = {"tipo": tipo, "termo": termo,
                                            "linha": i,
                                            "trecho": linha.strip()[:140]}
                        break

    # estrutura
    if "resumo" in baixo and ("referências" in baixo or "referencias" in baixo):
        pontos["artigo_cientifico"] = pontos.get("artigo_cientifico", 0) + 3
    if "processo" in baixo and pontos.get("decisao"):
        pontos["decisao"] += 2
    if baixo.count(";") >= 6:
        pontos["dados"] = pontos.get("dados", 0) + 2

    # nome do arquivo
    for tipo, marcas in {
        "artigo_cientifico": ("artigo", "paper", "estudo", "resumo"),
        "decisao": ("decis", "sentenc", "acordao", "despacho"),
        "peticao": ("peti", "requerimento"),
        "certidao": ("certidao", "registro"),
        "laudo": ("laudo", "pericia"),
        "oficio": ("oficio", "of."),
        "contrato": ("contrato",),
        "noticia": ("noticia", "reportagem", "jornal"),
    }.items():
        if any(m in nome_n for m in marcas):
            pontos[tipo] = pontos.get(tipo, 0) + 2
    return pontos, evidencias


def triar(nome: str, texto: str, tipo_declarado: Optional[str] = None,
          titulo: str = "", autor: str = "") -> dict:
    """Triagem do documento: o que ele é, de que trata e qual seu papel."""
    pontos, evidencias = _pontuar(nome, texto)

    # artigo científico se reconhece pela estrutura, não por palavra solta no corpo
    cabeca = "\n".join(texto.splitlines()[:40])
    m_resumo = re.search(r"^\s*(resumo|resumen|abstract)\b", cabeca, re.I | re.M)
    m_chave = re.search(r"palavras[- ]chave|palabras[- ]clave|\bkeywords\b",
                        cabeca, re.I)
    m_ref = re.search(r"^\s*(refer[eê]ncias|referencias|bibliografia)\b",
                      texto, re.I | re.M)
    estrutura_artigo = bool(m_resumo and m_chave)
    if estrutura_artigo:
        pontos["artigo_cientifico"] = 20 + (4 if m_ref else 0)
        linha = cabeca[:m_resumo.start()].count("\n") + 1
        evidencias["artigo_cientifico"] = {
            "tipo": "artigo_cientifico", "termo": m_resumo.group(1).lower(),
            "linha": linha,
            "trecho": (texto.splitlines()[linha - 1] if texto.splitlines() else "")[:160]}
    # o nome do arquivo diz o que é melhor do que uma palavra solta no corpo:
    # uma inicial cita "certidão de nascimento" dez vezes e nem por isso é certidão
    cabeca_nome = normalizar(f"{nome} {titulo}")
    if re.search(r"whatsapp|mensagem|conversa|audio|print", cabeca_nome):
        pontos["relato"] = 20
    if re.search(r"\binicial\b|peti[cç]|requerimento|\bacao\b", cabeca_nome):
        pontos["peticao"] = pontos.get("peticao", 0) + 14
    if "certidao" in cabeca_nome:
        pontos["certidao"] = pontos.get("certidao", 0) + 14
    # peça ao juízo tem endereçamento e pedido; certidão cita "registro civil"
    # e "assento" à vontade, então o corpo sozinho não decide
    corpo_n = normalizar(texto)
    if (re.search(r"^\s*excelent[íi]ssim", texto, re.I | re.M)
            or re.search(r"ju[íi]zo de direito|vara de .{0,40}comarca|"
                         r"\brequerente\b|\brequer a\b", corpo_n)):
        pontos["peticao"] = max(pontos.get("peticao", 0), 50)
    ordenado = sorted(pontos.items(), key=lambda kv: -kv[1])
    if tipo_declarado:
        tipo = tipo_declarado
        confianca = "declarada"
    elif estrutura_artigo:
        tipo, confianca = "artigo_cientifico", "alta"
    elif ordenado:
        tipo, top = ordenado[0]
        segundo = ordenado[1][1] if len(ordenado) > 1 else 0
        if top >= 4 and top >= 2 * max(segundo, 1):
            confianca = "alta"
        elif top >= 2 and top > segundo:
            confianca = "média"
        else:
            confianca = "baixa"
        if top < 2:
            tipo = "indefinido"
    else:
        tipo, confianca = "indefinido", "baixa"

    tema = temas_texto(texto)[:1]
    papel = PAPEIS_POR_TIPO.get(tipo) or inferir_papel(tipo, titulo, autor, texto)
    resumo = re.sub(r"\s+", " ", texto).strip()[:280]
    avisos = []
    if len(texto) < 80:
        avisos.append("Texto muito curto: a triagem tem pouca evidência.")
    if tipo == "indefinido":
        avisos.append("Tipo não reconhecido pelos sinais; confirme na estante.")

    return {
        "tipo_sugerido": tipo,
        "confianca": confianca,
        "papel_sugerido": papel,
        "tema": tema[0][0] if tema else None,
        "sinais": (( [evidencias["artigo_cientifico"]] if estrutura_artigo else [] )
                   + [e for e in sorted(evidencias.values(),
                                        key=lambda e: -pontos.get(e["tipo"], 0))
                      if not (estrutura_artigo
                              and e["tipo"] == "artigo_cientifico")])[:4],
        "metricas": {
            "caracteres": len(texto),
            "linhas": len(texto.splitlines()),
            "datas": len(datas(texto)),
            "numeros": len(numeros(texto, 50)),
            "rotulos": len(rotulos(texto)),
            "entidades": len(entidades(texto, 30)),
        },
        "resumo": resumo,
        "avisos": avisos,
    }


# ------------------------------------------------------------ estante

class Catalogo:
    """Contrato da estante. Implementações: SQLite local e Supabase."""

    backend = "?"

    def inserir(self, linha: dict) -> dict: ...
    def listar(self, caso: Optional[str] = None) -> list[dict]: ...
    def obter(self, doc_id: str) -> Optional[dict]: ...
    def atualizar(self, doc_id: str, campos: dict) -> Optional[dict]: ...
    def remover(self, doc_id: str) -> bool: ...
    def marcar_analisado(self, doc_id: str, achados: int) -> None: ...
    def disponivel(self) -> tuple[bool, str]: ...


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(campo):
    if campo is None:
        return None
    if isinstance(campo, (dict, list)):
        return campo
    try:
        return json.loads(campo)
    except Exception:
        return campo


class SQLiteCatalogo(Catalogo):
    backend = "sqlite"

    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.caminho)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQLITE)
        self._migrar()

    def _migrar(self) -> None:
        colunas = {r["name"] for r in self.conn.execute("pragma table_info(documentos)")}
        for nome, tipo in (("acervo", "text default 'pessoal'"),
                           ("origem_id", "text"), ("trecho", "text")):
            if nome not in colunas:
                self.conn.execute(f"alter table documentos add column {nome} {tipo}")
        self.conn.commit()

    def _linha(self, row) -> dict:
        d = dict(row)
        d["triagem"] = _json(d.get("triagem"))
        d["temas"] = _json(d.get("temas"))
        return d

    def inserir(self, linha: dict) -> dict:
        linha = dict(linha)
        linha.setdefault("id", uuid.uuid4().hex)
        linha.setdefault("status", "na_estante")
        linha.setdefault("achados", 0)
        linha.setdefault("criado_em", _agora())
        for chave in ("triagem", "temas"):
            if isinstance(linha.get(chave), (dict, list)):
                linha[chave] = json.dumps(linha[chave], ensure_ascii=False)
        if not linha.get("trecho") and linha.get("texto"):
            linha["trecho"] = linha["texto"][:400]
        colunas = ("id", "caso", "nome_arquivo", "titulo", "tipo", "papel",
                   "autor", "data_documento", "data_fato", "texto", "trecho",
                   "triagem", "temas", "acervo", "origem_id", "status",
                   "achados", "criado_em", "analisado_em")
        valores = [linha.get(c) for c in colunas]
        self.conn.execute(
            f"insert into documentos ({', '.join(colunas)}) "
            f"values ({', '.join('?' for _ in colunas)})", valores)
        self.conn.commit()
        return self.obter(linha["id"])

    def listar(self, caso: Optional[str] = None,
               acervo: Optional[str] = None) -> list[dict]:
        onde, args = [], []
        if caso:
            onde.append("caso = ?")
            args.append(caso)
        if acervo:
            onde.append("coalesce(acervo, 'pessoal') = ?")
            args.append(acervo)
        sql = ("select id, caso, nome_arquivo, titulo, tipo, papel, autor, "
               "data_documento, data_fato, trecho, triagem, temas, acervo, "
               "origem_id, status, achados, criado_em, analisado_em "
               "from documentos")
        if onde:
            sql += " where " + " and ".join(onde)
        sql += " order by criado_em"
        return [self._linha(r) for r in self.conn.execute(sql, args).fetchall()]

    def obter(self, doc_id: str) -> Optional[dict]:
        cur = self.conn.execute("select * from documentos where id = ?", (doc_id,))
        row = cur.fetchone()
        return self._linha(row) if row else None

    def atualizar(self, doc_id: str, campos: dict) -> Optional[dict]:
        campos = dict(campos)
        for chave in ("triagem", "temas"):
            if isinstance(campos.get(chave), (dict, list)):
                campos[chave] = json.dumps(campos[chave], ensure_ascii=False)
        sets = ", ".join(f"{k} = ?" for k in campos)
        self.conn.execute(f"update documentos set {sets} where id = ?",
                          list(campos.values()) + [doc_id])
        self.conn.commit()
        return self.obter(doc_id)

    def remover(self, doc_id: str) -> bool:
        cur = self.conn.execute("delete from documentos where id = ?", (doc_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def marcar_analisado(self, doc_id: str, achados: int) -> None:
        self.atualizar(doc_id, {"status": "analisado", "achados": achados,
                                "analisado_em": _agora()})

    def disponivel(self) -> tuple[bool, str]:
        return True, f"sqlite:{self.caminho}"


class SupabaseCatalogo(Catalogo):
    backend = "supabase"

    def __init__(self, url: str, chave: str, tabela: str = "documentos"):
        self.url = url.rstrip("/")
        self.chave = chave
        self.tabela = tabela

    def _req(self, metodo: str, caminho: str, corpo=None,
             prefer: Optional[str] = None):
        url = f"{self.url}/rest/v1/{caminho}"
        headers = {"apikey": self.chave,
                   "Authorization": f"Bearer {self.chave}",
                   "Content-Type": "application/json"}
        if prefer:
            headers["Prefer"] = prefer
        dados = json.dumps(corpo, ensure_ascii=False).encode() if corpo is not None else None
        req = urllib.request.Request(url, data=dados, headers=headers, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                bruto = r.read()
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", "ignore")[:300]
            raise RuntimeError(f"Supabase {e.code}: {detalhe}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"Supabase inacessível: {e.reason}") from e
        return json.loads(bruto) if bruto else None

    def inserir(self, linha: dict) -> dict:
        linha = dict(linha)
        linha.setdefault("id", uuid.uuid4().hex)
        linha.setdefault("status", "na_estante")
        linha.setdefault("achados", 0)
        linha.setdefault("criado_em", _agora())
        if not linha.get("trecho") and linha.get("texto"):
            linha["trecho"] = linha["texto"][:400]
        res = self._req("POST", self.tabela, [linha], "return=representation")
        return res[0] if res else linha

    def listar(self, caso: Optional[str] = None,
               acervo: Optional[str] = None) -> list[dict]:
        filtro = f"&caso=eq.{urllib.parse.quote(caso)}" if caso else ""
        if acervo:
            filtro += f"&acervo=eq.{urllib.parse.quote(acervo)}"
        colunas = ("id,caso,nome_arquivo,titulo,tipo,papel,autor,"
                   "data_documento,data_fato,trecho,triagem,temas,acervo,"
                   "origem_id,status,achados,criado_em,analisado_em")
        return self._req(
            "GET", f"{self.tabela}?select={colunas}{filtro}&order=criado_em.asc"
        ) or []

    def obter(self, doc_id: str) -> Optional[dict]:
        res = self._req("GET", f"{self.tabela}?id=eq.{urllib.parse.quote(doc_id)}&select=*")
        return res[0] if res else None

    def atualizar(self, doc_id: str, campos: dict) -> Optional[dict]:
        res = self._req("PATCH", f"{self.tabela}?id=eq.{urllib.parse.quote(doc_id)}",
                        campos, "return=representation")
        return res[0] if res else None

    def remover(self, doc_id: str) -> bool:
        self._req("DELETE", f"{self.tabela}?id=eq.{urllib.parse.quote(doc_id)}")
        return True

    def marcar_analisado(self, doc_id: str, achados: int) -> None:
        self.atualizar(doc_id, {"status": "analisado", "achados": achados,
                                "analisado_em": _agora()})

    def disponivel(self) -> tuple[bool, str]:
        try:
            self._req("GET", f"{self.tabela}?select=id&limit=1")
            return True, f"supabase:{self.url}"
        except RuntimeError as e:
            return False, str(e)


def abrir_catalogo(caminho: Optional[str | Path] = None) -> Catalogo:
    url = os.environ.get("SUPABASE_URL", "").strip()
    chave = (os.environ.get("SUPABASE_KEY")
             or os.environ.get("SUPABASE_SERVICE_KEY")
             or os.environ.get("SUPABASE_ANON_KEY") or "").strip()
    if url and chave:
        return SupabaseCatalogo(url, chave,
                                os.environ.get("SUPABASE_TABELA", "documentos"))
    if caminho is None:
        caminho = Path(__file__).resolve().parents[2] / "ui" / "catalogo.db"
    return SQLiteCatalogo(caminho)


# ------------------------------------------------------------ fluxo

def catalogar(cat: Catalogo, caso: str, nome: str, dados: bytes,
              tipo: Optional[str] = None, titulo: str = "",
              autor: str = "", data_documento: Optional[str] = None,
              dono: str = "") -> dict:
    """Recebe o arquivo cru, extrai, tria e põe na estante, marcando o dono."""
    texto, avisos = extrair_texto(nome, dados)
    tri = triar(nome, texto, tipo, titulo, autor)
    tri["avisos"] = avisos + tri["avisos"]
    tri["dono"] = dono
    tri["publico"] = False
    if not titulo:
        titulo = Path(nome).stem.replace("_", " ").replace("-", " ").strip()
    return cat.inserir({
        "caso": caso,
        "nome_arquivo": nome,
        "titulo": titulo,
        "tipo": tri["tipo_sugerido"] if tri["tipo_sugerido"] != "indefinido" else (tipo or ""),
        "papel": tri["papel_sugerido"] or "",
        "autor": autor,
        "data_documento": data_documento,
        "texto": texto,
        "triagem": tri,
        "temas": [t for t, _ in temas_texto(texto)[:3]],
        "acervo": "pessoal",
        "status": "na_estante",
    })


def _tipos_fato() -> tuple:
    from .acervo_real import TIPOS_FATO
    return TIPOS_FATO


def garantir_biblioteca(cat: Catalogo, caminho: str | Path) -> int:
    """Carrega o acervo curado uma vez, se ainda não estiver na estante."""
    if cat.listar(acervo="pracinha"):
        return 0
    path = Path(caminho)
    if not path.exists():
        return 0
    dados = json.loads(path.read_text("utf-8"))
    total = 0
    for item in dados.get("documentos", []):
        texto = item.get("texto", "")
        tri = triar(item.get("nome_arquivo") or item.get("titulo", "documento"),
                    texto, item.get("tipo"), item.get("titulo", ""),
                    item.get("autor", ""))
        tri["fonte"] = item.get("fonte") or dados.get("fonte", "acervo Pracinha")
        if item.get("url"):
            tri["url"] = item["url"]
        if item.get("fonte"):
            tri["avisos"] = list(tri.get("avisos", [])) + [
                f"documento público coletado — fonte: {item['fonte']}"]
        else:
            tri["avisos"] = list(tri.get("avisos", [])) + [
                "documento de exemplo do acervo Pracinha — não é peça real"]
        cat.inserir({
            "caso": "",
            "nome_arquivo": item.get("nome_arquivo") or f"{item['id']}.txt",
            "titulo": item.get("titulo", ""),
            "tipo": item.get("tipo", ""),
            "papel": item.get("papel") or tri.get("papel_sugerido") or "",
            "autor": item.get("autor", ""),
            "data_documento": item.get("data_documento"),
            "texto": texto,
            "triagem": tri,
            "temas": [t for t, _ in temas_texto(texto)[:3]],
            "acervo": ("fatos" if item.get("fonte")
                       and item.get("tipo") in _tipos_fato() else "pracinha"),
            "status": "na_estante",
        })
        total += 1
    return total


def copiar_para_caso(cat: Catalogo, doc_id: str, caso: str) -> dict:
    """Leva um documento do acervo curado para a biblioteca pessoal do caso."""
    origem = cat.obter(doc_id)
    if origem is None:
        raise ValueError("documento não encontrado")
    if origem.get("acervo") != "pracinha" and origem.get("caso") == caso:
        return origem
    return cat.inserir({
        "caso": caso,
        "nome_arquivo": origem.get("nome_arquivo"),
        "titulo": origem.get("titulo"),
        "tipo": origem.get("tipo"),
        "papel": origem.get("papel"),
        "autor": origem.get("autor"),
        "data_documento": origem.get("data_documento"),
        "data_fato": origem.get("data_fato"),
        "texto": origem.get("texto"),
        "triagem": origem.get("triagem"),
        "temas": origem.get("temas"),
        "acervo": "pessoal",
        "origem_id": origem.get("id"),
        "status": "na_estante",
    })


def analisar_selecionados(cat: Catalogo, est: Esteira,
                          ids: list[str]) -> list[dict]:
    """Leva os documentos escolhidos para a esteira, na ordem da estante."""
    linhas = [x for x in (cat.obter(i) for i in ids) if x]
    linhas.sort(key=lambda x: x.get("criado_em") or "")
    saida = []
    for linha in linhas:
        if linha.get("status") == "analisado":
            saida.append({"catalogo_id": linha["id"], "ignorado": "já analisado"})
            continue
        doc_id = f"doc_{len(est.docs) + 1:02d}"
        doc = Documento.from_dict({
            "id": doc_id,
            "tipo": linha.get("tipo") or "outro",
            "papel": linha.get("papel") or "INDEFINIDO",
            "titulo": linha.get("titulo") or linha.get("nome_arquivo") or "",
            "autor": linha.get("autor") or "",
            "data_documento": linha.get("data_documento"),
            "data_fato": linha.get("data_fato"),
            "texto": linha.get("texto") or "",
            "metadados": {"catalogo_id": linha["id"]},
        })
        rel = est.processar(doc)
        cat.marcar_analisado(linha["id"], len(rel.achados))
        nuvem.registrar_leitura(
            linha["id"], est.caso_id, doc_id,
            categoria=(linha.get("triagem") or {}).get("tipo") or linha.get("tipo"),
            papel=linha.get("papel"), achados=len(rel.achados))
        saida.append({"catalogo_id": linha["id"], "doc": doc_id,
                      "achados": len(rel.achados)})
    return saida


# ------------------------------------------------------------ fatos (rigor)

def _data_ok(texto: str) -> bool:
    texto = (texto or "").strip()
    return bool(re.fullmatch(r"\d{2}/\d{2}/\d{4}", texto)
                or re.fullmatch(r"\d{4}", texto))


def propor_fato(cat: Catalogo, dados: dict, dono: str,
                orcid: str = "") -> dict:
    """Fato histórico com fonte e citação. Sem os dois, não entra.

    A citação precisa existir no documento citado — é o que separa fato de
    opinião. Fonte em documento da estante verifica na hora; fonte externa
    entra como proposta e espera conferência.
    """
    from . import orcid as cracha

    if not cracha.valido(orcid):
        raise ValueError("fato exige autor identificado: informe seu ORCID "
                         "(16 dígitos, o último é conferido)")
    titulo = " ".join((dados.get("titulo") or "").split())
    fonte = (dados.get("fonte") or "").strip()
    citacao = " ".join((dados.get("citacao") or "").split())
    data = (dados.get("data") or "").strip()
    if len(titulo) < 15:
        raise ValueError("o fato precisa de um enunciado com 15 caracteres ou mais")
    if not _data_ok(data):
        raise ValueError("data do fato em dd/mm/aaaa ou aaaa")
    if len(citacao) < 40:
        raise ValueError("a citação precisa de 40 caracteres ou mais — é a prova")
    if not (fonte.startswith("http://") or fonte.startswith("https://")
            or fonte.startswith("documento:")):
        raise ValueError("fonte: link http(s) ou 'documento:<id>' da estante")

    doc_id = fonte.split(":", 1)[1] if fonte.startswith("documento:") else ""
    citado = cat.obter(doc_id) if doc_id else None
    if doc_id and not citado:
        raise ValueError("documento citado não está na estante")

    alvo = normalizar(citacao)
    verificado = bool(citado) and alvo in normalizar(citado.get("texto") or "")
    if citado and not verificado:
        raise ValueError("a citação não aparece no documento citado — "
                         "copie o trecho como está lá")

    for existente in cat.listar(acervo="fatos"):
        if (normalizar(existente.get("titulo") or "") == normalizar(titulo)
                and (existente.get("data_documento") or "") == data):
            raise ValueError("este fato já está no acervo")

    tri = {"dono": dono, "publico": True, "fonte": fonte, "citacao": citacao,
           "status_fato": "verificado" if verificado else "proposto",
           "orcid": cracha.normalizar(orcid), "proposto_em": _agora()}
    if citado:
        tri["documento_id"] = doc_id
    return cat.inserir({
        "caso": "fatos",
        "nome_arquivo": "",
        "titulo": titulo,
        "tipo": "fato",
        "papel": "A",
        "autor": dono,
        "data_documento": data,
        "texto": citacao,
        "triagem": tri,
        "temas": [dados["tema"]] if dados.get("tema") else [],
        "acervo": "fatos",
        "status": "analisado" if verificado else "na_estante",
    })


# ------------------------------------------------------------ dono e publicação

def _triagem(doc: dict) -> dict:
    tri = doc.get("triagem") or {}
    if isinstance(tri, str):
        try:
            tri = json.loads(tri)
        except Exception:
            tri = {}
    return tri if isinstance(tri, dict) else {}


def dono_de(doc: dict) -> str:
    return str(_triagem(doc).get("dono") or "")


def publico_de(doc: dict) -> bool:
    return bool(_triagem(doc).get("publico"))


def visivel(docs: list[dict], acervo: str, meu: str) -> list[dict]:
    """Cada acervo tem uma regra de quem vê o quê."""
    if acervo == "pessoal":
        return [d for d in docs if dono_de(d) in (meu, "")]
    if acervo == "pracinha":
        return [d for d in docs if publico_de(d) or dono_de(d) in ("", "sistema")]
    return docs


def publicar(cat: Catalogo, doc_id: str, meu: str) -> dict:
    doc = cat.obter(doc_id)
    if not doc:
        raise KeyError("documento não encontrado")
    if dono_de(doc) != meu:
        raise PermissionError("este documento não é seu")
    tri = _triagem(doc)
    tri["publico"] = True
    tri["ofertado_em"] = _agora()
    return cat.atualizar(doc_id, {"acervo": "pracinha", "triagem": tri})


def despublicar(cat: Catalogo, doc_id: str, meu: str) -> dict:
    doc = cat.obter(doc_id)
    if not doc:
        raise KeyError("documento não encontrado")
    if dono_de(doc) != meu:
        raise PermissionError("este documento não é seu")
    tri = _triagem(doc)
    tri["publico"] = False
    return cat.atualizar(doc_id, {"acervo": "pessoal", "triagem": tri})


def adotar(cat: Catalogo, anon_id: str, conta_id: str) -> int:
    """Leva para a conta nova tudo que o anônimo tinha guardado."""
    quantos = 0
    for doc in cat.listar(acervo="pessoal"):
        if dono_de(doc) != anon_id:
            continue
        tri = _triagem(doc)
        tri["dono"] = conta_id
        cat.atualizar(doc["id"], {"triagem": tri})
        quantos += 1
    return quantos


def apagar_de_anonimos(cat: Catalogo, anon_ids: list[str]) -> int:
    """Some com o que ficou de quem nunca criou conta. O que é público fica."""
    alvos = set(anon_ids)
    if not alvos:
        return 0
    quantos = 0
    from . import armazenamento

    for doc in cat.listar():
        if dono_de(doc) in alvos and not publico_de(doc):
            arquivo = _triagem(doc).get("arquivo") or ""
            if cat.remover(doc["id"]):
                if arquivo:
                    armazenamento.apagar(arquivo)
                quantos += 1
    return quantos


# ------------------------------------------------------------ CLI

def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="pracinha.catalogo",
                                 description="Estante de documentos Pracinha")
    ap.add_argument("--caso", default="acervo")
    ap.add_argument("--importar", nargs="*", default=[])
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--schema", action="store_true")
    ap.add_argument("--db", default=None)
    args = ap.parse_args(argv)

    if args.schema:
        sql = (Path(__file__).resolve().parents[2] / "sql" /
               "supabase_schema.sql")
        print(sql.read_text("utf-8") if sql.exists() else SCHEMA_SQLITE)
        return 0

    cat = abrir_catalogo(args.db)
    if args.status:
        ok, onde = cat.disponivel()
        print(f"backend: {cat.backend} · {'ok' if ok else 'indisponível'} · {onde}")
        return 0 if ok else 1

    for caminho in args.importar:
        p = Path(caminho)
        linha = catalogar(cat, args.caso, p.name, p.read_bytes())
        tri = linha["triagem"]
        print(f"{linha['id']}  {p.name}  tipo={tri['tipo_sugerido']} "
              f"({tri['confianca']})  tema={tri['tema']}  papel={tri['papel_sugerido']}")

    if args.listar or not args.importar:
        for linha in cat.listar(args.caso):
            tri = linha.get("triagem") or {}
            print(f"{linha['id'][:8]}  [{linha['status']}]  "
                  f"{linha.get('titulo') or linha.get('nome_arquivo')}  "
                  f"tipo={linha.get('tipo')}  tema={(tri.get('tema'))}  "
                  f"achados={linha.get('achados')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
