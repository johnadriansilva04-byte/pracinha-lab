"""Servidor local do Laboratório Pracinha — zero dependências (só stdlib).

Páginas: / (simulador), /live (cidade ao vivo), /esteira (auditoria),
/catalogo (porta de recepção e estante de documentos).
A estante usa Supabase quando SUPABASE_URL/SUPABASE_KEY existem; senão SQLite.
"""

import json
import os
import re
import sys
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sim_service
from pracinha import nuvem, armazenamento, calibracao, catalogo as estante
from pracinha import pipeline
from pracinha import orcid as cracha
from pracinha.contas import Contas
from pracinha.catalogo import (abrir_catalogo, analisar_selecionados, catalogar,
                               copiar_para_caso, garantir_biblioteca)
from pracinha.dossie import comparar, dossie_markdown
from pracinha.extrair import normalizar
from pracinha.macro import confrontar as confrontar_macro
from pracinha.relatorio import pesquisa_completa as relatorio_completo
from pracinha.relatorio import rascunho as rascunho_relatorio
from pracinha.scanner import PADROES, Documento, Esteira, texto_final

BASE = Path(__file__).resolve().parent
# O código mora em BASE (somente leitura em hospedagem serverless); o que a
# aplicação escreve (contas, estante, casos) mora em DADOS.
DADOS = Path(os.environ.get("PRACINHA_DADOS", str(BASE)))
DADOS.mkdir(parents=True, exist_ok=True)
CONTAS = Contas(DADOS / "contas.db")
COOKIE = "pracinha"


def _carregar_env(caminho: Path) -> None:
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


_carregar_env(BASE / ".env")
EST_DIR = DADOS / "esteira"
EXEMPLOS = BASE / "exemplos" / "esteira_exemplos.json"
ESTEIRAS: dict[str, Esteira] = {}
PESQUISA = DADOS / "pesquisa.json"
CATALOGO = None
# função serverless do Vercel corta o corpo do pedido em 4,5 MB
LIMITE_UPLOAD = (4 * 1024 * 1024 if os.environ.get("VERCEL")
                 else 25 * 1024 * 1024)


def _slug(valor: str) -> str:
    limpo = "".join(c for c in valor.lower() if c.isalnum() or c in "_-")
    return limpo or "caso"


def _cat():
    global CATALOGO
    if CATALOGO is None:
        CATALOGO = abrir_catalogo(DADOS / "catalogo.db")
        try:
            garantir_biblioteca(CATALOGO, BASE / "acervo" / "acervo_real.json")
        except Exception as e:
            print(f"biblioteca: {e}")
    return CATALOGO


def _pesquisa() -> dict:
    if PESQUISA.exists():
        try:
            dados = json.loads(PESQUISA.read_text("utf-8"))
        except Exception:
            dados = {}
    else:
        dados = {}
    dados.setdefault("pergunta", "")
    dados.setdefault("fatos", [])
    dados.setdefault("confirmados", [])
    return dados


def _salvar_pesquisa(pergunta: str, fatos: list[dict],
                     confirmados: list[dict] | None = None) -> dict:
    dados = {"pergunta": pergunta, "fatos": fatos,
             "confirmados": confirmados if confirmados is not None else []}
    PESQUISA.write_text(json.dumps(dados, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    return dados


def _distribuir(dados: dict) -> list[str]:
    """Leva a declaração macro a todos os casos: fato e pergunta descem."""
    tocados = []
    for est in _todos_casos():
        nova = Esteira(est.caso_id, est.tese or dados["pergunta"])
        nova.fatos_macro = list(dados["fatos"])
        for doc in est.docs:
            nova.processar(Documento.from_dict(doc.to_dict()))
        ESTEIRAS[est.caso_id] = nova
        _salvar(nova)
        tocados.append(est.caso_id)
    return tocados

PAPEL_CURTO = {"A": "registro primário", "B1": "tese da parte",
               "B2": "manifestação do órgão", "D": "decisão"}


def _curto(texto: str, limite: int = 64) -> str:
    t = " ".join(str(texto or "").split())
    return t if len(t) <= limite else t[:limite].rstrip() + "…"


NIVEL_DA_SEVERIDADE = {"alta": "vermelha", "media": "laranja",
                       "baixa": "amarela", "observacao": "amarela"}


def _primeiro(itens, vazio: str) -> str:
    return itens[0] if itens else vazio


def _nivel_do_trecho(texto: str, achados, casar: bool = True) -> str | None:
    """Se o achado está ancorado nesta fala, a bola muda de cor ao dizê-la."""
    chave = " ".join(str(texto).split())[:40].lower()
    if not chave:
        return None
    for a in achados:
        trecho = " ".join((a.local.trecho or "").split())[:40].lower()
        if trecho and (trecho == chave or trecho in chave or chave in trecho):
            return NIVEL_DA_SEVERIDADE.get(a.severidade)
        campo = (a.metadados or {}).get("campo") or ""
        if casar and len(campo) > 3 and campo in normalizar(texto).lower():
            return NIVEL_DA_SEVERIDADE.get(a.severidade)
    return None


def _fala(rotulo: str, texto: str, achados, casar: bool = True,
          limite: int = 52) -> dict:
    return {"t": f"{rotulo}: " + _curto(texto, limite),
            "nivel": _nivel_do_trecho(texto, achados, casar)}


def _nucleo(tese: str) -> str:
    base = re.sub(r"^\s*(provar|comprovar|demonstrar|mostrar)\s+que\s+",
                  "", tese or "", flags=re.I)
    return base.strip().rstrip("?.!").strip()


def _gancho(doc, nucleo: str = "", extra: str = "") -> str:
    """O trecho do próprio documento que a pergunta vai testar."""
    itens = [f"{r.campo}: {r.valor}" for r in (getattr(doc, "registros", None) or [])]
    itens += [a.texto for a in (getattr(doc, "alegacoes", None) or [])]
    itens += [f.texto for f in (getattr(doc, "fatos", None) or [])]
    if not itens:
        return extra
    raizes = {normalizar(t)[:6] for t in nucleo.split() if len(t) > 4}
    for item in itens:
        if raizes & {normalizar(t)[:6] for t in item.split() if len(t) > 4}:
            return item
    return itens[0]


def pergunta_do_documento(doc, tese: str, extra: str = "") -> str:
    """A pergunta daquele documento: o alvo do caso testado no que ele traz."""
    nucleo = _nucleo(tese) or "o caso"
    titulo = (doc.titulo or doc.tipo or "documento").strip().lower()
    artigo = "a" if titulo.endswith(("a", "cao", "sao", "ao", "ade", "gem")) else "o"
    verbo = {"A": "prova", "B1": "sustenta", "B2": "responde",
             "D": "decide"}.get(doc.papel, "acrescenta")
    gancho = _gancho(doc, nucleo, extra)
    if gancho:
        return (f"{artigo} {titulo} {verbo}: {nucleo}? "
                f"(nele: {_curto(gancho, 42)})")
    return f"{artigo} {titulo} {verbo}: {nucleo}?"


def linha_producao(est: Esteira) -> dict:
    """O que a esteira descobre, documento por documento, em frases curtas."""
    replay = Esteira(est.caso_id, est.tese)
    replay.fatos_macro = list(est.fatos_macro)
    docs = []
    for doc in est.docs:
        rel = replay.processar(Documento.from_dict(doc.to_dict()))
        f = rel.formula or {}
        tese = est.tese if est.tese else "sem tese declarada"
        frases = [
            _fala("A", _primeiro(f.get("A"), "sem fato registrado"), rel.achados),
            _fala("B¹", _primeiro(f.get("B1"), tese), rel.achados),
            _fala("B₂", _primeiro(f.get("B2"), "sem manifestação do órgão até aqui"),
                  rel.achados, casar=False),
            _fala("D", _primeiro(f.get("D"), "sem decisão até aqui"), rel.achados,
                  casar=False),
        ]
        sev = {a.severidade for a in rel.achados}
        if "alta" in sev:
            nivel = "vermelha"
        elif "media" in sev:
            nivel = "laranja"
        elif sev:
            nivel = "amarela"
        else:
            nivel = "verde"
        resultado = (PADROES.get(rel.achados[0].padrao, rel.achados[0].padrao)
                     if rel.achados else "limpo")
        frases.append({"t": "resultado: " + resultado, "nivel": nivel})
        docs.append({"id": doc.id, "titulo": doc.titulo or doc.tipo,
                     "papel": doc.papel, "nivel": nivel, "frases": frases,
                     "pergunta": pergunta_do_documento(
                         doc, est.tese, _primeiro(f.get("A"), ""))})
    com_achado = [d for d in docs if d["nivel"] != "verde"]
    padroes = {}
    for d in docs:
        ultimo = d["frases"][-1]["t"].replace("resultado: ", "")
        if d["nivel"] != "verde":
            padroes[ultimo] = padroes.get(ultimo, 0) + 1
    dominante = max(padroes, key=padroes.get) if padroes else "nada"
    return {"caso": est.caso_id, "tese": est.tese,
            "total": len(docs), "docs": docs,
            "resumo": {"com_achado": len(com_achado), "padrao": dominante}}


def _esteira(caso: str) -> Esteira:
    caso = _slug(caso)
    if caso not in ESTEIRAS:
        estado = nuvem.carregar_esteira(caso)
        path = EST_DIR / f"{caso}.json"
        if estado:
            ESTEIRAS[caso] = Esteira.from_dict(estado)
        elif path.exists():
            ESTEIRAS[caso] = Esteira.from_dict(json.loads(path.read_text("utf-8")))
        else:
            macro = _pesquisa()
            est = Esteira(caso, macro["pergunta"])
            est.fatos_macro = list(macro["fatos"])
            ESTEIRAS[caso] = est
    return ESTEIRAS[caso]


def _todos_casos() -> list[Esteira]:
    vistos: dict[str, Esteira] = dict(ESTEIRAS)
    for caso in nuvem.casos():
        if caso not in vistos:
            estado = nuvem.carregar_esteira(caso)
            if estado:
                try:
                    vistos[caso] = Esteira.from_dict(estado)
                except Exception:
                    pass
    if EST_DIR.exists():
        for path in sorted(EST_DIR.glob("*.json")):
            if path.stem not in vistos:
                try:
                    vistos[path.stem] = Esteira.from_dict(
                        json.loads(path.read_text("utf-8")))
                except Exception:
                    continue
    return list(vistos.values())


def _salvar(est: Esteira) -> None:
    estado = est.to_dict()
    nuvem.salvar_esteira(est.caso_id, estado)
    try:
        EST_DIR.mkdir(parents=True, exist_ok=True)
        (EST_DIR / f"{est.caso_id}.json").write_text(
            json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


class Handler(BaseHTTPRequestHandler):
    _cookies: list[str] = []

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        for cookie in self._cookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)
        self._cookies = []

    def _cookie(self, nome: str) -> str:
        bruto = self.headers.get("Cookie") or ""
        for parte in bruto.split(";"):
            chave, _, valor = parte.strip().partition("=")
            if chave == nome:
                return valor
        return ""

    def _lembrar(self, token: str) -> None:
        self._cookies.append(
            f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000")

    def _eu(self) -> dict:
        """Quem está falando agora: conta, anônimo e o nome que assina os docs."""
        token = self._cookie(COOKIE)
        sessao = CONTAS.sessao(token) if token else None
        if not sessao:
            sessao = CONTAS.abrir()
            self._lembrar(sessao["token"])
        conta = CONTAS.obter(sessao["conta_id"]) if sessao["conta_id"] else None
        meu = conta["id"] if conta else f"anon:{sessao['anon_id']}"
        return {"conta": conta, "anon_id": sessao["anon_id"],
                "token": sessao["token"], "meu": meu}

    def _entrar_como(self, conta: dict) -> dict:
        """Troca a sessão (anônima ou não) por uma sessão desta conta."""
        atual = self._eu()
        sessao = CONTAS.trocar_sessao(atual["token"], conta["id"])
        if not sessao:
            sessao = CONTAS.abrir(conta["id"])
        self._lembrar(sessao["token"])
        adotados = estante.adotar(_cat(), f"anon:{atual['anon_id']}", conta["id"])
        return {"conta": conta, "adotados": adotados}

    def _corpo(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        bruto = self.rfile.read(n) if n else b""
        try:
            return json.loads(bruto or b"{}")
        except Exception:
            return {}

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=list))

    def _pagina(self, nome: str):
        self._send(200, (BASE / nome).read_text("utf-8"),
                   "text/html; charset=utf-8")

    def do_GET(self):
        self._cookies = []
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            self._pagina("home.html")
        elif url.path == "/simulador":
            self._pagina("index.html")
        elif url.path == "/live":
            self._pagina("live.html")
        elif url.path == "/esteira":
            self._pagina("esteira.html")
        elif url.path.startswith("/personagem/"):
            nome = Path(url.path).name
            caminho = BASE.parent / "personagem" / nome
            if caminho.is_file() and caminho.suffix == ".js":
                self._send(200, caminho.read_bytes(),
                           "application/javascript; charset=utf-8")
            else:
                self._send(404, "{}")
        elif url.path == "/catalogo":
            self._pagina("catalogo.html")
        elif url.path == "/entrar":
            self._pagina("entrar.html")
        elif url.path == "/caso":
            self._pagina("caso.html")
        elif url.path == "/api/saude":
            self._json(200, {
                "estante": _cat().backend,
                "storage": armazenamento.configurado(),
                "bucket": armazenamento.BUCKET,
                "ocr": bool(__import__("pracinha.ocr", fromlist=["x"]).tesseract()),
                "dados": str(DADOS),
                "limite_upload": LIMITE_UPLOAD,
                "vercel": bool(os.environ.get("VERCEL")),
                "supabase_url": bool(os.environ.get("SUPABASE_URL")),
                "supabase_key": bool(os.environ.get("SUPABASE_KEY")
                                     or os.environ.get("SUPABASE_SERVICE_KEY")),
            })
        elif url.path == "/api/grupos":
            caso = (qs.get("caso") or [""])[0]
            grupos: dict[str, dict] = {}
            for d in _cat().listar(caso=caso or None):
                chave = ((d.get("triagem") or {}).get("tipo")
                         or d.get("tipo") or "sem tipo")
                g = grupos.setdefault(chave, {"tipo": chave, "total": 0, "lidos": 0})
                g["total"] += 1
                if d.get("status") == "analisado" or d.get("lido"):
                    g["lidos"] += 1
            lista = sorted(grupos.values(), key=lambda x: (-x["total"], x["tipo"]))
            self._json(200, {"caso": caso,
                             "grupos": lista,
                             "total": sum(g["total"] for g in lista),
                             "lidos": sum(g["lidos"] for g in lista)})
        elif url.path == "/api/leituras":
            caso = (qs.get("caso") or [""])[0] or None
            feitas = nuvem.leituras(caso)
            fila = nuvem.pendentes()
            self._json(200, {"lidos": len(feitas), "pendentes": len(fila),
                             "leituras": feitas[:200], "fila": fila[:200]})
        elif url.path == "/api/caso-de-estudo":
            arquivo = DADOS / "caso_estudo.json"
            if arquivo.exists():
                self._json(200, json.loads(arquivo.read_text("utf-8")))
            else:
                self._json(200, {"publicado": False})
        elif url.path == "/api/orcid":
            self._json(200, {"registro": cracha.REGISTRO,
                             "explicacao": cracha.EXPLICACAO,
                             "passos": cracha.como_tirar()})
        elif url.path == "/api/catalogo/arquivo":
            doc_id = (qs.get("id") or [""])[0]
            eu = self._eu()
            doc = _cat().obter(doc_id)
            if not doc:
                self._json(404, {"erro": "documento não encontrado"})
            elif estante.dono_de(doc) not in (eu["meu"], "") and not estante.publico_de(doc):
                self._json(403, {"erro": "documento de outra pessoa"})
            else:
                caminho = (doc.get("triagem") or {}).get("arquivo") or ""
                dados, tipo = armazenamento.baixar(caminho) if caminho else (b"", "")
                if not dados:
                    self._json(404, {"erro": "original não guardado"})
                else:
                    self._send(200, dados, tipo)
        elif url.path == "/api/eu":
            eu = self._eu()
            meus = [d for d in _cat().listar(None, "pessoal")
                    if estante.dono_de(d) == eu["meu"]]
            self._json(200, {
                "conta": eu["conta"],
                "orcid": (eu["conta"] or {}).get("orcid", ""),
                "anonimo": eu["conta"] is None,
                "meu": eu["meu"],
                "documentos": len(meus),
                "publicados": sum(1 for d in _cat().listar(None, "pracinha")
                                  if estante.dono_de(d) == eu["meu"]),
            })
        elif url.path == "/macro":
            self._pagina("macro.html")
        elif url.path == "/resultado":
            self._pagina("resultado.html")
        elif url.path == "/relatorio":
            self._pagina("relatorio.html")
        elif url.path == "/calibracao":
            self._pagina("calibracao.html")
        elif url.path == "/api/calibracao":
            rep = int((qs.get("repeticoes") or ["1"])[0] or 1)
            self._json(200, calibracao.rodar(rep))
        elif url.path == "/api/casos":
            self._json(200, sim_service.listar_casos())
        elif url.path == "/api/esteira":
            caso = (qs.get("caso") or ["caso"])[0]
            est = _esteira(caso)
            replay = Esteira(est.caso_id, est.tese)
            replay.fatos_macro = list(est.fatos_macro)
            formulas = []
            for doc in est.docs:
                rel = replay.processar(Documento.from_dict(doc.to_dict()))
                formulas.append({"doc": doc.id, "formula": rel.formula})
            self._json(200, {"estado": est.estado(),
                             "final": est.resumo_final(),
                             "formulas": formulas,
                             "texto_final": texto_final(est)})
        elif url.path == "/api/esteira/fila":
            pedido = (qs.get("caso") or [""])[0]
            ordem = {"verde": 0, "amarela": 1, "laranja": 2, "vermelha": 3}
            casos = []
            for est in _todos_casos():
                if not est.docs:
                    continue
                linha = linha_producao(est)
                pior = "verde"
                for d in linha["docs"]:
                    if ordem[d["nivel"]] > ordem[pior]:
                        pior = d["nivel"]
                casos.append({"caso": est.caso_id, "tese": est.tese,
                              "total": linha["total"], "nivel": pior})
            casos.sort(key=lambda c: c["caso"])
            if pedido:
                casos.sort(key=lambda c: c["caso"] != pedido)
            self._json(200, {"casos": casos, "total": len(casos)})
        elif url.path == "/api/esteira/linha":
            caso = (qs.get("caso") or ["caso"])[0]
            self._json(200, linha_producao(_esteira(caso)))
        elif url.path == "/api/esteira/doc":
            alvo = (qs.get("id") or [""])[0]
            est = _esteira((qs.get("caso") or ["caso"])[0])
            replay = Esteira(est.caso_id)
            achado = None
            for doc in est.docs:
                rel = replay.processar(Documento.from_dict(doc.to_dict()))
                if doc.id == alvo:
                    achado = rel
                    break
            if achado is None:
                self._json(404, {"erro": "documento não encontrado"})
            else:
                self._json(200, {"relatorio": achado.to_dict()})
        elif url.path == "/api/esteira/exemplos":
            if EXEMPLOS.exists():
                self._json(200, json.loads(EXEMPLOS.read_text("utf-8")))
            else:
                self._json(200, {})
        elif url.path == "/api/esteira/dossie":
            caso = (qs.get("caso") or ["caso"])[0]
            est = _esteira(caso)
            self._send(200, dossie_markdown(est),
                       "text/markdown; charset=utf-8")
        elif url.path == "/api/pesquisas":
            try:
                casos: dict[str, dict] = {}
                for est in _todos_casos():
                    r = est.resumo_final()
                    casos[est.caso_id] = {
                        "caso": est.caso_id,
                        "documentos": r["n_documentos"],
                        "analisados": r["n_documentos"],
                        "achados": r["achados_total"],
                        "temas": r.get("temas", {}),
                        "atualizado": max((d.data_documento.isoformat()
                                           for d in est.docs
                                           if d.data_documento), default=""),
                    }
                for linha in _cat().listar():
                    caso = linha.get("caso") or ""
                    if not caso:
                        continue
                    item = casos.setdefault(caso, {"caso": caso, "documentos": 0,
                                                   "analisados": 0, "achados": 0,
                                                   "temas": {}, "atualizado": ""})
                    item["documentos"] += 1
                    if linha.get("status") == "analisado":
                        item["analisados"] += 1
                    item["achados"] = max(item["achados"], linha.get("achados") or 0)
                self._json(200, {"pesquisas": sorted(casos.values(),
                                                     key=lambda x: x["caso"])})
            except Exception as e:
                self._json(500, {"erro": str(e)})
        elif url.path == "/api/padroes":
            try:
                self._json(200, comparar(_todos_casos()))
            except Exception as e:
                self._json(500, {"erro": str(e)})
        elif url.path == "/api/biblioteca":
            caso = (qs.get("caso") or [None])[0]
            acervo = (qs.get("acervo") or [None])[0]
            busca = normalizar((qs.get("q") or [""])[0])
            try:
                eu = self._eu()
                docs = estante.visivel(_cat().listar(caso, acervo),
                                       acervo or "pessoal", eu["meu"])
                if busca:
                    docs = [d for d in docs
                            if busca in normalizar(" ".join(
                                str(d.get(k) or "") for k in
                                ("titulo", "nome_arquivo", "texto", "tipo")))]
                self._json(200, {"backend": _cat().backend,
                                 "acervo": acervo or "todos",
                                 "documentos": docs})
            except Exception as e:
                self._json(500, {"erro": str(e)})
        elif url.path == "/api/relatorio":
            if (qs.get("todos") or [""])[0] == "1":
                pesq = _pesquisa()
                casos = _todos_casos()
                corpo = relatorio_completo(casos, pesq,
                                           confrontar_macro(pesq.get("fatos", []),
                                                            pesq.get("confirmados", [])))
                self._send(200, corpo, "text/markdown; charset=utf-8")
            else:
                caso = (qs.get("caso") or ["caso"])[0]
                est = _esteira(caso)
                self._send(200, rascunho_relatorio(est, _pesquisa()),
                           "text/markdown; charset=utf-8")
        elif url.path == "/api/pesquisa":
            self._json(200, _pesquisa())
        elif url.path == "/api/macro":
            try:
                casos = _todos_casos()
                comp = comparar(casos)
                teses = {c.caso_id: c.tese for c in casos}
                aprovados = {c.caso_id: c.aprovado for c in casos}
                for cid, dados in comp["casos"].items():
                    dados["tese"] = teses.get(cid, "")
                    dados["aprovado"] = aprovados.get(cid, False)
                pesq = _pesquisa()
                comp["aprovados"] = sum(1 for v in aprovados.values() if v)
                comp["total_casos"] = len(aprovados)
                comp["confirmados"] = pesq.get("confirmados", [])
                comp["fechada"] = bool(aprovados) and all(aprovados.values())
                comp["confronto"] = confrontar_macro(pesq.get("fatos", []),
                                                     pesq.get("confirmados", []))
                self._json(200, comp)
            except Exception as e:
                self._json(500, {"erro": str(e)})
        elif url.path == "/api/catalogo":
            caso = (qs.get("caso") or [None])[0]
            acervo = (qs.get("acervo") or [None])[0]
            try:
                eu = self._eu()
                self._json(200, {"backend": _cat().backend,
                                 "documentos": estante.visivel(
                                     _cat().listar(caso, acervo),
                                     acervo or "pessoal", eu["meu"])})
            except Exception as e:
                self._json(500, {"erro": str(e)})
        elif url.path == "/api/catalogo/doc":
            try:
                linha = _cat().obter((qs.get("id") or [""])[0])
                if linha is None:
                    self._json(404, {"erro": "documento não encontrado"})
                else:
                    self._json(200, {"documento": linha})
            except Exception as e:
                self._json(500, {"erro": str(e)})
        elif url.path == "/api/catalogo/status":
            try:
                ok, onde = _cat().disponivel()
                self._json(200, {"backend": _cat().backend, "ok": ok,
                                 "onde": onde,
                                 "supabase_configurado": bool(
                                     os.environ.get("SUPABASE_URL"))})
            except Exception as e:
                self._json(500, {"erro": str(e)})
        else:
            self._send(404, "{}")

    def do_POST(self):
        self._cookies = []
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        n = int(self.headers.get("Content-Length", 0) or 0)

        if url.path == "/api/catalogo/upload":
            if n > LIMITE_UPLOAD:
                self._json(413, {"erro": "arquivo acima de 25 MB"})
                return
            bruto = self.rfile.read(n) if n else b""
            try:
                linha = catalogar(
                    _cat(),
                    (qs.get("caso") or ["acervo"])[0],
                    (qs.get("nome") or ["documento.txt"])[0],
                    bruto,
                    tipo=(qs.get("tipo") or [None])[0] or None,
                    titulo=(qs.get("titulo") or [""])[0],
                    autor=(qs.get("autor") or [""])[0],
                    data_documento=(qs.get("data") or [None])[0] or None,
                    dono=self._eu()["meu"],
                )
                nome_arq = (qs.get("nome") or ["documento.txt"])[0]
                caminho = armazenamento.caminho_do_original(
                    linha["triagem"].get("dono", ""), linha["id"], nome_arq)
                if armazenamento.enviar(caminho, bruto):
                    tri = linha["triagem"]
                    tri["arquivo"] = caminho
                    _cat().atualizar(linha["id"], {"triagem": tri})
                    linha = _cat().obter(linha["id"]) or linha
                resultado = None
                caso_upload = (qs.get("caso") or [""])[0]
                if caso_upload and (qs.get("auto") or ["1"])[0] != "0":
                    caso_upload = _slug(caso_upload)
                    copia = copiar_para_caso(_cat(), linha["id"], caso_upload)
                    est = _esteira(caso_upload)
                    feitos = analisar_selecionados(_cat(), est, [copia["id"]])
                    _salvar(est)
                    resultado = {"copia": copia["id"], "analisados": feitos,
                                 "final": est.resumo_final()}
                self._json(200, {"documento": linha, "analise": resultado})
            except Exception as e:
                self._json(400, {"erro": str(e)})
            return

        if url.path == "/api/grupos/rodar":
            corpo = self._corpo()
            bruto = str(corpo.get("caso") or "").strip()
            caso = _slug(bruto) if bruto else "acervo"
            tipo = str(corpo.get("tipo") or "").strip()
            limite = int(corpo.get("limite") or 0)
            est = _esteira(caso)
            pendentes = [d for d in _cat().listar(caso=bruto or None)
                         if d.get("status") != "analisado"]
            if tipo:
                pendentes = [d for d in pendentes
                             if ((d.get("triagem") or {}).get("tipo")
                                 or d.get("tipo")) == tipo]
            if limite:
                pendentes = pendentes[:limite]
            feitos = analisar_selecionados(_cat(), est, [d["id"] for d in pendentes])
            _salvar(est)
            lidos = [f for f in feitos if f.get("doc")]
            self._json(200, {"caso": caso, "tipo": tipo or "todos",
                             "lidos": len(lidos),
                             "achados": sum(f.get("achados") or 0 for f in lidos),
                             "final": est.resumo_final()})
            return

        if url.path == "/api/entrar":
            corpo = self._corpo()
            acao = (corpo.get("acao") or "entrar").strip()
            try:
                if acao == "criar":
                    conta = CONTAS.criar(corpo.get("email", ""),
                                         corpo.get("senha", ""),
                                         corpo.get("nome", ""),
                                         corpo.get("orcid", ""))
                elif acao == "orcid":
                    eu = self._eu()
                    if not eu["conta"]:
                        self._json(401, {"erro": "entre na conta para cadastrar "
                                                 "o ORCID"})
                        return
                    conta = CONTAS.definir_orcid(eu["conta"]["id"],
                                                 corpo.get("orcid", ""))
                    self._json(200, {"conta": conta})
                    return
                elif acao == "sair":
                    atual = self._eu()
                    CONTAS.encerrar(atual["token"])
                    nova = CONTAS.abrir()
                    self._lembrar(nova["token"])
                    self._json(200, {"conta": None, "anonimo": True})
                    return
                else:
                    conta = CONTAS.autenticar(corpo.get("email", ""),
                                              corpo.get("senha", ""))
                    if not conta:
                        self._json(401, {"erro": "e-mail ou senha não conferem"})
                        return
                self._json(200, self._entrar_como(conta))
            except ValueError as e:
                self._json(400, {"erro": str(e)})
            except Exception as e:
                self._json(500, {"erro": str(e)})
            return

        if url.path == "/api/fatos/propor":
            corpo = self._corpo()
            eu = self._eu()
            if not eu["conta"]:
                self._json(401, {"erro": "fato exige autor identificado: crie "
                                         "conta e informe seu ORCID"})
                return
            if not cracha.valido(eu["conta"].get("orcid", "")):
                self._json(400, {"erro": "cadastre seu ORCID antes de propor um "
                                         "fato", "falta_orcid": True,
                                 "registro": cracha.REGISTRO})
                return
            try:
                antes = [d for d in _cat().listar(acervo="fatos")
                         if estante.dono_de(d) == eu["meu"]]
                fato = estante.propor_fato(_cat(), corpo, eu["meu"],
                                           eu["conta"]["orcid"])
                conquista = None
                if not antes:
                    conquista = "primeiro fato no acervo"
                self._json(200, {"fato": fato, "conquista": conquista,
                                 "verificado": (fato.get("triagem") or {}).get(
                                     "status_fato") == "verificado"})
            except ValueError as e:
                self._json(400, {"erro": str(e)})
            except Exception as e:
                self._json(500, {"erro": str(e)})
            return

        if url.path == "/api/catalogo/publicar":
            corpo = self._corpo()
            eu = self._eu()
            try:
                doc = estante.publicar(_cat(), corpo.get("id", ""), eu["meu"])
                self._json(200, {"documento": doc})
            except PermissionError as e:
                self._json(403, {"erro": str(e)})
            except KeyError as e:
                self._json(404, {"erro": str(e)})
            except Exception as e:
                self._json(400, {"erro": str(e)})
            return

        if url.path == "/api/catalogo/despublicar":
            corpo = self._corpo()
            eu = self._eu()
            try:
                doc = estante.despublicar(_cat(), corpo.get("id", ""), eu["meu"])
                self._json(200, {"documento": doc})
            except PermissionError as e:
                self._json(403, {"erro": str(e)})
            except KeyError as e:
                self._json(404, {"erro": str(e)})
            except Exception as e:
                self._json(400, {"erro": str(e)})
            return

        bruto = self.rfile.read(n) if n else b""
        try:
            body = json.loads(bruto or b"{}")
        except Exception:
            body = {}

        if url.path == "/api/casos/novo":
            try:
                caso = body.get("caso", body)
                for k in ("id", "nome", "fatos", "orgaos", "roteiro"):
                    if k not in caso:
                        raise ValueError(f"campo obrigatório ausente: {k}")
                caso["id"] = "".join(c for c in caso["id"].lower()
                                     if c.isalnum() or c == "_")
                (DADOS / "casos").mkdir(parents=True, exist_ok=True)
                path = DADOS / "casos" / f"{caso['id']}.json"
                path.write_text(json.dumps(caso, ensure_ascii=False, indent=2),
                                encoding="utf-8")
                self._json(200, {"ok": True, "id": caso["id"]})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/sim":
            try:
                out = sim_service.rodar(body.get("case", "civil_tjsc"),
                                        body.get("params", {}))
                self._json(200, out)
            except Exception as e:
                self._json(500, {"erro": str(e)})
        elif url.path == "/api/esteira/linha":
            caso = (qs.get("caso") or ["caso"])[0]
            self._json(200, linha_producao(_esteira(caso)))
        elif url.path == "/api/esteira/doc":
            try:
                est = _esteira(body.get("caso", "caso"))
                doc = Documento.from_dict(body.get("documento", body))
                rel = est.processar(doc)
                _salvar(est)
                self._json(200, {"relatorio": rel.to_dict(),
                                 "estado": est.estado(),
                                 "final": est.resumo_final()})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/esteira/tese":
            try:
                est = _esteira(body.get("caso", "caso"))
                est.tese = str(body.get("tese") or "").strip()
                _salvar(est)
                self._json(200, {"ok": True,
                                 "direcao": est.resumo_final().get("direcao")})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/pesquisa":
            try:
                pergunta = str(body.get("pergunta") or "").strip()
                fatos = [{"id": str(f.get("id", "")),
                          "titulo": str(f.get("titulo", "")),
                          "tipo": str(f.get("tipo", "")),
                          "tema": str(f.get("tema", "")),
                          "data": f.get("data"),
                          "fonte": str(f.get("fonte", "")),
                          "url": str(f.get("url", ""))}
                         for f in (body.get("fatos") or [])]
                dados = _salvar_pesquisa(pergunta, fatos)
                tocados = _distribuir(dados)
                self._json(200, {"ok": True, "pesquisa": dados,
                                 "casos": tocados})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/esteira/fatos":
            try:
                caso = _slug(body.get("caso", "caso"))
                fatos = [{"id": str(f.get("id", "")),
                          "titulo": str(f.get("titulo", "")),
                          "tipo": str(f.get("tipo", "")),
                          "tema": str(f.get("tema", "")),
                          "data": f.get("data"),
                          "fonte": str(f.get("fonte", "")),
                          "url": str(f.get("url", ""))}
                         for f in (body.get("fatos") or [])]
                antiga = _esteira(caso)
                nova = Esteira(caso, antiga.tese)
                nova.fatos_macro = fatos
                for doc in antiga.docs:
                    nova.processar(Documento.from_dict(doc.to_dict()))
                ESTEIRAS[caso] = nova
                _salvar(nova)
                self._json(200, {"ok": True, "fatos_macro": fatos,
                                 "final": nova.resumo_final()})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/esteira/reset":
            try:
                caso = _slug(body.get("caso", "caso"))
                ESTEIRAS[caso] = Esteira(caso)
                path = EST_DIR / f"{caso}.json"
                if path.exists():
                    path.unlink()
                self._json(200, {"ok": True, "caso": caso})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/biblioteca/copiar":
            try:
                novo = copiar_para_caso(_cat(), body.get("id", ""),
                                        body.get("caso", "acervo"))
                self._json(200, {"documento": novo})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/catalogo/selecionar":
            try:
                status = "selecionado" if body.get("selecionado") else "na_estante"
                for doc_id in body.get("ids", []):
                    _cat().atualizar(doc_id, {"status": status})
                self._json(200, {"ok": True})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/catalogo/atualizar":
            try:
                campos = {k: v for k, v in (body.get("campos") or {}).items()
                          if k in ("titulo", "tipo", "papel", "autor",
                                   "data_documento", "data_fato")}
                self._json(200, {"documento": _cat().atualizar(
                    body.get("id", ""), campos)})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/catalogo/remover":
            try:
                self._json(200, {"ok": _cat().remover(body.get("id", ""))})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/caso/aprovar":
            try:
                caso = _slug(body.get("caso", "caso"))
                est = _esteira(caso)
                est.aprovado = bool(body.get("aprovado", True))
                if body.get("nota") is not None:
                    est.nota = str(body.get("nota") or "").strip()
                _salvar(est)
                dados = _pesquisa()
                confirmados = [c for c in dados.get("confirmados", [])
                               if c.get("caso") != caso]
                if est.aprovado:
                    replay = Esteira(caso, est.tese)
                    replay.fatos_macro = list(est.fatos_macro)
                    b1: list[str] = [est.tese] if est.tese else []
                    b2: list[str] = []
                    a: list[str] = []
                    for doc in est.docs:
                        rel = replay.processar(Documento.from_dict(doc.to_dict()))
                        b1 += rel.formula.get("B1", [])
                        b2 += rel.formula.get("B2", [])
                        a += rel.formula.get("A", [])
                    confirmados.append({"caso": caso,
                                        "B1": list(dict.fromkeys(b1))[:8],
                                        "B2": list(dict.fromkeys(b2))[:8],
                                        "A": list(dict.fromkeys(a))[:8]})
                dados["confirmados"] = confirmados
                _salvar_pesquisa(dados["pergunta"], dados["fatos"], confirmados)
                self._json(200, {"ok": True, "aprovado": est.aprovado,
                                 "final": est.resumo_final()})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/caso/refazer":
            try:
                caso = _slug(body.get("caso", "caso"))
                antiga = _esteira(caso)
                nova = Esteira(caso, antiga.tese)
                nova.fatos_macro = list(antiga.fatos_macro)
                nova.revisoes = antiga.revisoes + 1
                nova.nota = str(body.get("nota") or "").strip()
                for doc in antiga.docs:
                    nova.processar(Documento.from_dict(doc.to_dict()))
                ESTEIRAS[caso] = nova
                _salvar(nova)
                self._json(200, {"ok": True, "revisoes": nova.revisoes,
                                 "final": nova.resumo_final()})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/caso/rodar":
            try:
                caso = _slug(body.get("caso", "acervo"))
                est = _esteira(caso)
                ids = [d["id"] for d in _cat().listar(acervo="pessoal", caso=caso)
                       if d.get("status") != "analisado"]
                feitos = analisar_selecionados(_cat(), est, ids) if ids else []
                _salvar(est)
                self._json(200, {"caso": caso, "analisados": len(feitos),
                                 "final": est.resumo_final(),
                                 "texto_final": texto_final(est)})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/catalogo/analisar":
            try:
                caso = _slug(body.get("caso", "acervo"))
                est = _esteira(caso)
                resultado = analisar_selecionados(_cat(), est, body.get("ids", []))
                _salvar(est)
                self._json(200, {"resultado": resultado,
                                 "caso": caso,
                                 "final": est.resumo_final()})
            except Exception as e:
                self._json(400, {"erro": str(e)})
        elif url.path == "/api/esteira/lote":
            if n > LIMITE_UPLOAD:
                self._json(413, {"erro": "lote acima do limite de upload"})
                return
            arquivos = body.get("arquivos") or []
            if not isinstance(arquivos, list) or not arquivos:
                self._json(400, {"erro": "envie arquivos"})
                return
            try:
                resultado = pipeline.processar_lote(
                    _slug(str(body.get("caso") or "lote")), arquivos,
                    str(body.get("tese") or ""))
                self._json(200, resultado)
            except Exception as e:
                self._json(400, {"erro": str(e)})
        else:
            self._send(404, "{}")

    def log_message(self, *a):
        pass


def _limpeza_periodica(intervalo: int = 6 * 3600) -> None:
    """Apaga o rastro de quem nunca criou conta, e sessões vencidas."""
    while True:
        try:
            vencidos = [f"anon:{i}" for i in CONTAS.anonimos_vencidos()]
            apagados = estante.apagar_de_anonimos(_cat(), vencidos)
            sessoes = CONTAS.limpar()
            if apagados or sessoes["sessoes"]:
                print(f"limpeza: {apagados} documento(s) de anônimo, "
                      f"{sessoes['sessoes']} sessão(ões)")
        except Exception as e:
            print(f"limpeza falhou: {e}")
        time.sleep(intervalo)


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", "8377"))
    threading.Thread(target=_limpeza_periodica, daemon=True).start()
    print(f"Pracinha Lab -> http://localhost:{porta}  "
          f"(esteira: /esteira · acervo: /catalogo)")
    HTTPServer(("0.0.0.0", porta), Handler).serve_forever()
