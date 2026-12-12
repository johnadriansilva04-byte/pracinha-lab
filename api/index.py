"""Porta de entrada no Vercel: entrega o servidor Pracinha como função.

O app é um `BaseHTTPRequestHandler`, que conversa com socket. Aqui ele é
montado à mão sobre um buffer de memória e o resultado vira resposta WSGI.
"""

import os
import sys
from email.message import Message
from http.client import responses
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "ui"))
sys.path.insert(0, str(RAIZ / "src"))

if os.environ.get("VERCEL"):
    os.environ.setdefault("PRACINHA_DADOS", "/tmp/pracinha")

import server  # noqa: E402


class _Saida:
    """O que o handler escreveria no socket, guardado para virar resposta."""

    def __init__(self):
        self.partes = []

    def write(self, dados):
        self.partes.append(dados if isinstance(dados, bytes) else bytes(dados))

    def flush(self):
        pass

    def valor(self):
        return b"".join(self.partes)


def _cabecalhos(environ):
    msg = Message()
    for chave, valor in environ.items():
        if chave.startswith("HTTP_"):
            msg[chave[5:].replace("_", "-").title()] = valor
    if environ.get("CONTENT_TYPE"):
        msg["Content-Type"] = environ["CONTENT_TYPE"]
    if environ.get("CONTENT_LENGTH"):
        msg["Content-Length"] = environ["CONTENT_LENGTH"]
    return msg


def _pedido(environ):
    pedido = server.Handler.__new__(server.Handler)
    pedido.rfile = environ["wsgi.input"]
    pedido.wfile = _Saida()
    consulta = environ.get("QUERY_STRING") or ""
    caminho = environ.get("PATH_INFO") or "/"
    pedido.path = caminho + (f"?{consulta}" if consulta else "")
    pedido.command = (environ.get("REQUEST_METHOD") or "GET").upper()
    pedido.request_version = "HTTP/1.1"
    pedido.requestline = f"{pedido.command} {pedido.path} HTTP/1.1"
    pedido.headers = _cabecalhos(environ)
    pedido.client_address = (environ.get("REMOTE_ADDR") or "127.0.0.1", 0)
    pedido.server = None
    pedido.protocol_version = "HTTP/1.1"
    pedido.close_connection = True
    pedido.log_message = lambda *a, **k: None
    return pedido


def _partir(bruto):
    cabeca, _, corpo = bruto.partition(b"\r\n\r\n")
    linhas = cabeca.decode("latin-1").split("\r\n")
    status = int(linhas[0].split(" ")[1])
    pares = []
    for linha in linhas[1:]:
        chave, _, valor = linha.partition(":")
        if chave:
            pares.append((chave.strip(), valor.strip()))
    return status, pares, corpo


def app(environ, start_response):
    pedido = _pedido(environ)
    try:
        if pedido.command in ("POST", "PUT", "PATCH"):
            pedido.do_POST()
        else:
            pedido.do_GET()
    except Exception as erro:  # nunca deixar a função morrer sem resposta
        corpo = (f'{{"erro": "falha interna: {type(erro).__name__}"}}'
                 ).encode("utf-8")
        start_response("500 Internal Server Error",
                       [("Content-Type", "application/json; charset=utf-8"),
                        ("Content-Length", str(len(corpo)))])
        return [corpo]

    status, cabecalhos, corpo = _partir(pedido.wfile.valor())
    if pedido.command == "HEAD":
        corpo = b""
    start_response(f"{status} {responses.get(status, 'OK')}", cabecalhos)
    return [corpo]
