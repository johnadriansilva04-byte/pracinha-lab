"""Guarda o arquivo original (PDF, foto, scan) no Supabase Storage.

O texto extraído continua indo para a tabela; aqui fica o papel original,
para o pesquisador conferir o que o OCR leu. Bucket privado: quem baixa é
o servidor, com a chave de serviço, depois de conferir o dono.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

BUCKET = os.environ.get("SUPABASE_BUCKET", "docs")


def _base() -> str:
    return os.environ.get("SUPABASE_URL", "").rstrip("/")


def _chave() -> str:
    return (os.environ.get("SUPABASE_KEY")
            or os.environ.get("SUPABASE_SERVICE_KEY") or "")


def configurado() -> bool:
    return bool(_base() and _chave())


def _req(metodo: str, caminho: str, dados: bytes | None = None,
         tipo: str = "application/json") -> tuple[int, bytes]:
    chave = _chave()
    req = urllib.request.Request(
        f"{_base()}/storage/v1/{caminho}", data=dados, method=metodo,
        headers={"apikey": chave, "Authorization": f"Bearer {chave}",
                 "Content-Type": tipo})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return 0, str(e).encode()


def garantir_bucket() -> bool:
    if not configurado():
        return False
    codigo, corpo = _req("GET", "bucket")
    if codigo != 200:
        return False
    nomes = {b.get("name") or b.get("id") for b in json.loads(corpo or b"[]")}
    if BUCKET in nomes:
        return True
    codigo, _ = _req("POST", "bucket", json.dumps({
        "id": BUCKET, "name": BUCKET, "public": False}).encode())
    return codigo in (200, 201)


def _limpo(nome: str) -> str:
    nome = "".join(c if c.isalnum() or c in "._-" else "_" for c in nome)[:80]
    return re.sub(r"\.{2,}", "_", nome).strip(".")


def enviar(caminho: str, dados: bytes, tipo: str = "application/octet-stream") -> bool:
    """Sobe o original. Caminho já vem com o dono na frente."""
    if not configurado() or not dados:
        return False
    alvo = f"object/{BUCKET}/{urllib.parse.quote(caminho)}"
    codigo, _ = _req("POST", alvo, dados, tipo or "application/octet-stream")
    if codigo in (200, 201):
        return True
    return False


def baixar(caminho: str) -> tuple[bytes, str]:
    if not configurado():
        return b"", ""
    alvo = f"object/{BUCKET}/{urllib.parse.quote(caminho)}"
    codigo, corpo = _req("GET", alvo)
    if codigo != 200:
        return b"", ""
    tipo = "application/pdf" if caminho.lower().endswith(".pdf") else "application/octet-stream"
    return corpo, tipo


def apagar(caminho: str) -> bool:
    if not configurado() or not caminho:
        return False
    codigo, _ = _req("DELETE", f"object/{BUCKET}",
                     json.dumps({"prefixes": [caminho]}).encode())
    return codigo in (200, 204)


def caminho_do_original(dono: str, doc_id: str, nome: str) -> str:
    quem = _limpo(dono.replace(":", "-")) or "sem-dono"
    return f"{quem}/{doc_id}/{_limpo(nome) or 'arquivo'}"
