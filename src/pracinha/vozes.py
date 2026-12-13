"""As duas vozes do processo.

B¹ é o que o assistido contou — mensagem, relato, declaração dele.
B₂ é o que a instituição escreveu ao juízo — petição, ofício, parecer.

A peça da Defensoria é B₂ mesmo quando narra a fala do assistido: ali dentro
existe um trecho em que a voz é B¹ (o que ele informou) e o resto é a voz da
instituição (o que ela pediu). Comparar as duas é o que revela o pedido que
ficou pelo caminho: o assistido disse que tem deficiência visual, a peça pediu
tutela de urgência e não pediu prioridade de tramitação.
"""

from __future__ import annotations

import re

from .extrair import normalizar, sentencas

RELATO = re.compile(
    r"\b(?:informa|informou|informando|relata|relatou|declara|declarou|narra|"
    r"narrou|conta|contou|alega|alegou|esclarece|esclareceu|diz que|disse que|"
    r"afirma|afirmou)\b", re.I)

INSTITUICAO = re.compile(
    r"defensoria p[úu]blica|defensor(?:a)? p[úu]blic[oa]|minist[ée]rio p[úu]blico|"
    r"procuradoria|promotoria", re.I)

NECESSIDADES = (
    {
        "id": "prioridade-deficiencia",
        "rotulo": "prioridade de tramitação por deficiência",
        "relato": r"defici[êe]ncia visual|deficiente visual|baixa vis[ãa]o|"
                  r"n[ãa]o enxerga|cegueira|\bcego\b|\bpcd\b|"
                  r"defici[êe]ncia f[íi]sica|autismo|transtorno do espectro",
        "pedido": r"prioridade|priorit[áa]ri|prefer[êe]ncia de tramita|"
                  r"tramita[çc][ãa]o preferencial",
    },
    {
        "id": "gratuidade",
        "rotulo": "gratuidade de justiça",
        "relato": r"n[ãa]o tenho condi[çc][õo]es|sem condi[çc][õo]es financeiras|"
                  r"sem renda|desempregad|passando necessidade|"
                  r"n[ãa]o tenho como pagar",
        "pedido": r"gratuidade|justi[çc]a gratuita|assist[êe]ncia judici[áa]ria|"
                  r"isen[çc][ãa]o de custas",
    },
    {
        "id": "urgencia",
        "rotulo": "tutela de urgência",
        "relato": r"risco de (?:morte|vida|sa[úu]de|integridade|agravar)|"
                  r"urgente|n[ãa]o pode esperar|dor intensa|"
                  r"agravamento|piorando",
        "pedido": r"tutela|liminar|urg[êe]ncia|cautelar",
    },
)


def e_institucional(texto: str) -> bool:
    return bool(INSTITUICAO.search(texto or ""))


PEDIDO = re.compile(
    r"^\s*(?:DO[S]?\s+PEDIDO[S]?|PEDIDO[S]?\b|REQUER(?:IMENTO)?\b|"
    r"DIANTE\s+DO\s+EXPOSTO|PELO\s+EXPOSTO|ISTO\s+POSTO|REQUER-SE|"
    r"ANTE\s+O\s+EXPOSTO)", re.I | re.M)


def dividir_peca(texto: str) -> tuple[str, str]:
    """Narrativa (o caso que se conta) × pedido (o que se quer do juízo)."""
    texto = texto or ""
    m = PEDIDO.search(texto)
    if not m:
        return texto, ""
    return texto[:m.start()], texto[m.start():]


def trechos_do_cidadao(texto: str) -> list[dict]:
    """Trechos em que a peça reproduz a fala do assistido.

    Na peça ao juízo, o que vem antes do pedido é o relato do caso; dali em
    diante é a voz da instituição. Sentença com verbo de relato também conta,
    mesmo dentro da parte dispositiva.
    """
    narrativa, pedido = dividir_peca(texto)
    # sem o corte do pedido não existe narrativa: um ofício ou uma decisão não
    # têm "a fala do assistido" e não podem ser lidos como se tivessem
    tem_corte = bool(pedido)
    limite = narrativa.count("\n") + 1 if tem_corte else 0
    saida = []
    for tr in sentencas(texto or ""):
        na_narrativa = tem_corte and (tr.linha or 0) <= limite
        if na_narrativa or RELATO.search(tr.texto):
            saida.append({"texto": tr.texto, "linha": tr.linha,
                          "secao": tr.secao})
    return saida


def necessidades_em(texto: str) -> list[dict]:
    """Necessidades declaradas no texto, com o trecho que as declara."""
    saida = []
    vistos = set()
    for tr in sentencas(texto or ""):
        alvo = normalizar(tr.texto)
        for n in NECESSIDADES:
            if n["id"] in vistos:
                continue
            if re.search(n["relato"], alvo):
                vistos.add(n["id"])
                saida.append({"id": n["id"], "rotulo": n["rotulo"],
                              "trecho": tr.texto[:200], "linha": tr.linha})
    return saida


def pedido_presente(necessidade: dict, texto: str) -> bool:
    return bool(re.search(necessidade["pedido"], normalizar(texto or "")))


def ausentes(relatos: list[dict], texto_b2: str) -> list[dict]:
    """Necessidades ditas pelo assistido que a voz institucional não pediu."""
    saida = []
    vistos = set()
    for r in relatos:
        for n in r.get("necessidades") or []:
            if n["id"] in vistos:
                continue
            regra = next((x for x in NECESSIDADES if x["id"] == n["id"]), None)
            if regra is None or pedido_presente(regra, texto_b2):
                continue
            vistos.add(n["id"])
            saida.append({**n, "documento": r["documento"],
                          "origem": r.get("origem", "assistido"),
                          "relato": n["trecho"]})
    return saida
