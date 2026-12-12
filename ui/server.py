"""Servidor local do Laboratório Pracinha — zero dependências (só stdlib).

Serve o simulador (/), a cidade ao vivo (/live) e a esteira de auditoria
documental (/esteira), com estado de cada caso persistido em ui/esteira/.
"""

import json
import os
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sim_service
from pracinha.scanner import Documento, Esteira, texto_final

BASE = Path(__file__).resolve().parent
EST_DIR = BASE / "esteira"
EXEMPLOS = BASE / "exemplos" / "esteira_exemplos.json"
ESTEIRAS: dict[str, Esteira] = {}


def _slug(valor: str) -> str:
    limpo = "".join(c for c in valor.lower() if c.isalnum() or c in "_-")
    return limpo or "caso"


def _esteira(caso: str) -> Esteira:
    caso = _slug(caso)
    if caso not in ESTEIRAS:
        path = EST_DIR / f"{caso}.json"
        if path.exists():
            ESTEIRAS[caso] = Esteira.from_dict(json.loads(path.read_text("utf-8")))
        else:
            ESTEIRAS[caso] = Esteira(caso)
    return ESTEIRAS[caso]


def _salvar(est: Esteira) -> None:
    EST_DIR.mkdir(parents=True, exist_ok=True)
    (EST_DIR / f"{est.caso_id}.json").write_text(
        json.dumps(est.to_dict(), ensure_ascii=False), encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=list))

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            self._send(200, (BASE / "index.html").read_text("utf-8"),
                       "text/html; charset=utf-8")
        elif url.path == "/live":
            self._send(200, (BASE / "live.html").read_text("utf-8"),
                       "text/html; charset=utf-8")
        elif url.path == "/esteira":
            self._send(200, (BASE / "esteira.html").read_text("utf-8"),
                       "text/html; charset=utf-8")
        elif url.path == "/api/casos":
            self._json(200, sim_service.listar_casos())
        elif url.path == "/api/esteira":
            caso = (parse_qs(url.query).get("caso") or ["caso"])[0]
            est = _esteira(caso)
            self._json(200, {"estado": est.estado(),
                             "final": est.resumo_final(),
                             "texto_final": texto_final(est)})
        elif url.path == "/api/esteira/doc":
            qs = parse_qs(url.query)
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
        else:
            self._send(404, "{}")

    def do_POST(self):
        url = urlparse(self.path)
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")

        if url.path == "/api/casos/novo":
            try:
                caso = body.get("caso", body)
                for k in ("id", "nome", "fatos", "orgaos", "roteiro"):
                    if k not in caso:
                        raise ValueError(f"campo obrigatório ausente: {k}")
                caso["id"] = "".join(c for c in caso["id"].lower()
                                     if c.isalnum() or c == "_")
                path = BASE / "casos" / f"{caso['id']}.json"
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
        else:
            self._send(404, "{}")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", "8377"))
    print(f"Pracinha Lab -> http://localhost:{porta}  (esteira: /esteira)")
    HTTPServer(("0.0.0.0", porta), Handler).serve_forever()
