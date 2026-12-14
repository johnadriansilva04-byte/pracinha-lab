"""Pipeline de lote: fonte -> split por fase/ato -> scanner -> matemática
-> triagem -> impacto -> linguagem.
"""

from __future__ import annotations

from . import fases, impacto, ingest, linguagem, matematica, triagem
from .scanner import Documento, Esteira


def _tipo(fase: str, fonte_tipo: str) -> str:
    if fase == "decisão":
        return "decisao"
    if fase == "proposta":
        return "peticao"
    if fase == "recurso":
        return "recurso"
    if fase in ("autuação", "homologação", "cumprimento", "rescisão"):
        return "oficio"
    return "outro"


def processar_lote(caso_id: str, arquivos: list[dict], tese: str = "") -> dict:
    est = Esteira(caso_id, tese)
    itens: list[dict] = []
    triagens: list[triagem.Triagem] = []
    docs_info: list[dict] = []
    todos_achados = []

    for arq in arquivos:
        nome = str(arq.get("nome") or "documento.txt")
        if arq.get("dados_b64"):
            fonte = ingest.extrair_b64(nome, str(arq["dados_b64"]))
        elif arq.get("texto") is not None:
            fonte = ingest.Fonte(nome, "texto", str(arq["texto"]),
                                 paginas=int(arq.get("paginas") or 1))
        else:
            fonte = ingest.Fonte(nome, "desconhecido", "", erro="arquivo sem texto nem base64")

        if not fonte.texto.strip():
            tri = triagem.Triagem(
                nome, "VIVO",
                f"ingestão não produziu texto: {fonte.erro or 'sem conteúdo'}",
                1, 0, False, [], [])
            triagens.append(tri)
            itens.append({"documento": {"id": nome, "titulo": nome, "tipo": "outro",
                                        "texto": "", "metadados": {"fonte": fonte.tipo}},
                          "relatorio": {"documento": {"id": nome, "titulo": nome,
                                                      "tipo": "outro", "texto": "",
                                                      "metadados": {}},
                                        "resumo": {}, "formula": {}, "achados": [],
                                        "ausentes": [], "estado": {}, "mudancas": {},
                                        "destrinchamento": {}, "b1_sugerido": [],
                                        "d_paralelo": {}},
                          "triagem": tri.to_dict(), "fonte": fonte.to_dict(),
                          "fase": "indefinida"})
            continue

        atos = fases.dividir(nome, fonte.texto, fonte.paginas)
        for ato in atos:
            doc_id = ato.id
            if any(d.id == doc_id for d in est.docs):
                doc_id = f"{doc_id}#{len(est.docs) + 1}"
            doc = Documento(
                id=doc_id,
                tipo=_tipo(ato.fase, fonte.tipo),
                titulo=ato.titulo,
                texto=ato.texto,
                data_documento=ato.data,
                metadados={"fase": ato.fase, "fonte": fonte.tipo,
                           "paginas": ato.paginas, "bundle": ato.bundle,
                           "origem": nome, "ocr": fonte.ocr_usado,
                           "ocr_confianca": fonte.confianca},
            )
            try:
                rel = est.processar(doc)
            except Exception as exc:
                tri = triagem.Triagem(doc.id, "VIVO", f"falha no scanner: {exc}",
                                      ato.paginas, 0, ato.bundle, [], [])
                triagens.append(tri)
                itens.append({"documento": doc.to_dict(),
                              "relatorio": {"documento": doc.to_dict(), "resumo": {},
                                            "formula": {}, "achados": [], "ausentes": [],
                                            "estado": {}, "mudancas": {},
                                            "destrinchamento": {}, "b1_sugerido": [],
                                            "d_paralelo": {}},
                              "triagem": tri.to_dict(), "fonte": fonte.to_dict(),
                              "fase": ato.fase, "erro": str(exc)})
                continue

            math = matematica.detectar(doc)
            vistos = {(a.padrao, a.local.trecho[:60]) for a in rel.achados}
            for a in math:
                chave = (a.padrao, a.local.trecho[:60])
                if chave in vistos:
                    continue
                vistos.add(chave)
                est._n += 1
                a.n = est._n
                rel.achados.append(a)
                est.achados.append(a)

            tri = triagem.triar(doc, rel.achados, ato.paginas, ato.bundle)
            triagens.append(tri)
            todos_achados.extend(rel.achados)
            docs_info.append(doc.to_dict())
            itens.append({
                "documento": doc.to_dict(),
                "relatorio": rel.to_dict(),
                "triagem": tri.to_dict(),
                "fonte": fonte.to_dict(),
                "fase": ato.fase,
            })

    cadeia = impacto.cadeia(docs_info, todos_achados)
    dano_blocos = linguagem.relatorio_dano(docs_info, todos_achados)
    return {
        "caso": caso_id,
        "tese": tese,
        "documentos": itens,
        "triagem": [t.to_dict() for t in triagens],
        "mapa": triagem.render_mapa(triagens, caso_id),
        "impacto": cadeia,
        "impacto_texto": impacto.render_impacto(cadeia),
        "relatorio_dano": dano_blocos,
        "relatorio_dano_texto": linguagem.render_dano(dano_blocos, caso_id),
        "final": est.resumo_final(),
    }
