"""Núcleo computacional do Método Pracinha — fórmula canônica A + B¹/B₂ = D.

Implementa o esquema de eventos da especificação v0.1
(spec/metodo-pracinha-especificacao-v0.1.md):

  A   = realidade factual (fatos de direito positivo, incontroversos)
  B¹  = tese do cidadão   (ímpar: 1,3,5,7...)
  B²  = tese do Estado    (par:   2,4,6,8...)
  D   = decisão institucional

Todo evento é imutável e append-only — equivalente computacional do dossiê.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from enum import Enum
from typing import Any, Iterable, Optional


# ---------------------------------------------------------------- eventos

class EventType(str, Enum):
    PETICAO = "peticao"                    # cidadão protocolou algo (B¹ produzido)
    MANIFESTACAO = "manifestacao"          # órgão respondeu (B² produzido)
    DECISAO = "decisao"                    # D emitida
    OMISSAO = "omissao_detectada"          # dever de resposta não cumprido
    ARQUIVAMENTO = "arquivamento"
    RECURSO = "recurso"
    EVIDENCIA = "evidencia"                # SavePoint: prova preservada
    TIMEOUT_FILA = "timeout_fila"          # fila estourou prazo sem decisão
    INCONSISTENCIA = "inconsistencia"      # contradição factual detectada (ex.: data futura)
    COMPROMISSO = "compromisso"            # órgão prometeu providência ("será alterado")
    REGISTRO_SELETIVO = "registro_seletivo"# órgão recebeu A completo mas registrou só o "aceitável"
    RESPOSTA_VAZIA = "resposta_vazia"      # respondeu o protocolo e não endereçou nenhum fato de A
    PETICAO_PENDENTE = "peticao_pendente"  # B¹ protocolado, D ainda não emitido
    ATO = "ato_ordinatorio"                # o processo anda sem decidir nada


class AgentRole(str, Enum):
    CIDADAO = "cidadao"
    ORGAO = "orgao"
    JUIZ = "juiz"
    DEFESA = "defesa"
    PERICIA = "pericia"
    CONTROLE = "controle"          # corregedoria / ouvidoria
    OUTRO = "outro"


@dataclass(frozen=True)
class Fact:
    """Um elemento de A: fato de direito positivo, incontroverso e palpável.

    admissivel=True somente se verificável em documento primário com fé pública
    e reconhecido pelo próprio Estado.
    """
    id: str
    descricao: str
    fonte: str                     # ex.: "certidao_cartorio", "CF_art5", "BO_0513802"
    admissivel: bool = True
    metadados: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Thesis:
    """Uma tese B (B¹ cidadão ou B² Estado) num confronto k."""
    confronto: int                 # k: B¹_k vs B²_k
    lado: str                      # "cidadao" | "estado"
    texto: str
    base_em: tuple[str, ...] = ()  # ids de Fact que sustentam a tese
    t: Optional[date] = None


class NaturezaDireito(str, Enum):
    """O que se pede ao Estado — muda a régua da negativa.

    SUBSISTENCIAL: sem isso a pessoa não pratica ato da vida civil (nome,
        registro, documento). Se o fato é verdadeiro, não há o que ponderar.
    INTERPRETATIVO: depende de leitura de norma, prova controvertida ou
        valoração — a negativa é discutível.
    BENEFICIO: vantagem, gozo ou liberalidade — a negativa é escolha legítima.
    """

    SUBSISTENCIAL = "subsistencial"
    INTERPRETATIVO = "interpretativo"
    BENEFICIO = "beneficio"


@dataclass(frozen=True)
class Direito:
    """O direito reivindicado (B¹) e a natureza dele.

    `solido` é a distinção que importa: direito subsistencial, não
    interpretativo e não renunciável. Negá-lo não é exercer discricionariedade.
    """
    id: str                        # id do Fact que representa o direito
    rotulo: str
    natureza: NaturezaDireito = NaturezaDireito.INTERPRETATIVO
    interpretativo: bool = True
    renunciavel: bool = True
    fundamento: str = ""
    fonte: str = ""

    @property
    def solido(self) -> bool:
        return (self.natureza is NaturezaDireito.SUBSISTENCIAL
                and not self.interpretativo
                and not self.renunciavel)


@dataclass(frozen=True)
class Decision:
    """D: resultado da confrontação B¹ ⨯ B² sobre A num espaço jurídico."""
    resultado: str                 # "deferido" | "indeferido" | "parcial" | "omissao" | "arquivado"
    espaco_juridico: str           # ex.: "retificacao_registro", "execucao_ANPP"
    confronto: int
    fundamentacao: str = ""
    cobre_fatos: tuple[str, ...] = ()   # quais fatos de A a decisão endereçou
    t: Optional[date] = None


@dataclass(frozen=True)
class Event:
    """Unidade mínima do log — append-only, imutável."""
    seq: int
    t: date
    caso_id: str
    agente: str
    papel: AgentRole
    tipo: EventType
    A_visivel: tuple[str, ...] = ()      # ids de Fact visíveis ao agente
    B1: Optional[Thesis] = None
    B2: Optional[Thesis] = None
    D: Optional[Decision] = None
    evidencia: tuple[str, ...] = ()      # ponteiros SavePoint
    metadados: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["t"] = self.t.isoformat()
        d["papel"] = self.papel.value
        d["tipo"] = self.tipo.value
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


class CaseLog:
    """Log imutável de um caso — o 'dossiê computacional'."""

    def __init__(self, caso_id: str):
        self.caso_id = caso_id
        self._events: list[Event] = []
        self._facts: dict[str, Fact] = {}

    # -- fatos (A) ------------------------------------------------------
    def add_fact(self, fact: Fact) -> None:
        if not fact.admissivel:
            raise ValueError(f"Fato não admissível em A: {fact.id} ({fact.descricao})")
        self._facts[fact.id] = fact

    def fact(self, fid: str) -> Fact:
        return self._facts[fid]

    @property
    def facts(self) -> dict[str, Fact]:
        return dict(self._facts)

    # -- eventos ---------------------------------------------------------
    def append(self, evento: Event) -> Event:
        if evento.caso_id != self.caso_id:
            raise ValueError("Evento de outro caso")
        object.__setattr__(evento, "seq", len(self._events) + 1)
        self._events.append(evento)
        return evento

    def emit(self, t, agente, papel, tipo, **kw) -> Event:
        return self.append(Event(seq=0, t=t, caso_id=self.caso_id,
                                 agente=agente, papel=papel, tipo=tipo, **kw))

    @property
    def events(self) -> tuple[Event, ...]:
        return tuple(self._events)

    # -- consultas --------------------------------------------------------
    def confrontos(self) -> dict[int, dict[str, Optional[Thesis]]]:
        """Agrupa B¹/B² por número de confronto."""
        out: dict[int, dict] = {}
        for e in self._events:
            for th in (e.B1, e.B2):
                if th is None:
                    continue
                slot = out.setdefault(th.confronto, {})
                slot["cidadao" if th.lado == "cidadao" else "estado"] = th
        return out

    def decisoes(self) -> list[Decision]:
        return [e.D for e in self._events if e.D is not None]


# ---------------------------------------------------------------- métricas

def desvio(decisao: Decision, facts: dict[str, Fact]) -> float:
    """δ ∈ [0,1]: fração dos fatos admissíveis de A NÃO endereçados por D.

    δ=0 → decisão cobriu toda a base factual;
    δ=1 → decisão ignorou completamente A.
    Decisão do tipo 'omissao'/'arquivado' tem δ=1 por definição.
    """
    if not facts:
        return 0.0
    if decisao.resultado in ("omissao", "arquivado"):
        return 1.0
    cobertos = set(decisao.cobre_fatos)
    return 1.0 - len(cobertos & set(facts)) / len(facts)


def fragmentacao(log: CaseLog) -> dict:
    """Índice de fracionamento: órgãos envolvidos × perda de visão de A.

    Retorna quantos agentes-órgão distintos tocaram o caso e a fração média
    de fatos de A que cada um NÃO viu (A_visivel).
    """
    orgaos = {e.agente for e in log.events
              if e.papel in (AgentRole.ORGAO, AgentRole.JUIZ, AgentRole.DEFESA,
                             AgentRole.PERICIA, AgentRole.CONTROLE)}
    if not orgaos or not log.facts:
        return {"n_orgaos": len(orgaos), "perda_visao_media": 0.0}
    perdas = []
    for e in log.events:
        if e.A_visivel and e.papel != AgentRole.CIDADAO:
            vis = set(e.A_visivel)
            perdas.append(1.0 - len(vis & set(log.facts)) / len(log.facts))
    return {
        "n_orgaos": len(orgaos),
        "orgaos": sorted(orgaos),
        "perda_visao_media": sum(perdas) / len(perdas) if perdas else 0.0,
        "n_eventos": len(log.events),
    }


def omissoes(log: CaseLog) -> list[Event]:
    """Eventos de omissão detectada (dever de resposta não cumprido)."""
    return [e for e in log.events if e.tipo == EventType.OMISSAO]


def respostas_vazias(log: CaseLog) -> list[Event]:
    """Manifestações que existiram formalmente mas não endereçaram fato de A.

    Distinção que o registro comum apaga: o protocolo foi respondido
    (não é omissão) e, ainda assim, nenhuma pergunta foi respondida.
    """
    return [e for e in log.events if e.tipo == EventType.RESPOSTA_VAZIA]


def taxa_enderecamento(log: CaseLog) -> Optional[float]:
    """Fração dos fatos de A endereçados pelas manifestações do Estado.

    Conta toda manifestação (decisão, resposta vazia) como uma oportunidade
    de endereçar A; resposta vazia entra no denominador e não soma cobertura.
    """
    if not log.facts:
        return None
    manifestacoes = [e for e in log.events
                     if e.tipo in (EventType.DECISAO, EventType.RESPOSTA_VAZIA)]
    if not manifestacoes:
        return None
    cobertos = sum(len(set(e.D.cobre_fatos) & set(log.facts))
                   for e in manifestacoes if e.D is not None)
    return round(cobertos / (len(manifestacoes) * len(log.facts)), 3)


def tempo_ate_direito(log: CaseLog, direito_id: str, t_conclusao: Optional[date] = None) -> Optional[int]:
    """Dias entre o primeiro evento do caso e o evento que efetiva o direito.

    `direito_id` é o id do Fact que representa o direito pleiteado.
    Retorna None se o direito nunca foi efetivado no log.
    """
    inicio = log.events[0].t if log.events else None
    alvo = t_conclusao
    for e in log.events:
        if e.D and direito_id in e.D.cobre_fatos and e.D.resultado == "deferido":
            alvo = e.t
            break
    if inicio is None or alvo is None:
        return None
    return (alvo - inicio).days


def _enderecado(log: CaseLog, fato_id: Optional[str]) -> bool:
    """Alguma decisão de D cobriu esse fato de A?"""
    if not fato_id:
        return False
    return any(fato_id in tuple(d.cobre_fatos or ()) for d in log.decisoes())


def relatorio(log: CaseLog, direito: Optional[Direito] = None,
              dano_politico: Optional[dict] = None) -> dict:
    """Resumo Pracinha de um caso: desvio total, fragmentação, omissões.

    `direito` diz o que se pediu e de que natureza; `dano_politico` é a
    alegação da peça de que a negativa atinge a cidadania, não uma vantagem.
    Ambos entram no relatório com o campo `enderecado`, calculado a partir
    das decisões — não é rótulo escrito à mão.
    """
    ds = log.decisoes()
    out = {
        "caso_id": log.caso_id,
        "n_fatos_A": len(log.facts),
        "n_eventos": len(log.events),
        "n_confrontos": len(log.confrontos()),
        "desvios": [round(desvio(d, log.facts), 3) for d in ds],
        "desvio_medio": round(sum(desvio(d, log.facts) for d in ds) / len(ds), 3) if ds else None,
        "fragmentacao": fragmentacao(log),
        "n_omissoes": len(omissoes(log)),
        "n_respostas_vazias": len(respostas_vazias(log)),
        "taxa_enderecamento": taxa_enderecamento(log),
        "n_pendencias": len([e for e in log.events
                             if e.tipo == EventType.PETICAO_PENDENTE]),
        "duracao_dias": (log.events[-1].t - log.events[0].t).days if len(log.events) > 1 else 0,
    }

    if direito is not None:
        enderecado = _enderecado(log, direito.id)
        out["direito"] = {
            "id": direito.id,
            "rotulo": direito.rotulo,
            "natureza": direito.natureza.value,
            "interpretativo": direito.interpretativo,
            "renunciavel": direito.renunciavel,
            "solido": direito.solido,
            "fundamento": direito.fundamento,
            "fonte": direito.fonte,
            "enderecado": enderecado,
        }
        out["negacao_de_direito_solido"] = bool(direito.solido and not enderecado)

    if dano_politico is not None:
        fid = dano_politico.get("fato_id")
        out["dano_politico"] = {
            "presente": bool(dano_politico.get("presente")),
            "descricao": dano_politico.get("descricao", ""),
            "fonte": dano_politico.get("fonte", ""),
            "fato_id": fid,
            "enderecado": _enderecado(log, fid),
        }

    return out
