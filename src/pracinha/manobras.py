"""As manobras da esteira, em ordem, com a dependência declarada.

Cada documento entra e passa pelas manobras nesta sequência. Uma manobra só
roda quando as que ela exige já rodaram — a ficha antes de tudo, as vozes antes
do cotejo, a cronologia antes das contas — porque o que uma entrega é o que a
outra consome. A ordem não é enfeite: rodar o cotejo antes das vozes esconde o
pedido ausente (OMS-06), que depende de saber o que o assistido disse.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Manobra:
    codigo: str
    titulo: str
    pergunta: str
    entrega: str
    exige: tuple[str, ...] = ()


MANOBRAS: tuple[Manobra, ...] = (
    Manobra(
        "ficha", "ficha do documento",
        "o que é este documento, quando foi feito e que realidade ele afirma?",
        "tipo, papel em A/B¹/B₂/D, data, autor, fatos, campos e pessoas citadas",
    ),
    Manobra(
        "cronologia", "cronologia",
        "as datas deste documento conversam entre si e com a própria assinatura?",
        "datas internas em ordem, data do documento e fato que a antecede",
        ("ficha",),
    ),
    Manobra(
        "coerencia", "coerência interna",
        "o próprio texto se contradiz?",
        "mesmo campo com dois valores no mesmo documento, sem retificação",
        ("ficha",),
    ),
    Manobra(
        "vozes", "vozes",
        "quem fala neste documento: o assistido ou a instituição?",
        "trechos do assistido (B¹), trechos da instituição (B₂) e necessidades ditas",
        ("ficha",),
    ),
    Manobra(
        "cotejo", "cotejo com o que já entrou",
        "o que este documento muda no quadro do caso?",
        "contradição com documento anterior, prova não citada, pedido ausente, omissão",
        ("ficha", "vozes"),
    ),
    Manobra(
        "linguagem", "linguagem da imputação",
        "a acusação ou o indeferimento descreve ato, data e prova?",
        "alegação genérica e desvio de objeto",
        ("ficha",),
    ),
    Manobra(
        "contas", "contas e causa",
        "os números e a cadeia causal fecham?",
        "aritmética, salto causal e fato macro",
        ("ficha", "cronologia"),
    ),
    Manobra(
        "fecho", "fecho da rodada",
        "o que fica pendente para o próximo documento?",
        "estado atualizado, δ (sobra de A) e pendências",
        ("cotejo",),
    ),
)

POR_CODIGO: dict[str, Manobra] = {m.codigo: m for m in MANOBRAS}


def ordem() -> list[str]:
    return [m.codigo for m in MANOBRAS]
