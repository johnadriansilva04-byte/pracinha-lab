"""Estado do caso no Supabase: esteira e registro de leitura.

Sem SUPABASE_URL/SUPABASE_KEY nada aqui levanta exceção: as funções devolvem
None/False e quem chama cai para o arquivo em disco.
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone


def _config() -> tuple[str, str] | None:
    url = os.environ.get("SUPABASE_URL", "").strip()
    chave = (os.environ.get("SUPABASE_KEY")
             or os.environ.get("SUPABASE_SERVICE_KEY")
             or os.environ.get("SUPABASE_ANON_KEY") or "").strip()
    if not url or not chave:
        return None
    return url.rstrip("/"), chave


def disponivel() -> bool:
    return _config() is not None


def _req(metodo: str, caminho: str, corpo=None, prefer: str | None = None):
    conf = _config()
    if conf is None:
        raise RuntimeError("nuvem não configurada")
    url, chave = conf
    headers = {"apikey": chave, "Authorization": f"Bearer {chave}",
               "Content-Type": "application/json"}
    if prefer:
        headers["Prefer"] = prefer
    dados = json.dumps(corpo, ensure_ascii=False).encode() if corpo is not None else None
    req = urllib.request.Request(f"{url}/rest/v1/{caminho}", data=dados,
                                 headers=headers, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            bruto = r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Supabase {e.code}: {e.read().decode('utf-8', 'ignore')[:200]}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Supabase inacessível: {e.reason}") from e
    return json.loads(bruto) if bruto else None


def salvar_esteira(caso: str, estado: dict) -> bool:
    """Grava o estado da esteira; devolve False quando não há nuvem."""
    if not disponivel():
        return False
    try:
        _req("POST", "esteiras?on_conflict=caso",
             [{"caso": caso, "estado": estado,
               "atualizado_em": datetime.now(timezone.utc).isoformat()}],
             "resolution=merge-duplicates,return=minimal")
        return True
    except RuntimeError:
        return False


def carregar_esteira(caso: str) -> dict | None:
    if not disponivel():
        return None
    try:
        res = _req("GET", f"esteiras?caso=eq.{urllib.parse.quote(caso)}&select=estado")
    except RuntimeError:
        return None
    return res[0]["estado"] if res else None


def casos() -> list[str]:
    if not disponivel():
        return []
    try:
        res = _req("GET", "esteiras?select=caso&order=atualizado_em.desc")
    except RuntimeError:
        return []
    return [x["caso"] for x in (res or [])]


def registrar_leitura(documento_id: str, caso: str, doc_id: str,
                      categoria: str | None, papel: str | None,
                      achados: int) -> bool:
    """Marca o documento como lido e categorizado. Idempotente por documento."""
    if not disponivel():
        return False
    try:
        _req("DELETE", f"leituras?documento_id=eq.{urllib.parse.quote(documento_id)}")
        _req("POST", "leituras", [{
            "id": uuid.uuid4().hex, "documento_id": documento_id, "caso": caso,
            "doc_id": doc_id, "categoria": categoria, "papel": papel,
            "achados": achados,
            "lido_em": datetime.now(timezone.utc).isoformat(),
        }], "return=minimal")
        _req("PATCH", f"documentos?id=eq.{urllib.parse.quote(documento_id)}", {
            "lido": True, "lido_em": datetime.now(timezone.utc).isoformat(),
            "categoria": categoria,
        }, "return=minimal")
        return True
    except RuntimeError:
        return False


def leituras(caso: str | None = None) -> list[dict]:
    if not disponivel():
        return []
    filtro = f"&caso=eq.{urllib.parse.quote(caso)}" if caso else ""
    try:
        return _req("GET", f"leituras?select=documento_id,caso,doc_id,categoria,"
                           f"papel,achados,lido_em{filtro}&order=lido_em.desc") or []
    except RuntimeError:
        return []


def pendentes() -> list[dict]:
    if not disponivel():
        return []
    try:
        return _req("GET", "documentos_pendentes?select=id,caso,titulo,tipo,criado_em"
                           "&order=criado_em.asc") or []
    except RuntimeError:
        return []
