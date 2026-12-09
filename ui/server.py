"""Servidor local do Laboratório Pracinha — zero dependências (só stdlib)."""

import json
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_service

BASE = Path(__file__).resolve().parent


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (BASE / "index.html").read_text("utf-8"),
                       "text/html; charset=utf-8")
        elif self.path == "/live":
            self._send(200, (BASE / "live.html").read_text("utf-8"),
                       "text/html; charset=utf-8")
        elif self.path == "/api/casos":
            self._send(200, json.dumps(sim_service.listar_casos(),
                                       ensure_ascii=False))
        else:
            self._send(404, "{}")

    def do_POST(self):
        if self.path == "/api/casos/novo":
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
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
                self._send(200, json.dumps({"ok": True, "id": caso["id"]}))
            except Exception as e:
                self._send(400, json.dumps({"erro": str(e)}))
        elif self.path == "/api/sim":
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            try:
                out = sim_service.rodar(body.get("case", "civil_tjsc"),
                                        body.get("params", {}))
                self._send(200, json.dumps(out, ensure_ascii=False, default=list))
            except Exception as e:
                self._send(500, json.dumps({"erro": str(e)}))
        else:
            self._send(404, "{}")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("Pracinha Lab -> http://localhost:8377")
    HTTPServer(("127.0.0.1", 8377), Handler).serve_forever()
