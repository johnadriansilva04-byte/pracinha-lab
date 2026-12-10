"""Serviço de simulação do Laboratório Pracinha — genérico por caso.

Cada caso é um JSON em ui/casos/: fatos (A), órgãos (com escopo de visão)
e roteiro de episódios com datas reais. O motor é o mesmo para todos.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.model import (CaseLog, Fact, relatorio, AgentRole, EventType,
                            desvio, Decision, Thesis, Direito, NaturezaDireito)
from pracinha.institutions import Agency, Petition
from pracinha.engine import Citizen, FailureProfile, _decidir
from pracinha.sources import coletar

CASOS_DIR = Path(__file__).resolve().parent / "casos"
PAPEIS = {"juiz": AgentRole.JUIZ, "defesa": AgentRole.DEFESA,
          "orgao": AgentRole.ORGAO, "pericia": AgentRole.PERICIA,
          "controle": AgentRole.CONTROLE}

CHAVES_FALHA = ("registro_seletivo", "sem_recibo", "dado_errado",
                "compromisso_falso", "omissao_resposta")


class DadosInsuficientes(RuntimeError):
    """Modo REALIDADE sem fontes calibradas para todos os parâmetros."""

    def __init__(self, faltando):
        self.faltando = list(faltando)
        super().__init__("Faltam fontes calibradas: " + "; ".join(self.faltando))


def _direito(case: dict) -> Direito | None:
    d = case.get("direito")
    if not d:
        return None
    try:
        natureza = NaturezaDireito(d.get("natureza", "interpretativo"))
    except ValueError:
        natureza = NaturezaDireito.INTERPRETATIVO
    return Direito(id=d.get("id", ""), rotulo=d.get("rotulo", ""),
                   natureza=natureza,
                   interpretativo=bool(d.get("interpretativo", True)),
                   renunciavel=bool(d.get("renunciavel", True)),
                   fundamento=d.get("fundamento", ""), fonte=d.get("fonte", ""))


def listar_casos() -> list[dict]:
    out = []
    for p in sorted(CASOS_DIR.glob("*.json")):
        c = json.loads(p.read_text("utf-8"))
        d = c.get("direito") or {}
        out.append({"id": p.stem, "nome": c["nome"], "sub": c.get("sub", ""),
                    "direito": ({"rotulo": d.get("rotulo", ""),
                                 "natureza": d.get("natureza", ""),
                                 "solido": bool(d.get("natureza") == "subsistencial"
                                                and not d.get("interpretativo", True)
                                                and not d.get("renunciavel", True))}
                                if d else None)})
    return out


def carregar_caso(case_id: str) -> dict:
    return json.loads((CASOS_DIR / f"{case_id}.json").read_text("utf-8"))


def _montar(case: dict, params: dict):
    cid = Citizen(
        id=case["id"], nome=case["nome"],
        facts={f["id"]: Fact(f["id"], f["rotulo"], f["fonte"],
                             metadados={"dominio": f.get("dominio", "geral"),
                                        "sensivel": f.get("sensivel", False)})
               for f in case["fatos"]},
        docs={"certidao", "bo", "anpp", "comprovantes"},
        vulneravel=True, estrategia="persistente",
    )
    ags = {o["id"]: Agency(o["id"], o["nome"], papel=PAPEIS.get(o["papel"], AgentRole.ORGAO),
                           escopo=frozenset(o.get("visao", [])),
                           docs_exigidos=frozenset(o.get("docs", [])),
                           prazo_max_meses=o.get("prazo", 6))
           for o in case["orgaos"]}
    falhas = FailureProfile(
        prob_registro_seletivo=params.get("registro_seletivo", 0.0),
        prob_sem_recibo=params.get("sem_recibo", 0.0),
        prob_dado_errado=params.get("dado_errado", 0.0),
        prob_compromisso_falso=params.get("compromisso_falso", 0.0),
        prob_omissao_resposta=params.get("omissao_resposta", 0.0),
    )
    return cid, ags, falhas


def rodar(case_id: str, params: dict) -> dict:
    modo = params.get("modo", "contrafactual")
    fontes = coletar()
    faltando = [r["rotulo"] for r in fontes.get("ui", []) if r["status"] != "ok"]
    if modo == "realidade" and faltando:
        raise DadosInsuficientes(faltando)

    case = carregar_caso(case_id)
    cid, ags, falhas = _montar(case, params)
    avisos = []
    if modo != "realidade":
        avisos.append("Cenário hipotético: as taxas de falha são intervenções "
                      "escolhidas, não parâmetros medidos.")
        nao_informadas = [c for c in CHAVES_FALHA if c not in params]
        if nao_informadas:
            avisos.append("Sem valor informado (efeito desativado): "
                          + ", ".join(nao_informadas))
        if faltando:
            avisos.append("SEM DADO, fora do modelo: " + "; ".join(faltando))
    rng = random.Random(params.get("seed", 42))
    log = CaseLog(f"lab_{case_id}")
    for f in cid.facts.values():
        log.add_fact(f)

    eventos = []
    ultima = None
    for passo in case["roteiro"]:
        ag = ags[passo["orgao"]]
        data_str = passo.get("data")
        if data_str:
            a, m, d = map(int, data_str.split("-"))
            t_entrada = date(a, m, d)
        else:
            t_entrada = ultima or date(2026, 1, 1)
        ultima = t_entrada
        visiveis = {fid: f for fid, f in cid.facts.items()
                    if f.metadados.get("dominio", "geral") in ag.escopo}

        if passo.get("evento") == "resposta_vazia":
            Dv = Decision(resultado="resposta_vazia",
                          espaco_juridico=passo.get("espaco", "controle"),
                          confronto=passo.get("confronto", 1),
                          fundamentacao=passo.get("detalhe", ""),
                          cobre_fatos=(), t=t_entrada)
            log.emit(t_entrada, ag.id, ag.papel, EventType.RESPOSTA_VAZIA,
                     A_visivel=tuple(visiveis), D=Dv)
            eventos.append({"t": t_entrada.isoformat(), "orgao": ag.nome,
                            "tipo": "resposta_vazia",
                            "detalhe": passo.get("detalhe", ""),
                            "sem_data": not data_str})
            continue

        if passo.get("decisao"):
            spec = passo["decisao"]
            D = Decision(resultado=spec.get("resultado", "indeferido"),
                         espaco_juridico=passo.get("tipo", ""),
                         confronto=passo.get("confronto", 1),
                         fundamentacao=passo.get("detalhe", ""),
                         cobre_fatos=tuple(spec.get("cobre", ())), t=t_entrada)
            log.emit(t_entrada, ag.id, ag.papel, EventType.DECISAO,
                     A_visivel=tuple(visiveis), D=D)
            eventos.append({"t": t_entrada.isoformat(), "orgao": ag.nome,
                            "tipo": "decisao",
                            "detalhe": f"{D.resultado} · cobriu {len(D.cobre_fatos)}/{len(cid.facts)} fatos · {passo.get('detalhe','')}",
                            "delta": desvio(D, cid.facts)})
            continue

        if passo.get("evento") == "manifestacao":
            th = Thesis(confronto=passo.get("confronto", 1), lado="estado",
                        texto=passo.get("tipo", ""), t=t_entrada)
            log.emit(t_entrada, ag.id, ag.papel, EventType.MANIFESTACAO,
                     A_visivel=tuple(visiveis), B2=th)
            eventos.append({"t": t_entrada.isoformat(), "orgao": ag.nome,
                            "tipo": "manifestacao", "detalhe": passo.get("detalhe", "")})
            continue

        if passo.get("evento") == "ato":
            log.emit(t_entrada, ag.id, ag.papel, EventType.ATO,
                     A_visivel=tuple(visiveis))
            eventos.append({"t": t_entrada.isoformat(), "orgao": ag.nome,
                            "tipo": "ato", "detalhe": passo.get("detalhe", ""),
                            "sem_data": not data_str})
            continue

        if passo.get("aguardando"):
            th = Thesis(confronto=passo.get("confronto", 1), lado="cidadao",
                        texto=passo.get("tipo", ""), t=t_entrada)
            log.emit(t_entrada, ag.id, ag.papel, EventType.PETICAO_PENDENTE,
                     A_visivel=tuple(visiveis), B1=th)
            eventos.append({"t": t_entrada.isoformat(), "orgao": ag.nome,
                            "tipo": "peticao_pendente",
                            "detalhe": passo.get("detalhe", ""),
                            "sem_data": not data_str})
            continue

        espera = passo.get("espera_meses", rng.randint(1, 3))
        pet = Petition(
            id=f"pet_{len(eventos)}", cidadao=cid.id,
            tipo=passo["tipo"], docs=frozenset(cid.docs),
            t_entrada=t_entrada.toordinal(),
            contexto={"confronto": passo.get("confronto", 1),
                      "pede": tuple(cid.facts), "pede_tudo": True,
                      "pedido_procedente": passo.get("procedente", True),
                      "fundamentacao": passo.get("detalhe", "")},
        )
        D, aux = _decidir(ag, cid, pet, rng, falhas)
        t_dec = date.fromordinal(t_entrada.toordinal() + espera * 30)

        if rng.random() < falhas.prob_sem_recibo:
            eventos.append({"t": t_entrada.isoformat(), "orgao": ag.nome,
                            "tipo": "sem_recibo", "detalhe": passo.get("detalhe", "")})
        else:
            eventos.append({"t": t_entrada.isoformat(), "orgao": ag.nome,
                            "tipo": "recibo", "detalhe": passo.get("detalhe", "")})

        for tipo_aux, payload in aux:
            if tipo_aux == EventType.REGISTRO_SELETIVO:
                eventos.append({"t": t_dec.isoformat(), "orgao": ag.nome,
                                "tipo": "registro_seletivo",
                                "detalhe": f"recebeu {len(cid.facts)} fatos, registrou {len(payload)}"})
            else:
                eventos.append({"t": t_dec.isoformat(), "orgao": ag.nome,
                                "tipo": "inconsistencia", "detalhe": str(payload)})

        if D is None:
            log.emit(t_dec, ag.id, ag.papel, EventType.OMISSAO, A_visivel=tuple(visiveis))
            eventos.append({"t": t_dec.isoformat(), "orgao": ag.nome,
                            "tipo": "omissao", "detalhe": "não respondeu à obrigação"})
        elif rng.random() < falhas.prob_compromisso_falso:
            log.emit(t_dec, ag.id, ag.papel, EventType.COMPROMISSO)
            eventos.append({"t": t_dec.isoformat(), "orgao": ag.nome,
                            "tipo": "compromisso", "detalhe": "promessa sem cumprimento"})
        else:
            log.emit(t_dec, ag.id, ag.papel, EventType.DECISAO,
                     A_visivel=tuple(visiveis), D=D)
            delta = desvio(D, cid.facts)
            cobertos = len(set(D.cobre_fatos) & set(cid.facts))
            eventos.append({"t": t_dec.isoformat(), "orgao": ag.nome,
                            "tipo": "decisao", "detalhe": f"{D.resultado} · cobriu {cobertos}/{len(cid.facts)} fatos",
                            "delta": delta})

    eventos.sort(key=lambda e: e["t"])
    return {"caso": {"id": case_id, "nome": case["nome"], "sub": case.get("sub", "")},
            "modo": modo,
            "hipotese": modo != "realidade",
            "avisos": avisos,
            "fontes": {"gerado_em": fontes.get("gerado_em"),
                       "faltando": faltando},
            "fatos": [{"id": f["id"], "rotulo": f["rotulo"]} for f in case["fatos"]],
            "controle": case.get("controle"),
            "autos": case.get("autos"),
            "orgaos": [{"id": o["id"], "nome": o["nome"], "visao": o.get("visao", [])}
                       for o in case["orgaos"]],
            "eventos": eventos,
            "metricas": json.loads(json.dumps(
                relatorio(log, direito=_direito(case),
                          dano_politico=case.get("dano_politico")), default=list))}


if __name__ == "__main__":
    print(json.dumps(rodar("civil_tjsc", {}), ensure_ascii=False, default=list)[:800])
