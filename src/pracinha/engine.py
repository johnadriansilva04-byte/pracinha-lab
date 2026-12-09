"""Motor de simulação de trajetórias institucionais — Pracinha.

Modelo por episódios: o cidadão peticiona numa agência; a agência processa
com delay e falhas amostradas; o resultado vira eventos no CaseLog; a
estratégia do cidadão decide o próximo passo. O ciclo
PREDITIVO→DECISÃO→REVERSA→RECURSO→PREDITIVO é o loop do episódio.

Modos de falha calibrados no dossiê civil (Relatorio-Corregedoria):
- registro_seletivo: órgão recebe A completo mas registra só o "aceitável"
- sem_recibo: atendimento sem comprovante (SavePoint falha)
- dado_errado: órgão escreve dado errado como "correto" nos autos
- compromisso_falso: promete providência e não cumpre
- omissão de escopo: B² não endereça fatos fora do seu escopo de visão
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .institutions import Agency, Petition, fatos_visiveis
from .model import (AgentRole, CaseLog, Decision, EventType, Fact, Thesis)


@dataclass
class Citizen:
    """Agente cidadão: estado factual A + portfólio de documentos + estratégia."""
    id: str
    nome: str
    facts: dict[str, Fact]          # A completo (ground truth)
    docs: set[str]                  # documentos que possui/apresenta
    vulneravel: bool = True         # perfil de seleção do "filtro" (art. eugenia burocrática)
    estrategia: str = "persistente" # persistente | desistente | litigante
    pede_tudo: bool = True          # se pede todos os fatos de A de uma vez


@dataclass
class FailureProfile:
    """Probabilidades de falha por órgão — calibráveis por cenário."""
    prob_registro_seletivo: float = 0.0
    prob_sem_recibo: float = 0.0
    prob_dado_errado: float = 0.0
    prob_compromisso_falso: float = 0.0
    prob_omissao_resposta: float = 0.0
    delay_min_meses: int = 1
    delay_max_meses: int = 6


@dataclass
class EpisodeResult:
    agencia_id: str
    tipo: str
    desfecho: str          # deferido | indeferido | omissao | timeout | compromisso
    delta: float
    fatos_perdidos: tuple[str, ...] = ()


def _decidir(ag: Agency, cid: Citizen, pet: Petition, rng: random.Random,
             falhas: FailureProfile) -> tuple[Optional[Decision], list]:
    """Gera B²/D do órgão. Retorna (decisão ou None=omissão, eventos_aux)."""
    eventos = []
    visiveis = fatos_visiveis(ag, cid.facts)

    # 1) registro seletivo: o órgão 'vê' tudo na petição mas registra só o aceitável
    if rng.random() < falhas.prob_registro_seletivo:
        registrados = {fid: f for fid, f in visiveis.items()
                       if f.metadados.get("sensivel", False) is False}
        eventos.append((EventType.REGISTRO_SELETIVO, registrados))
        visiveis = registrados

    # 2) omissão de resposta a dever de motivação
    if rng.random() < (ag.prob_omissao + falhas.prob_omissao_resposta):
        return None, eventos

    # 3) decisão de mérito sobre o que ficou visível
    procede = pet.contexto.get("pedido_procedente", True)
    # o órgão só 'endereça' fatos que pediu explicitamente E que vê
    pedidos = set(pet.contexto.get("pede", ()))
    if pet.contexto.get("pede_tudo"):
        pedidos |= set(visiveis)
    cobre = tuple(fid for fid in pedidos if fid in visiveis)

    # 4) dado errado: órgão grava valor divergente como correto (caso real: 02/06)
    if rng.random() < falhas.prob_dado_errado:
        eventos.append((EventType.INCONSISTENCIA, "dado_errado_escrito"))

    return Decision(
        resultado="deferido" if procede else "indeferido",
        espaco_juridico=pet.tipo,
        confronto=pet.contexto.get("confronto", 1),
        fundamentacao=pet.contexto.get("fundamentacao", "decisão de mérito"),
        cobre_fatos=cobre,
    ), eventos


def simular_episcodio(log: CaseLog, cid: Citizen, ag: Agency, pet: Petition,
                      rng: random.Random, falhas: FailureProfile,
                      espera_meses: int) -> EpisodeResult:
    """Um ciclo petição→processamento→decisão. Avança o relógio do caso."""
    t_decisao = date.fromordinal(pet.t_entrada.toordinal() + espera_meses * 30)

    # fila: timeout se espera > prazo
    if espera_meses > ag.prazo_max_meses:
        log.emit(t_decisao, ag.id, ag.papel, EventType.TIMEOUT_FILA,
                 A_visivel=tuple(fatos_visiveis(ag, cid.facts)),
                 metadados={"espera_meses": espera_meses})
        return EpisodeResult(ag.id, pet.tipo, "timeout", 1.0)

    # SavePoint: sem recibo = a entrega do cidadão não vira evidência
    if rng.random() < falhas.prob_sem_recibo:
        log.emit(pet.t_entrada, ag.id, ag.papel, EventType.EVIDENCIA,
                 metadados={"recibo_emitido": False})
    else:
        log.emit(pet.t_entrada, ag.id, ag.papel, EventType.EVIDENCIA,
                 evidencia=(f"recibo_{ag.id}_{pet.id}",))

    D, aux = _decidir(ag, cid, pet, rng, falhas)
    for tipo_aux, payload in aux:
        if tipo_aux == EventType.REGISTRO_SELETIVO:
            log.emit(t_decisao, ag.id, ag.papel, tipo_aux,
                     A_visivel=tuple(payload.keys()),
                     metadados={"registrados": sorted(payload)})
        else:
            log.emit(t_decisao, ag.id, ag.papel, tipo_aux,
                     metadados={"detalhe": str(payload)})

    if D is None:
        log.emit(t_decisao, ag.id, ag.papel, EventType.OMISSAO,
                 A_visivel=tuple(fatos_visiveis(ag, cid.facts)))
        return EpisodeResult(ag.id, pet.tipo, "omissao", 1.0)

    # compromisso falso: órgão promete mas não entrega D substantivo
    if rng.random() < falhas.prob_compromisso_falso:
        log.emit(t_decisao, ag.id, ag.papel, EventType.COMPROMISSO,
                 metadados={"promessa": "será alterado", "cumprido": False})
        return EpisodeResult(ag.id, pet.tipo, "compromisso", 1.0,
                             fatos_perdidos=tuple(cid.facts))

    log.emit(t_decisao, ag.id, ag.papel, EventType.DECISAO,
             A_visivel=tuple(fatos_visiveis(ag, cid.facts)),
             D=D)

    from .model import desvio
    cobertos = set(D.cobre_fatos)
    perdidos = tuple(fid for fid in cid.facts if fid not in cobertos)
    return EpisodeResult(ag.id, pet.tipo, D.resultado, desvio(D, cid.facts),
                         fatos_perdidos=perdidos)


def proxima_acao(cid: Citizen, resultado: EpisodeResult,
                 agências: dict[str, Agency], rng: random.Random) -> Optional[Petition]:
    """Estratégia do cidadão — o B¹ do próximo confronto.

    Modo inverso embutido: se a decisão deixou fatos de fora (lacuna na tese
    do Estado), o cidadão peticiona de novo mirando exatamente a lacuna.
    """
    if cid.estrategia == "desistente":
        return None
    # se deferido e cobriu o pedido principal, cidadão encerra
    if resultado.desfecho == "deferido" and not resultado.fatos_perdidos:
        return None
    # escolhe próximo órgão: o que ainda não foi tentado, ou recurso na mesma
    candidatos = [a for a in agências.values()
                  if a.id != resultado.agencia_id]
    if not candidatos:
        return None
    # cidadão vulnerável 'insiste' mais (mais tentativas)
    if cid.vulneravel and rng.random() < 0.7:
        alvo = rng.choice(candidatos)
        return Petition(
            id=f"pet_{len(alvo.fila)+1}_{rng.randint(100,999)}",
            cidadao=cid.id, tipo="reiteracao_" + resultado.tipo,
            docs=frozenset(cid.docs), t_entrada=None,
            contexto={"confronto": 3, "pede": resultado.fatos_perdidos,
                      "pede_tudo": bool(resultado.fatos_perdidos),
                      "pedido_procedente": True,
                      "fundamentacao": "réplica sobre lacuna da decisão anterior"},
        )
    return None
