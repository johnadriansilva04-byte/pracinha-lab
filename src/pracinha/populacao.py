"""Motor populacional — milhares de cidadãos na mesma esteira.

Diferente do motor de caso único (engine.py), aqui não há narrativa: há uma
coorte de cidadãos amostrada das distribuições reais do IBGE (PCD por idade e
por região, renda média por grupo) atravessando as estações fixas do método.

Regra da casa: a amostragem usa só o que tem fonte. O que decide o destino
(probabilidade de deferir, taxa de omissão, tempo de fila) não tem fonte
oficial — por isso entra como PARÂMETRO EXPLÍCITO de cenário, nunca como
medição. O resultado sai rotulado como cenário.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional

from .institutions import Agency, fatos_visiveis
from .model import AgentRole, Fact

# Estações fixas do percurso — a ordem é do método, não do cidadão.
ESTACOES = [
    ("cartorio", "Cartório", AgentRole.ORGAO, {"identidade"}, 6),
    ("cras", "CRAS", AgentRole.ORGAO, {"identidade", "pcd", "trajetoria"}, 6),
    ("defensoria", "Defensoria", AgentRole.DEFESA, {"identidade", "juridico"}, 6),
    ("vara", "Vara/Juiz", AgentRole.JUIZ, {"identidade", "pcd", "juridico"}, 12),
    ("mp", "Ministério Público", AgentRole.ORGAO, {"identidade", "juridico"}, 18),
]

PARAMETROS_PADRAO = {
    "registro_seletivo": 0.25,
    "sem_recibo": 0.20,
    "omissao": 0.10,
    "resposta_vazia": 0.08,
    "compromisso": 0.06,
    "p_deferir": 0.45,
    "espera_min_meses": 1,
    "espera_max_meses": 6,
}


@dataclass
class Persona:
    id: int
    pcd: bool
    faixa_idade: str
    regiao: str
    renda: Optional[float] = None


def _valor(rec):
    return rec.get("valor") if isinstance(rec, dict) and rec.get("status") == "ok" else None


def amostrar(n: int, rng: random.Random, fontes: dict) -> list[Persona]:
    """Sorteia a coorte com as prevalências do IBGE (não com números escolhidos)."""
    pcd_global = _valor(fontes.get("pcd", {}).get("censo_pct"))
    pcd_global = (pcd_global or 0) / 100.0
    por_regiao = _valor(fontes.get("pcd", {}).get("por_regiao_pnadc")) or {}
    por_idade = _valor(fontes.get("pcd", {}).get("por_idade_censo")) or {}
    renda = fontes.get("renda", {}) or {}
    renda_pcd = renda.get("valor") if renda.get("status") == "ok" else None
    renda_demais = renda.get("sem_deficiencia") if renda.get("status") == "ok" else None

    regioes = list(por_regiao.items())
    faixas = list(por_idade.items())

    pessoas = []
    for i in range(n):
        if regioes:
            regiao, p_pcd = rng.choice(regioes)
            p_pcd = p_pcd / 100.0
        else:
            regiao, p_pcd = "SEM DADO", pcd_global
        if faixas:
            faixa, _ = rng.choice(faixas)
        else:
            faixa = "SEM DADO"
        pcd = rng.random() < p_pcd
        pessoas.append(Persona(i, pcd, faixa, regiao,
                               renda_pcd if pcd else renda_demais))
    return pessoas


def _fatos(p: Persona) -> dict[str, Fact]:
    fs = [
        Fact("nome", "Nome civil", "certidao", metadados={"dominio": "identidade"}),
        Fact("nascimento", "Data de nascimento", "certidao", metadados={"dominio": "identidade"}),
        Fact("certneg", "Certidão negativa", "cartorio", metadados={"dominio": "identidade"}),
    ]
    if p.pcd:
        fs.append(Fact("pcd", "Deficiência", "BO", metadados={"dominio": "pcd", "sensivel": True}))
        fs.append(Fact("trajetoria", "Trajetória", "CRAS", metadados={"dominio": "trajetoria", "sensivel": True}))
        fs.append(Fact("prioridade", "Prioridade processual", "lei", metadados={"dominio": "juridico"}))
    return {f.id: f for f in fs}


def simular(n: int = 1000, params: Optional[dict] = None,
            seed: int = 42, fontes: Optional[dict] = None) -> dict:
    """Roda a coorte pela esteira e devolve o funil e os agregados por estrato."""
    from .sources import coletar
    fontes = fontes or coletar()
    cfg = dict(PARAMETROS_PADRAO)
    cfg.update(params or {})
    rng = random.Random(seed)

    agencias = {eid: Agency(eid, nome, papel=papel, escopo=frozenset(escopo),
                            prazo_max_meses=prazo)
                for eid, nome, papel, escopo, prazo in ESTACOES}

    funil = {eid: {"estacao": nome, "entraram": 0, "pararam": 0,
                   "vazias": 0, "seguiram": 0, "cobriram_tudo": 0}
             for eid, nome, *_ in ESTACOES}

    pessoas = amostrar(n, rng, fontes)
    saidas = {"com_direito": 0, "sem_direito": 0, "parados": 0}
    estratos = {"pcd": {"n": 0, "com_direito": 0, "delta": 0.0, "dias": 0.0},
                "demais": {"n": 0, "com_direito": 0, "delta": 0.0, "dias": 0.0}}
    delta_total = 0.0
    dias_total = 0.0
    enderecados = 0
    oportunidades = 0

    for p in pessoas:
        facts = _fatos(p)
        e = estratos["pcd" if p.pcd else "demais"]
        e["n"] += 1
        cobertos: set[str] = set()
        dias = 0
        parou = None

        for eid, nome, papel, escopo, prazo in ESTACOES:
            ag = agencias[eid]
            funil[eid]["entraram"] += 1
            visiveis = fatos_visiveis(ag, facts)

            if rng.random() < cfg["registro_seletivo"]:
                visiveis = {fid: f for fid, f in visiveis.items()
                            if not f.metadados.get("sensivel", False)}

            espera = rng.randint(cfg["espera_min_meses"], cfg["espera_max_meses"])
            dias += espera * 30
            if espera > prazo:
                funil[eid]["pararam"] += 1
                parou = eid
                break

            if rng.random() < cfg["omissao"]:
                funil[eid]["pararam"] += 1
                parou = eid
                break

            oportunidades += len(facts)
            if rng.random() < cfg["resposta_vazia"]:
                funil[eid]["vazias"] += 1
                funil[eid]["seguiram"] += 1
                continue

            if rng.random() < cfg["compromisso"]:
                funil[eid]["seguiram"] += 1
                continue

            if rng.random() > cfg["p_deferir"]:
                funil[eid]["seguiram"] += 1
                continue

            cobertos |= set(visiveis)
            enderecados += len(visiveis)
            funil[eid]["seguiram"] += 1
            if cobertos >= set(facts):
                funil[eid]["cobriram_tudo"] += 1
                break

        delta = 1.0 - len(cobertos & set(facts)) / len(facts)
        delta_total += delta
        dias_total += dias
        e["delta"] += delta
        e["dias"] += dias
        if parou:
            saidas["parados"] += 1
        elif cobertos >= set(facts):
            saidas["com_direito"] += 1
            e["com_direito"] += 1
        else:
            saidas["sem_direito"] += 1

    for e in estratos.values():
        if e["n"]:
            e["com_direito_pct"] = round(100 * e["com_direito"] / e["n"], 1)
            e["delta"] = round(e["delta"] / e["n"], 3)
            e["dias"] = round(e["dias"] / e["n"])

    return {
        "n": n,
        "seed": seed,
        "parametros": cfg,
        "hipotese": True,
        "avisos": [
            "Cenário: probabilidade de deferir, omissão, resposta vazia e espera "
            "são parâmetros escolhidos — não medições.",
            "Amostragem calibrada no IBGE: PCD por região e idade (PNAD/Censo), "
            "renda média por grupo.",
        ],
        "funil": [{"id": k, **v} for k, v in funil.items()],
        "saidas": saidas,
        "por_estrato": estratos,
        "delta_medio": round(delta_total / n, 3) if n else None,
        "dias_medios": round(dias_total / n) if n else None,
        "taxa_enderecamento": round(enderecados / oportunidades, 3) if oportunidades else None,
        "fontes_pcd": {
            "prevalencia_censo": _valor(fontes.get("pcd", {}).get("censo_pct")),
            "por_regiao": _valor(fontes.get("pcd", {}).get("por_regiao_pnadc")),
            "por_idade": _valor(fontes.get("pcd", {}).get("por_idade_censo")),
        },
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simular(1000), ensure_ascii=False, indent=1)[:1200])
