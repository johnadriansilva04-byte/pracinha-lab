"""Acervo real: documentos públicos trazidos da internet para a estante.

Duas fontes, ambas de texto livre e com atribuição:
  * Wikisource (pt) — documentos primários: leis, decretos, cartas, alvarás,
    tratados, constituições, regimentos, portarias, avisos;
  * Wikipédia (pt) — verbetes, que entram como relato (o que a enciclopédia
    declara, com as fontes que ela cita).

O coletor é deliberadamente simples: enumera páginas, filtra por título,
baixa o texto, limpa a marcação wiki e devolve documentos no formato da
estante. Grava um retrato em JSON para o servidor semear sem rede no boot.

Uso:
    python -m pracinha.acervo_real --fonte wikisource --limite 200
    python -m pracinha.acervo_real --fonte wikipedia --limite 300
    python -m pracinha.acervo_real --fonte ambas --limite 500 --saida ui/acervo/acervo_real.json
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterable, Optional

UA = {"User-Agent": "PracinhaLab/1.0 (acervo documental de pesquisa; "
                    "https://github.com/pracinha-lab) python-urllib/3"}
WIKISOURCE = "https://pt.wikisource.org/w/api.php"
WIKIPEDIA = "https://pt.wikipedia.org/w/api.php"

# títulos que são documento, não verbete de enciclopédia
PREFIXOS_DOCUMENTO = (
    "Lei ", "Lei n", "Decreto", "Decreto-Lei", "Decreto-lei", "Portaria",
    "Resolução", "Resolucao", "Carta ", "Alvará", "Alvara", "Tratado",
    "Constituição", "Constituicao", "Regimento", "Aviso", "Circular",
    "Edital", "Instrução", "Instrucao", "Provimento", "Estatuto",
    "Convenção", "Convencao", "Acordo", "Protocolo", "Ato ",
)

# registros primários: o documento declara o fato, não o interpreta
TIPOS_FATO = ("lei", "decreto", "decreto-lei", "portaria", "resolução",
              "carta", "alvará", "tratado", "constituição", "regimento",
              "aviso", "circular", "edital", "instrução", "provimento",
              "estatuto", "convenção", "acordo", "protocolo", "ato",
              "certidão", "laudo")

TIPO_POR_PREFIXO = (
    ("Constitui", "constituição"), ("Lei", "lei"), ("Decreto", "decreto"),
    ("Portaria", "portaria"), ("Resolução", "resolução"),
    ("Resolucao", "resolução"), ("Carta", "carta"), ("Alvará", "alvará"),
    ("Alvara", "alvará"), ("Tratado", "tratado"), ("Regimento", "regimento"),
    ("Aviso", "aviso"), ("Circular", "circular"), ("Edital", "edital"),
    ("Instrução", "instrução"), ("Instrucao", "instrução"),
    ("Provimento", "provimento"), ("Estatuto", "estatuto"),
    ("Convenção", "convenção"), ("Convencao", "convenção"),
    ("Acordo", "acordo"), ("Protocolo", "protocolo"), ("Ato", "ato"),
)

TERMOS_WIKIPEDIA = (
    "Força Expedicionária Brasileira", "eugenia no Brasil",
    "ditadura militar brasileira", "reforma agrária no Brasil",
    "direitos humanos no Brasil", "escravidão no Brasil",
    "imigração italiana no Brasil", "Campanha da Legalidade",
    "Revolta da Vacina", "Guerra do Paraguai", "Lei Áurea",
    "Constituição brasileira de 1988", "AI-5", "DOPS",
    "Serviço Nacional de Informações", "censura no Brasil",
    "movimento sindical brasileiro", "Questão Militar",
    "Revolução de 1930", "Estado Novo", "tenentismo",
    "Canudos", "Revolta da Chibata", "balaiada",
    "Revolta dos Malês", "abolição da escravatura",
    "imigração japonesa no Brasil", "Coluna Prestes", "Intentona Comunista",
    " guerrilha do Araguaia", "Operação Condor", "Lei de Anistia",
    "Constituição brasileira de 1946", "Constituição brasileira de 1937",
    "Código Civil brasileiro", "Código Penal brasileiro",
    "Consolidação das Leis do Trabalho", "reforma trabalhista de 2017",
    "Previdência Social no Brasil", "SUS", "Reforma Sanitária",
    "movimento negro no Brasil", "Frente Negra Brasileira",
    "Teatro Municipal de São Paulo", "Semana de Arte Moderna",
    "modernismo brasileiro", "cangaço", "Lampião",
    "Guerra de Canudos", "Revolta Federalista", "Revolução Farroupilha",
    "Guerra dos Farrapos", "Revolta Praieira", "Confederação do Equador",
    "Inconfidência Mineira", "Conjuração Baiana",
    "ditadura de Getúlio Vargas", "populismo no Brasil",
    "milagre econômico brasileiro", "Plano Real", "hiperinflação no Brasil",
    "privatização no Brasil", "Petrobras", "Vale S.A.",
    "desastre de Mariana", "rompimento de barragem em Brumadinho",
    "violência policial no Brasil", "massacre do Carandiru",
    "massacre de Eldorado dos Carajás", "Comissão Nacional da Verdade",
    "Lei Maria da Penha", "racismo no Brasil", "cotas raciais no Brasil",
    "educação no Brasil", "analfabetismo no Brasil",
    "saúde pública no Brasil", "epidemia de dengue no Brasil",
    "pandemia de COVID-19 no Brasil", "fome no Brasil",
    "desigualdade social no Brasil", "trabalho escravo contemporâneo",
    "povos indígenas do Brasil", "demarcação de terras indígenas",
    "quilombolas", "religiões afro-brasileiras",
)


_ULTIMA_CHAMADA = [0.0]
INTERVALO = 1.5


def _api(base: str, params: dict, tentativas: int = 6) -> dict:
    params = {**params, "format": "json", "formatversion": "2"}
    url = base + "?" + urllib.parse.urlencode(params)
    espera = (0.0, 10, 25, 45, 70, 100)
    for i in range(tentativas):
        pausa = INTERVALO - (time.time() - _ULTIMA_CHAMADA[0])
        if pausa > 0:
            time.sleep(pausa)
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=45) as r:
                _ULTIMA_CHAMADA[0] = time.time()
                return json.load(r)
        except urllib.error.HTTPError as e:
            _ULTIMA_CHAMADA[0] = time.time()
            if e.code in (429, 503) and i < tentativas - 1:
                print(f"    {e.code}: aguardando {espera[i+1]}s")
                time.sleep(espera[i + 1])
                continue
            raise
        except Exception:
            if i == tentativas - 1:
                raise
            time.sleep(5 * (i + 1))
    return {}


PREFIXOS_BUSCA = ("Lei", "Decreto", "Portaria", "Resolução", "Resolucao",
                  "Carta", "Alvará", "Alvara", "Tratado", "Constituição",
                  "Constituicao", "Regimento", "Aviso", "Circular", "Edital",
                  "Instrução", "Instrucao", "Provimento", "Estatuto",
                  "Convenção", "Convencao", "Acordo", "Protocolo")

# prefixos que também nomeiam obra literária: exigem ano no título
EXIGE_ANO = ("Acordo", "Carta", "Ato", "Protocolo")


def _paginas_wikisource(limite: int) -> list[str]:
    titulos: list[str] = []
    vistos: set[str] = set()
    for prefixo in PREFIXOS_BUSCA:
        if len(titulos) >= limite:
            break
        continuar = None
        while len(titulos) < limite:
            params = {"action": "query", "list": "allpages", "apnamespace": "0",
                      "aplimit": "500", "apprefix": prefixo,
                      "apfilterredir": "nonredirects"}
            if continuar:
                params["apcontinue"] = continuar
            d = _api(WIKISOURCE, params)
            paginas = d.get("query", {}).get("allpages", [])
            if not paginas:
                break
            for p in paginas:
                t = p["title"]
                if "/" in t or t in vistos or not t.startswith(prefixo):
                    continue
                if prefixo in EXIGE_ANO and not _ano_do_titulo(t):
                    continue
                vistos.add(t)
                titulos.append(t)
                if len(titulos) >= limite:
                    break
            continuar = d.get("continue", {}).get("apcontinue")
            if not continuar:
                break
            time.sleep(0.8)
        print(f"  {prefixo}: {len(titulos)} título(s) até agora", flush=True)
        time.sleep(0.8)
    return titulos


def _limpar_wiki(texto: str) -> str:
    texto = re.sub(r"<ref[^>]*?/>", "", texto)
    texto = re.sub(r"<ref[^>]*>.*?</ref>", "", texto, flags=re.S)
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S)
    texto = re.sub(r"\{\{[^{}]*\}\}", "", texto)
    for _ in range(3):
        texto = re.sub(r"\{\{[^{}]*\}\}", "", texto)
    texto = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", texto)
    texto = re.sub(r"\[https?://\S+\s*([^\]]*)\]", r"\1", texto)
    texto = re.sub(r"'{2,}", "", texto)
    texto = re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"\1", texto, flags=re.M)
    texto = re.sub(r"^\s*[|!{}].*$", "", texto, flags=re.M)
    texto = re.sub(r"<[^>]+>", "", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def _baixar_wikisource(titulos: list[str]) -> dict[str, str]:
    saida: dict[str, str] = {}
    for i in range(0, len(titulos), 20):
        lote = titulos[i:i + 20]
        d = _api(WIKISOURCE, {
            "action": "query", "prop": "revisions", "rvprop": "content",
            "rvslots": "main", "titles": "|".join(lote)})
        for p in d.get("query", {}).get("pages", []):
            revs = p.get("revisions") or []
            if not revs:
                continue
            bruto = revs[0].get("slots", {}).get("main", {}).get("content", "")
            texto = _limpar_wiki(bruto)
            if len(texto) >= 400:
                saida[p["title"]] = texto[:40000]
        print(f"  baixados {len(saida)}/{len(titulos)}", flush=True)
        time.sleep(1.0)
    return saida


def _tipo_do_titulo(titulo: str) -> str:
    for prefixo, tipo in TIPO_POR_PREFIXO:
        if titulo.startswith(prefixo):
            return tipo
    return "documento"


def _ano_do_titulo(titulo: str) -> Optional[str]:
    m = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", titulo)
    return m.group(1) if m else None


def documentos_wikisource(limite: int) -> list[dict]:
    titulos = _paginas_wikisource(limite)
    textos = _baixar_wikisource(titulos)
    docs = []
    for titulo, texto in textos.items():
        docs.append({
            "id": "ws_" + re.sub(r"[^a-z0-9]+", "_", titulo.lower())[:80],
            "nome_arquivo": re.sub(r"[^A-Za-z0-9]+", "_", titulo)[:80] + ".txt",
            "titulo": titulo,
            "tipo": _tipo_do_titulo(titulo),
            "autor": "Wikisource (pt)",
            "data_documento": _ano_do_titulo(titulo),
            "texto": texto,
            "fonte": "Wikisource (pt) — texto livre",
            "url": "https://pt.wikisource.org/wiki/" + urllib.parse.quote(
                titulo.replace(" ", "_")),
        })
    return docs


def _paginas_wikipedia(limite: int) -> list[str]:
    titulos: list[str] = []
    vistos = set()
    por_termo = max(4, limite // max(1, len(TERMOS_WIKIPEDIA)) + 4)
    for termo in TERMOS_WIKIPEDIA:
        if len(titulos) >= limite:
            break
        d = _api(WIKIPEDIA, {"action": "query", "list": "search",
                             "srsearch": termo, "srnamespace": "0",
                             "srlimit": str(min(50, por_termo))})
        for r in d.get("query", {}).get("search", []):
            t = r["title"]
            if t not in vistos:
                vistos.add(t)
                titulos.append(t)
                if len(titulos) >= limite:
                    break
        time.sleep(1.0)
    return titulos


def _baixar_wikipedia(titulos: list[str]) -> dict[str, str]:
    saida: dict[str, str] = {}
    for i in range(0, len(titulos), 10):
        lote = titulos[i:i + 10]
        d = _api(WIKIPEDIA, {"action": "query", "prop": "extracts",
                             "explaintext": "1", "exlimit": "max",
                             "titles": "|".join(lote)})
        for p in d.get("query", {}).get("pages", []):
            texto = (p.get("extract") or "").strip()
            if len(texto) >= 1200:
                saida[p["title"]] = texto[:40000]
        print(f"  baixados {len(saida)}/{len(titulos)}", flush=True)
        time.sleep(1.0)
    return saida


def documentos_wikipedia(limite: int) -> list[dict]:
    titulos = _paginas_wikipedia(limite)
    textos = _baixar_wikipedia(titulos)
    docs = []
    for titulo, texto in textos.items():
        docs.append({
            "id": "wp_" + re.sub(r"[^a-z0-9]+", "_", titulo.lower())[:80],
            "nome_arquivo": re.sub(r"[^A-Za-z0-9]+", "_", titulo)[:80] + ".txt",
            "titulo": titulo,
            "tipo": "verbete enciclopédico",
            "autor": "Wikipédia (pt)",
            "data_documento": None,
            "texto": texto,
            "fonte": "Wikipédia (pt) — CC BY-SA",
            "url": "https://pt.wikipedia.org/wiki/" + urllib.parse.quote(
                titulo.replace(" ", "_")),
        })
    return docs


def coletar(fonte: str = "ambas", limite: int = 200,
            excluir: Iterable[str] = ()) -> list[dict]:
    ja = set(excluir)
    docs: list[dict] = []
    if fonte in ("wikisource", "ambas"):
        docs += [d for d in documentos_wikisource(
            limite if fonte == "wikisource" else limite // 2) if d["id"] not in ja]
    if fonte in ("wikipedia", "ambas"):
        docs += [d for d in documentos_wikipedia(
            limite if fonte == "wikipedia" else limite // 2) if d["id"] not in ja]
    vistos, unicos = set(), []
    for d in docs:
        if d["id"] in vistos or not d["texto"]:
            continue
        vistos.add(d["id"])
        unicos.append(d)
    return unicos


def _linhas(documentos: Iterable[dict], acervo: str) -> list[dict]:
    import uuid

    from .catalogo import temas_texto, triar

    linhas = []
    for item in documentos:
        tri = triar(item.get("nome_arquivo") or item["titulo"], item["texto"],
                    item.get("tipo"), item.get("titulo", ""),
                    item.get("autor", ""))
        tri["fonte"] = item.get("fonte", "")
        tri["url"] = item.get("url", "")
        destino = "fatos" if item.get("tipo") in TIPOS_FATO else acervo
        linhas.append({
            "id": uuid.uuid4().hex,
            "caso": "",
            "nome_arquivo": item["nome_arquivo"],
            "titulo": item["titulo"],
            "tipo": item.get("tipo", ""),
            "papel": tri.get("papel_sugerido") or "",
            "autor": item.get("autor", ""),
            "data_documento": item.get("data_documento"),
            "texto": item["texto"],
            "trecho": item["texto"][:400],
            "triagem": tri,
            "temas": [t for t, _ in temas_texto(item["texto"])[:3]],
            "acervo": destino,
            "status": "na_estante",
        })
    return linhas


def semear(cat, documentos: Iterable[dict], acervo: str = "pracinha",
           lote: int = 25) -> int:
    linhas = _linhas(documentos, acervo)
    if getattr(cat, "backend", "") == "supabase":
        total = 0
        for i in range(0, len(linhas), lote):
            cat._req("POST", cat.tabela, linhas[i:i + lote], "return=minimal")
            total += len(linhas[i:i + lote])
            print(f"  gravados {total}/{len(linhas)}", flush=True)
        return total
    for linha in linhas:
        cat.inserir(linha)
    return len(linhas)


def main() -> None:
    ap = argparse.ArgumentParser(description="coleta documentos públicos reais")
    ap.add_argument("--fonte", choices=["wikisource", "wikipedia", "ambas"],
                    default="ambas")
    ap.add_argument("--limite", type=int, default=200)
    ap.add_argument("--saida", default="")
    ap.add_argument("--excluir", default="", help="JSON anterior para não repetir")
    ap.add_argument("--juntar", action="store_true",
                    help="acrescenta ao arquivo de saída em vez de substituir")
    args = ap.parse_args()

    anteriores: list[dict] = []
    if args.juntar and args.saida and Path(args.saida).exists():
        anteriores = json.loads(Path(args.saida).read_text("utf-8")).get("documentos", [])
    if args.excluir and Path(args.excluir).exists():
        anteriores += json.loads(Path(args.excluir).read_text("utf-8")).get("documentos", [])
    vistos = {d["id"] for d in anteriores}

    docs = anteriores + coletar(args.fonte, args.limite, vistos)
    print(f"{len(docs)} documento(s) coletado(s)")
    for d in docs[:5]:
        print(f"  - {d['titulo'][:70]} | {len(d['texto'])} chars")
    if args.saida:
        alvo = Path(args.saida)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(json.dumps({"documentos": docs}, ensure_ascii=False),
                        encoding="utf-8")
        print("gravado em", alvo)


if __name__ == "__main__":
    main()
