"""Modelo de instituições para o motor de trâmite Pracinha.

Cada agência é um autômato com:
- escopo de visibilidade: quais domínios de A ela enxerga (o "filtro")
- documentos exigidos para processar
- capacidade por período e prazo máximo de fila
- regra de decisão: o que ela produz como B²/D a partir do que vê

Referência: especificação v0.1, §2.1 (filtro de fracionamento) e §4 (eventos).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable, Optional

from .model import AgentRole, Decision, EventType, Fact, Thesis


@dataclass
class Agency:
    """Órgão/instituição do sistema simulado."""
    id: str
    nome: str
    papel: AgentRole = AgentRole.ORGAO

    # visibilidade: domínios de fatos que o órgão enxerga
    # ex.: {"identidade"} vê nome/nascimento; {"identidade","pcd"} vê tudo
    escopo: frozenset = frozenset()

    # documentos exigidos para aceitar a demanda (ids de 'tipo de documento')
    docs_exigidos: frozenset = frozenset()

    # operação
    capacidade_por_mes: int = 1        # demandas processadas por mês
    prazo_max_meses: int = 12          # fila estoura -> timeout
    prob_omissao: float = 0.0          # prob. de não responder dever de motivação

    # regra de decisão: (agencia, fatos_visiveis, docs_ok, ctx) -> Decision|None
    # None = omissão (não decidiu)
    decisor: Optional[Callable] = None

    fila: list = field(default_factory=list, repr=False)


@dataclass
class Petition:
    """Demanda do cidadão entrando na fila de uma agência."""
    id: str
    cidadao: str
    tipo: str                    # ex.: "retificacao_registro", "prioridade_pcd"
    docs: frozenset              # documentos apresentados
    t_entrada: int               # passo temporal (mês)
    contexto: dict = field(default_factory=dict)


def fatos_visiveis(agencia: Agency, facts: dict[str, Fact]) -> dict[str, Fact]:
    """Filtra A pelo escopo do órgão — o mecanismo do filtro de fracionamento."""
    return {fid: f for fid, f in facts.items()
            if f.metadados.get("dominio", "identidade") in agencia.escopo}


def decisao_padrao(agencia: Agency, visiveis: dict[str, Fact],
                   petition: Petition, rng: random.Random) -> Optional[Decision]:
    """Regra decisória genérica:

    - se faltam documentos exigidos -> indeferido por falta de doc
    - se omissão sorteada -> None (gera evento OMISSAO)
    - senão -> deferido/indeferido conforme 'pedido_procedente' no contexto,
      cobrindo apenas os fatos visíveis que foram endereçados
    """
    if not agencia.docs_exigidos.issubset(petition.docs):
        return Decision(
            resultado="indeferido",
            espaco_juridico=petition.tipo,
            confronto=petition.contexto.get("confronto", 1),
            fundamentacao="documentação incompleta",
            cobre_fatos=(),
        )
    if rng.random() < agencia.prob_omissao:
        return None  # omissão
    procede = petition.contexto.get("pedido_procedente", True)
    enderecados = tuple(fid for fid in visiveis
                        if petition.contexto.get("pede", ()).__contains__(fid)
                        or fid in petition.contexto.get("pede_tudo", ()))
    return Decision(
        resultado="deferido" if procede else "indeferido",
        espaco_juridico=petition.tipo,
        confronto=petition.contexto.get("confronto", 1),
        fundamentacao="decisão de mérito",
        cobre_fatos=enderecados,
    )
