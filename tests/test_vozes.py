"""B¹ é o que o assistido contou; B₂ é o que a instituição escreveu ao juízo."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.catalogo import triar
from pracinha.scanner import Documento, Esteira
from pracinha.vozes import dividir_peca, necessidades_em, trechos_do_cidadao


def doc(**kw) -> Documento:
    return Documento.from_dict(kw)


PETICAO = ("EXCELENTÍSSIMO SENHOR DOUTOR JUIZ\n\n"
           "DEFENSORIA PÚBLICA DO ESTADO DE SANTA CATARINA\n\n"
           "O assistido, pessoa com deficiência visual, não consegue ler os autos.\n\n"
           "DO PEDIDO\n\n"
           "Requer a tutela de urgência para restauração do registro.\n")

RELATO = ("WHATSAPP\n\n"
          "eu tenho deficiência visual, não enxergo quase nada\n"
          "queria que pedisse prioridade no processo\n")


class PapelTest(unittest.TestCase):
    def test_peca_da_defensoria_e_b2(self):
        t = triar("inicial.pdf", PETICAO, titulo="inicial")
        self.assertEqual(t["papel_sugerido"], "B2")

    def test_mensagem_do_assistido_e_b1(self):
        t = triar("whatsapp_010.jpg", RELATO, titulo="whatsapp 010")
        self.assertEqual(t["papel_sugerido"], "B1")


class VozTest(unittest.TestCase):
    def test_narrativa_antes_do_pedido_e_do_cidadao(self):
        narrativa, pedido = dividir_peca(PETICAO)
        self.assertIn("deficiência visual", narrativa)
        self.assertNotIn("tutela de urgência", narrativa)
        self.assertIn("tutela de urgência", pedido)

    def test_trechos_do_cidadao_param_no_pedido(self):
        textos = " ".join(t["texto"] for t in trechos_do_cidadao(PETICAO))
        self.assertIn("deficiência visual", textos)
        self.assertNotIn("Requer a tutela", textos)

    def test_necessidade_reconhecida_no_relato(self):
        ids = [n["id"] for n in necessidades_em(RELATO)]
        self.assertIn("prioridade-deficiencia", ids)


class PedidoAusenteTest(unittest.TestCase):
    def _peca(self, pedido: str) -> str:
        return PETICAO.replace("Requer a tutela de urgência para restauração do "
                               "registro.", pedido)

    def test_assistido_pediu_prioridade_e_peca_nao_pediu(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="petição", papel="B2",
                          titulo="inicial", data_documento="2026-06-02",
                          texto=self._peca("Requer a tutela de urgência.")))
        est.processar(doc(id="doc_02", tipo="relato", papel="B1",
                          data_documento="2026-08-10", texto=RELATO))
        oms = [a for a in est.achados if a.codigo == "OMS-06"]
        self.assertEqual(len(oms), 1)
        # a peça sozinha já deixava o indício; o relato do assistido confirma
        self.assertEqual(oms[0].severidade, "alta")
        self.assertIn("prioridade de tramitação por deficiência", oms[0].diz)
        self.assertEqual(oms[0].local.documento, "doc_02")
        self.assertEqual(oms[0].confronta[0].documento, "doc_01")

    def test_peca_que_pede_prioridade_nao_gera_achado(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="petição", papel="B2",
                          titulo="inicial", data_documento="2026-06-02",
                          texto=self._peca("Requer a prioridade de tramitação "
                                           "do art. 9º da Lei 13.146 e a tutela "
                                           "de urgência.")))
        rel = est.processar(doc(id="doc_02", tipo="relato", papel="B1",
                                data_documento="2026-08-10", texto=RELATO))
        self.assertNotIn("OMS-06", [a.codigo for a in rel.achados])

    def test_peca_que_so_pede_tutela_avisa_media(self):
        est = Esteira("c")
        rel = est.processar(doc(id="doc_01", tipo="petição", papel="B2",
                                titulo="inicial", data_documento="2026-06-02",
                                texto=PETICAO))
        oms = [a for a in rel.achados if a.codigo == "OMS-06"]
        self.assertEqual([a.severidade for a in oms], ["media"])
