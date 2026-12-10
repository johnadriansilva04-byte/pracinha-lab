"""Tempo de tramitação — API Pública do Datajud/CNJ.

A API pública é um Elasticsearch por tribunal: POST
`{API}/api_publica_{alias}/_search` com `Authorization: APIKey <chave>`.
A chave é pública (divulgada pelo DPJ/CNJ na wiki) e pode ser rotacionada a
qualquer momento — por isso ela nunca é tratada como segredo nem como
constante confiável: vem de DATAJUD_API_KEY ou do valor publicado, e toda
falha de autenticação vira SEM DADO com o motivo exato.

Mede-se o tempo de tramitação como dias entre `dataAjuizamento` e o último
movimento registrado, por classe processual. Sem amostra válida, não há
número: o modelo não inventa tempo.
"""

from __future__ import annotations

import json
import os
import statistics
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

API = "https://api-publica.datajud.cnj.jus.br"
DOC = "https://datajud-wiki.cnj.jus.br/api-publica/acesso/"
CHAVE_PUBLICA = "cDZHYzlZa0JadVREZDJCendQbXY6SkJlTzNjLV9TRENyQk1RdnFKZGRQdw=="
CACHE = Path(os.environ.get(
    "PRACINHA_DATAJUD",
    Path(__file__).resolve().parents[3] / "ui" / "dados" / "datajud.json"))

# classe CNJ 10943 = "Restauração de registro civil" (TPU)
CLASSE_RESTAURACAO = 10943


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rec(motivo, status="sem_dado", **extra):
    return {"valor": None, "unidade": "dias", "status": status, "motivo": motivo,
            "fonte": "CNJ — Datajud (API Pública)", "url": DOC,
            "coletado_em": _agora(), **extra}


def chave() -> str:
    return os.environ.get("DATAJUD_API_KEY", CHAVE_PUBLICA)


def numero_cnj(numero: str) -> str:
    """5010494-03.2026.8.24.0091 -> 50104940320268240091."""
    d = "".join(c for c in numero if c.isdigit())
    if len(d) != 20:
        raise ValueError(f"número CNJ inválido: {numero!r} ({len(d)} dígitos)")
    return d


def alias_tribunal(numero20: str) -> str:
    """Deriva o alias do endpoint a partir dos dígitos J.TR do número CNJ."""
    justica, tr = numero20[13], numero20[14:16]
    uf = {"01": "ac", "02": "al", "03": "ap", "04": "am", "05": "ba", "06": "ce",
          "07": "dft", "08": "es", "09": "go", "10": "ma", "11": "mt", "12": "ms",
          "13": "mg", "14": "pa", "15": "pb", "16": "pr", "17": "pe", "18": "pi",
          "19": "rj", "20": "rn", "21": "rs", "22": "ro", "23": "rr", "24": "sc",
          "25": "se", "26": "sp", "27": "to"}
    if justica == "8" and tr in uf:
        return f"api_publica_tj{uf[tr]}"
    if justica == "4":
        return f"api_publica_trf{int(tr)}"
    if justica == "5":
        return f"api_publica_trt{int(tr)}"
    if justica == "1":
        return "api_publica_stj" if tr == "00" else f"api_publica_tse"
    raise ValueError(f"tribunal não mapeado: justiça {justica}, TR {tr}")


def _post(alias: str, corpo: dict, timeout: int = 30) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{API}/{alias}/_search", data=json.dumps(corpo).encode(),
        headers={"Authorization": f"APIKey {chave()}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {}
    except urllib.error.URLError as e:
        return 0, {"erro": str(e.reason)}


def _dias(ini: str | None, fim: str | None) -> int | None:
    try:
        a = date.fromisoformat(ini[:10])
        b = date.fromisoformat(fim[:10])
    except Exception:
        return None
    return (b - a).days


def processo(numero: str) -> dict:
    """Capa e movimentos de um processo — o caso real, não a média."""
    n20 = numero_cnj(numero)
    alias = alias_tribunal(n20)
    status, body = _post(alias, {"size": 1, "query": {"match": {"numeroProcesso": n20}}})
    if status == 401:
        return _rec("Chave pública recusada pela API (HTTP 401). Atualizar a chave "
                    "em datajud-wiki.cnj.jus.br/api-publica/acesso ou definir "
                    "DATAJUD_API_KEY.", http=401)
    if status != 200:
        return _rec(f"Falha na consulta ({status}): {str(body)[:160]}", http=status)
    hits = body.get("hits", {}).get("hits", [])
    if not hits:
        return _rec("Processo não localizado no índice do tribunal (a indexação "
                    "do Datajud tem atraso; ausência não prova inexistência).",
                    status="sem_dado", numero=n20, alias=alias)
    src = hits[0].get("_source", {})
    movs = sorted(src.get("movimentos", []), key=lambda m: m.get("dataHora", ""))
    ini = src.get("dataAjuizamento")
    ult = movs[-1].get("dataHora") if movs else None
    return {
        "status": "ok", "valor": _dias(ini, ult), "unidade": "dias",
        "numero": n20, "alias": alias, "tribunal": src.get("tribunal"),
        "classe": (src.get("classe") or {}).get("nome"),
        "orgao": (src.get("orgaoJulgador") or {}).get("nome"),
        "ajuizamento": ini, "ultimo_movimento": ult,
        "n_movimentos": len(movs),
        "ultimo_nome": movs[-1].get("nome") if movs else None,
        "fonte": "CNJ — Datajud (API Pública)", "url": DOC,
        "coletado_em": _agora(),
    }


def tempo_tramitacao(classe: int = CLASSE_RESTAURACAO, alias: str = "api_publica_tjsc",
                     amostra: int = 200) -> dict:
    """Distribuição de dias (ajuizamento -> último movimento) por classe/tribunal."""
    status, body = _post(alias, {
        "size": amostra,
        "_source": ["dataAjuizamento", "movimentos.dataHora"],
        "query": {"term": {"classe.codigo": classe}},
    })
    if status == 401:
        return _rec("Chave pública recusada pela API (HTTP 401). Atualizar a chave "
                    "em datajud-wiki.cnj.jus.br/api-publica/acesso ou definir "
                    "DATAJUD_API_KEY.", http=401)
    if status != 200:
        return _rec(f"Falha na consulta ({status}): {str(body)[:160]}", http=status)
    hits = body.get("hits", {}).get("hits", [])
    dias = []
    for h in hits:
        s = h.get("_source", {})
        movs = [m.get("dataHora") for m in s.get("movimentos", []) if m.get("dataHora")]
        d = _dias(s.get("dataAjuizamento"), max(movs) if movs else None)
        if d is not None and d >= 0:
            dias.append(d)
    if not dias:
        return _rec("Amostra vazia: a classe pode não existir no índice do tribunal.",
                    status="sem_dado", alias=alias, classe=classe)
    dias.sort()
    return {
        "status": "ok", "unidade": "dias",
        "valor": round(statistics.median(dias)),
        "mediana": round(statistics.median(dias)),
        "media": round(statistics.mean(dias)),
        "p90": dias[int(len(dias) * 0.9) - 1],
        "n": len(dias), "classe": classe, "alias": alias,
        "metodo": "dias entre dataAjuizamento e o último movimento de cada processo",
        "fonte": "CNJ — Datajud (API Pública)", "url": DOC,
        "coletado_em": _agora(),
    }


def _salvar(rec: dict) -> dict:
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(rec, ensure_ascii=False, indent=1), "utf-8")
    except Exception:
        pass
    return rec


if __name__ == "__main__":
    import sys
    alvo = sys.argv[1] if len(sys.argv) > 1 else None
    out = processo(alvo) if alvo else tempo_tramitacao()
    print(json.dumps(_salvar(out), ensure_ascii=False, indent=1))
