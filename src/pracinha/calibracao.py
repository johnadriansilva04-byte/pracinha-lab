"""Calibração do método: documentos já provados empiricamente.

O teste do encaixe não é achar erro — é o contrário. Um documento cujo fato
primordial já está provado, passado pela fórmula, tem de chegar ao mesmo
resultado que o próprio documento chegou. Quando chega, o método está
alinhado naquele tipo de peça; quando não chega, a diferença aparece com o
achado que a explica, e não é escondida.

Rodar em série é parte do teste: o resultado tem de se repetir idêntico.
"""

from __future__ import annotations

from .scanner import Documento, Esteira

REFERENCIA: list[dict] = [
    {
        "id": "certidao",
        "nome": "Certidão de nascimento",
        "por_que": "registro primário com data e número; a conclusão repete o registro",
        "documento": {
            "id": "doc_01", "tipo": "certidão", "papel": "A",
            "titulo": "Certidão de nascimento 123/1972",
            "data_documento": "1972-06-05",
            "texto": (
                "CERTIDÃO DE NASCIMENTO 123/1972\n"
                "Registra que a criança nasceu em 02 de junho de 1972, na "
                "cidade de Florianópolis.\n"
                "Conclui-se que o nascimento ocorreu em 02/06/1972, conforme "
                "certidão 123/1972."),
        },
    },
    {
        "id": "laudo",
        "nome": "Laudo de vistoria",
        "por_que": "o laudo cita o auto que o originou; conclusão e prova coincidem",
        "documento": {
            "id": "doc_01", "tipo": "laudo", "papel": "A",
            "titulo": "Laudo de vistoria 45/2026",
            "data_documento": "2026-02-03",
            "texto": (
                "LAUDO DE VISTORIA 45/2026\n"
                "O imóvel foi vistoriado em 02/02/2026, conforme auto 12/2026.\n"
                "Conclui-se que a vistoria ocorreu em 02/02/2026, conforme "
                "laudo 45/2026."),
        },
    },
    {
        "id": "decisao",
        "nome": "Decisão que atende o pedido",
        "por_que": "pedido datado, decisão posterior e fundamento citado",
        "documento": {
            "id": "doc_01", "tipo": "decisão", "papel": "D",
            "titulo": "Decisão 10/2026",
            "data_documento": "2026-03-12",
            "texto": (
                "DECISÃO 10/2026\n"
                "O requerente solicitou a cópia do processo 55/2026 em "
                "01/03/2026.\n"
                "Defiro o pedido e determino o envio da cópia, conforme "
                "protocolo 77/2026."),
        },
    },
    {
        "id": "despacho",
        "nome": "Despacho com fundamento específico",
        "por_que": "indeferimento apoiado em laudo, sem etiqueta solta",
        "documento": {
            "id": "doc_01", "tipo": "despacho", "papel": "D",
            "titulo": "Despacho 21/2026",
            "data_documento": "2026-04-02",
            "texto": (
                "DESPACHO 21/2026\n"
                "Considerando o laudo 45/2026, que atestou a vistoria em "
                "02/02/2026.\n"
                "Indefiro o pedido de retificação, pois o laudo 45/2026 "
                "confirma a data registrada."),
        },
    },
]


def _rodar_uma(item: dict) -> dict:
    est = Esteira(item["id"])
    rel = est.processar(Documento.from_dict(dict(item["documento"])))
    dp = rel.d_paralelo or {}
    return {
        "id": item["id"],
        "nome": item["nome"],
        "por_que": item["por_que"],
        "declarado": dp.get("real", []),
        "metodo": dp.get("metodo", []),
        "acordo": bool(dp.get("acordo")),
        "achados": [a.to_dict() for a in rel.achados],
        "assinatura": [dp.get("real", []), dp.get("metodo", []),
                       [a.codigo for a in rel.achados]],
    }


def rodar(repeticoes: int = 1) -> dict:
    repeticoes = max(1, int(repeticoes))
    rodadas = []
    for _ in range(repeticoes):
        rodadas.append([_rodar_uma(i) for i in REFERENCIA])
    itens = rodadas[0]
    estavel = all([{k: v for k, v in i.items() if k != "assinatura"}
                   for i in r] == [{k: v for k, v in i.items() if k != "assinatura"}
                                   for i in itens]
                  for r in rodadas[1:])
    acordos = sum(1 for i in itens if i["acordo"])
    leitura = (f"{acordos} de {len(itens)} documento(s) de referência fecham em "
               f"acordo; {len(itens) - acordos} divergem")
    leitura += (f"; {repeticoes} repetição(ões) com resultado idêntico."
                if estavel else
                f"; resultado NÃO idêntico em {repeticoes} repetição(ões).")
    return {"itens": itens, "acordos": acordos, "total": len(itens),
            "repeticoes": repeticoes, "estavel": estavel, "leitura": leitura}
