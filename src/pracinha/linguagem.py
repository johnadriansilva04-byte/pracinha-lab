"""Relatório de dano por erro, em português da literatura.

Quatro perguntas por erro; proveniência obrigatória; enquadramento teórico
quando couber; nunca declara nulidade — a conclusão é humana.
"""

from __future__ import annotations

from .scanner import Achado

TEORIA = {
    "CRO": "cronologia documental / anacronismo do ato",
    "CTR": "contradição interna da peça",
    "CNJ": "identificação formal do processo (numeração CNJ)",
    "CPF": "identificação formal da pessoa (CPF)",
    "CNP": "identificação formal do órgão (CNPJ)",
    "SOM": "coerência quantitativa (soma de valores)",
    "PER": "coerência quantitativa (percentual)",
    "IDA": "coerência quantitativa (idade)",
    "TEM": "coerência temporal (tempo alegado)",
    "PRA": "tempestividade do ato",
    "DAT": "validade temporal (data inexistente)",
    "FUT": "validade temporal (data futura)",
    "MUL": "individualização do processo",
    "OMS": "omissão / quebra de continuidade",
    "GEN": "alegação genérica",
    "DES": "desvio / inversão do objeto",
    "ARI": "aritmética incompatível",
    "AUS": "lacuna de prova",
    "MAC": "fato macro não enfrentado",
}

DANO = {
    "alta": "compromete a validade do ato e pode contaminar os atos que dependem dele; verificar antes de usar.",
    "media": "compromete a consistência do dado; pode ser corrigido sem necessariamente invalidar o ato.",
    "baixa": "defeito formal; não invalida por si, mas deve ser corrigido.",
    "observacao": "registro para conferência; não há consequência automática.",
}


def _doc(docs: list[dict], doc_id: str) -> dict:
    for d in docs:
        if d.get("id") == doc_id:
            return d
    return {"id": doc_id}


def relatorio_dano(docs: list[dict], achados: list[Achado]) -> list[dict]:
    blocos = []
    for a in achados:
        doc = _doc(docs, a.local.documento)
        blocos.append({
            "id": a.codigo,
            "padrao": a.padrao,
            "severidade": a.severidade,
            "pergunta_1": {
                "pergunta": "O que é o documento?",
                "resposta": (f"{doc.get('id')} — {doc.get('titulo') or doc.get('tipo') or 'documento'}"
                             + (f", datado de {doc.get('data_documento')}" if doc.get("data_documento") else "")
                             + (f", fase: {doc.get('metadados', {}).get('fase')}" if doc.get("metadados", {}).get("fase") else "")),
            },
            "pergunta_2": {
                "pergunta": "Qual é a contradição?",
                "resposta": a.diz,
            },
            "pergunta_3": {
                "pergunta": "Por que aconteceu?",
                "resposta": f"{a.porque} Regra aplicada: {a.metadados.get('detector', a.padrao)}.",
            },
            "pergunta_4": {
                "pergunta": "Qual é o dano?",
                "resposta": DANO.get(a.severidade, DANO["observacao"]),
            },
            "proveniencia": a.local.to_dict(),
            "teoria": TEORIA.get(a.padrao, "não se aplica enquadramento teórico específico"),
        })
    return blocos


def render_dano(blocos: list[dict], fonte: str = "") -> str:
    linhas = [f"RELATÓRIO DE DANO POR ERRO — {fonte}" if fonte else "RELATÓRIO DE DANO POR ERRO",
              "",
              "ATENÇÃO: conferir as datas atentamente.",
              "",
              "Este relatório descreve o que o documento diz e por que a conta não fecha.",
              "Não declara nulidade: a conclusão jurídica é humana e depende de conferência no original.",
              ""]
    if not blocos:
        linhas.append("Nenhum erro localizado pela bateria; leitura humana opcional.")
        return "\n".join(linhas)
    for b in blocos:
        linhas += ["=" * 68, f"{b['id']} · {b['padrao']} · severidade {b['severidade']}",
                   f"Enquadramento: {b['teoria']}",
                   f"Proveniência: {b['proveniencia'].get('documento')}"
                   + (f" §{b['proveniencia'].get('secao')}" if b['proveniencia'].get('secao') else "")
                   + (f", linha {b['proveniencia'].get('linha')}" if b['proveniencia'].get('linha') else "")
                   + (f" — “{b['proveniencia'].get('trecho')}”" if b['proveniencia'].get('trecho') else ""),
                   ""]
        for chave in ("pergunta_1", "pergunta_2", "pergunta_3", "pergunta_4"):
            q = b[chave]
            linhas.append(f"{q['pergunta']}")
            linhas.append(f"  {q['resposta']}")
            linhas.append("")
    linhas.append("FIM — nenhuma nulidade foi declarada; cada achado é conferível no documento.")
    return "\n".join(linhas)
