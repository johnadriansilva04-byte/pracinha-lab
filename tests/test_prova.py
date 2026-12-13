"""O portão de prova: nada é afirmado sem ser conferível no texto."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.prova import conferir  # noqa: E402
from pracinha.scanner import Achado, Documento, Esteira, Local  # noqa: E402


def esteira_com(*docs):
    est = Esteira("c")
    for d in docs:
        est.processar(d)
    return est


def doc(**campos):
    return Documento.from_dict(campos)


class PortaoTest(unittest.TestCase):
    def test_trecho_que_nao_esta_no_texto_e_recusado(self):
        est = esteira_com(doc(id="doc_01", tipo="petição", papel="B2",
                              texto="PETIÇÃO\n\nRequer a juntada."))
        falso = Achado(0, "OMS-01", "OMS", "alta",
                       Local("doc_01", "", 1, "o juiz ignorou o pedido de prioridade"),
                       "ponto não enfrentado", "porque sim")
        ok, motivo = conferir(falso, est)
        self.assertFalse(ok)
        self.assertIn("não está no texto", motivo)

    def test_ctr_sem_valor_anterior_e_recusado(self):
        est = esteira_com(doc(id="doc_01", tipo="certidão", papel="A",
                              texto="Nome: João\n"))
        falso = Achado(0, "CTR-01", "CTR", "alta", Local("doc_01", "", 1, "Nome: João"),
                       "Nome: João", "divergência", metadados={"campo": "nome"})
        ok, motivo = conferir(falso, est)
        self.assertFalse(ok)
        self.assertIn("sem os dois valores", motivo)

    def test_ausencia_que_o_documento_nao_sustenta_e_recusada(self):
        est = esteira_com(doc(id="doc_01", tipo="ofício", papel="A",
                              texto="O órgão informa a renda familiar e a renda per capita."))
        falso = Achado(0, "MAC-01", "MAC", "alta", Local("doc_01", "", 1, "silêncio"),
                       "silêncio", "porque sim",
                       metadados={"prova_tipo": "ausencia",
                                  "termos_do_fato": ["renda", "familiar", "per capita"]})
        ok, motivo = conferir(falso, est)
        self.assertFalse(ok)
        self.assertIn("não há silêncio", motivo)

    def test_cronologia_que_o_documento_nao_sustenta_e_recusada(self):
        est = esteira_com(doc(id="doc_01", tipo="decisão", papel="D",
                              data_documento="2026-07-01", data_fato="2026-05-01",
                              texto="DECISÃO\n\nIndefiro."))
        falso = Achado(0, "CRO-01", "CRO", "alta", Local("doc_01", "", 1, "Indefiro."),
                       "fato datado de 01/05/2026 em documento de 01/07/2026",
                       "fato posterior", origem="declarado",
                       metadados={"campo": "data_fato", "prova_tipo": "declarado"})
        ok, motivo = conferir(falso, est)
        self.assertFalse(ok)
        self.assertIn("não é posterior", motivo)


class PeneiraTest(unittest.TestCase):
    def test_achado_recusado_nao_entra_na_lista_de_achados(self):
        est = Esteira("c")
        rel = est.processar(doc(id="doc_01", tipo="petição", papel="B2",
                                texto="PETIÇÃO\n\nRequer a juntada."))
        for a in rel.achados:
            self.assertEqual(a.metadados.get("prova"), "conferida")
        for a in est.a_conferir:
            self.assertEqual(a.metadados.get("prova"), "recusada")
            self.assertTrue(a.metadados.get("motivo_prova"))
        self.assertEqual(rel.manobras[0]["codigo"], "ficha")
