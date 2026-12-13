"""Hipóteses de trabalho: a dúvida que se leva ao acervo, sem a resposta embutida.

Quem chega ao caso já sabe o assunto (é uma ação de retificação, por exemplo).
Se a pergunta repetir o assunto, todo documento "confirma" a pergunta e a
auditoria vira eco. Aqui a dúvida é genérica — erro material, erro
administrativo, dolo, má-fé — e cada padrão de achado conta como evidência de
uma ou outra. O veredito é indício, nunca prova.
"""

from __future__ import annotations

HIPOTESES = (
    {
        "id": "erro-material",
        "pergunta": "Há erro material — dado escrito de um jeito num documento e "
                    "de outro jeito em outro, sem retificação?",
        "padroes": ("CTR", "ARI"),
    },
    {
        "id": "erro-administrativo",
        "pergunta": "Há erro administrativo — informação que existia e não foi "
                    "enfrentada, prazo ou ato fora de ordem?",
        "padroes": ("OMS", "CRO", "ARI"),
    },
    {
        "id": "dolo",
        "pergunta": "Há indício de dolo — fato afirmado sem prova, causa saltada "
                    "ou ponto central desviado?",
        "padroes": ("DES", "OMS", "B1-CAU"),
    },
    {
        "id": "ma-fe",
        "pergunta": "Há indício de má-fé — alegação genérica usada para concluir "
                    "sem descrever fato, data ou prova?",
        "padroes": ("GEN", "DES"),
    },
)

VEREDITO = {
    "alta": "há indício",
    "media": "indício fraco",
    "baixa": "só menção",
}


def avaliar(achados) -> list[dict]:
    """Para cada dúvida, o que o acervo oferece de evidência."""
    saida = []
    for h in HIPOTESES:
        provas = [a for a in achados if a.codigo[:3] in h["padroes"]
                  or a.codigo in h["padroes"]]
        provas.sort(key=lambda a: (a.severidade != "alta", a.n))
        maior = next((a.severidade for a in provas
                      if a.severidade in VEREDITO), None)
        saida.append({
            "id": h["id"],
            "pergunta": h["pergunta"],
            "veredito": VEREDITO.get(maior, "nada localizado"),
            "evidencias": [{"id": a.id, "codigo": a.codigo,
                            "documento": a.local.documento,
                            "linha": a.local.linha,
                            "diz": a.diz, "porque": a.porque} for a in provas[:6]],
            "total": len(provas),
        })
    return saida
