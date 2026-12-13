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


class RegressaoTest(unittest.TestCase):
    """Defeitos achados na revisão: sem teste, voltam."""

    def test_decisao_nao_vira_voz_do_cidadao(self):
        # sem seção de pedido não há narrativa: a decisão inteira era lida
        # como se fosse fala do assistido
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="decisão", papel="D",
                          data_documento="2026-06-11",
                          texto="DECISÃO\n\nIndefiro o pedido de João de Jesus "
                                "do Rosário.\n"))
        self.assertFalse(est._voz_do_cidadao(est.docs[0], ["joao de jesus"]))
        self.assertEqual(trechos_do_cidadao("DECISÃO\n\nIndefiro o pedido.\n"), [])

    def test_risco_solto_nao_vira_urgencia(self):
        # "risco" é palavra comum: exigir risco qualificado
        peca = ("EXCELENTÍSSIMO SENHOR DOUTOR JUIZ\n\nDEFENSORIA PÚBLICA\n\n"
                "O assistido corre risco de ter o registro trocado.\n\n"
                "DO PEDIDO\n\nRequer a retificação do registro civil.\n")
        self.assertNotIn("urgencia", [n["id"] for n in necessidades_em(peca)])

    def test_fato_do_relato_que_a_peca_nao_pediu_fica_so_na_parte(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="certidão", papel="A",
                          data_documento="2026-05-02",
                          texto="CERTIDÃO\n\nRegistro de Maria Aparecida de "
                                "Souza, nascida em 02/06/1972.\n"))
        est.processar(doc(id="doc_02", tipo="petição", papel="B2",
                          data_documento="2026-06-02",
                          texto="PETIÇÃO INICIAL\n\nMaria Aparecida de Souza é "
                                "pessoa com deficiência visual monocular.\n\n"
                                "DO PEDIDO\n\nRequer a retificação do registro.\n"))
        so_parte = est.fracionamento()["so_na_parte"]
        self.assertTrue(any("Maria" in (l["fato"] or "") for l in so_parte))


class TerceiroTest(unittest.TestCase):
    def test_nome_do_declarante_nao_confronta_com_o_do_assistido(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="certidão", papel="A",
                          data_documento="2026-05-02",
                          texto="CERTIDÃO\n\nNome: João de Jesus do Rosário\n"
                                "Naturalidade: Guarapuava/PR\n"))
        est.processar(doc(id="doc_02", tipo="ofício", papel="A",
                          data_documento="2026-06-01",
                          texto="TERMO DE DECLARAÇÃO\n\nNome: John Adrian da Silva "
                                "do Rosário\nNaturalidade: Ponta Grossa/PR\n"))
        codigos = [(a.codigo, a.local.documento) for a in est.achados]
        self.assertFalse([c for c in codigos if c[0] == "CTR-01"],
                         f"nome de declarante virou contradição: {codigos}")
