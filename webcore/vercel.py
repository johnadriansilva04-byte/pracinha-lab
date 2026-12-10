"""Adaptador BaseHTTPRequestHandler para as funções Python da Vercel."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler

from .api import handle


class handler(BaseHTTPRequestHandler):
    def _responder(self):
        n = int(self.headers.get("Content-Length") or 0)
        bruto = self.rfile.read(n) if n else b""
        try:
            corpo = json.loads(bruto or b"{}")
        except json.JSONDecodeError:
            corpo = {}
        codigo, obj = handle(self.command, self.path, corpo)
        dados = json.dumps(obj, ensure_ascii=False, default=list).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(dados)

    do_GET = _responder
    do_POST = _responder

    def log_message(self, *a):
        pass
