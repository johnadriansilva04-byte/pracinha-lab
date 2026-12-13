"""A ordem das manobras é contrato: se ela muda, o resultado muda."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.manobras import MANOBRAS, POR_CODIGO, ordem  # noqa: E402
from pracinha.scanner import Documento, Esteira  # noqa: E402


def doc(**campos) -> Documento:
    return Documento.from_dict(campos)


class OrdemTest(unittest.TestCase):
    def test_ordem_declarada(self):
        self.assertEqual(ordem(), [
            "ficha", "cronologia", "coerencia", "vozes",
            "cotejo", "linguagem", "contas", "fecho"])

    def test_nenhuma_manobra_depende_do_futuro(self):
        vistas: list[str] = []
        for m in MANOBRAS:
            for e in m.exige:
                self.assertIn(e, POR_CODIGO, f"{m.codigo} exige {e}, que não existe")
                self.assertIn(e, vistas, f"{m.codigo} exige {e}, que vem depois")
            vistas.append(m.codigo)

    def test_relatorio_conta_a_trilha_na_ordem(self):
        est = Esteira("c")
        rel = est.processar(doc(id="doc_01", tipo="petição", papel="B2",
                                texto="PETIÇÃO\n\nFato narrado.\n\nDO PEDIDO\n\n"
                                      "Requer a juntada.\n"))
        self.assertEqual([m["codigo"] for m in rel.manobras], ordem())
        self.assertTrue(all("entrega" in m for m in rel.manobras))


class DependenciaTest(unittest.TestCase):
    def test_vozes_antes_do_cotejo_acha_pedido_ausente_no_mesmo_documento(self):
        # a peça narra a deficiência e não pede prioridade: a omissão nasce no
        # próprio documento, e só aparece porque as vozes rodaram antes
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="petição", papel="B2",
            texto="EXCELENTÍSSIMO SENHOR DOUTOR JUIZ DE DIREITO\n\n"
                  "A DEFENSORIA PÚBLICA vem expor.\n\n"
                  "O assistido é pessoa com deficiência visual e tem "
                  "prioridade de tramitação.\n\n"
                  "DO PEDIDO\n\nRequer a retificação do registro civil.\n"))
        por_manobra = {m["codigo"]: m["achados"] for m in rel.manobras}
        self.assertIn("OMS-06", por_manobra["cotejo"])
        self.assertLess(ordem().index("vozes"), ordem().index("cotejo"))

    def test_coerencia_pega_o_proprio_texto(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="certidão", papel="A",
            texto="CERTIDÃO\n\nNome: João de Jesus do Rosário\n"
                  "Nome: João de Jesus do Rozario Filho\n"))
        por_manobra = {m["codigo"]: m["achados"] for m in rel.manobras}
        self.assertIn("CTR-02", por_manobra["coerencia"])
        self.assertNotIn("CTR-01", por_manobra["cotejo"])

    def test_cotejo_so_fala_depois_de_outro_documento(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="certidão", papel="A",
                          data_documento="2026-05-02",
                          texto="CERTIDÃO\n\nData de nascimento: 02/06/1972\n"))
        rel = est.processar(doc(id="doc_02", tipo="certidão", papel="A",
                                data_documento="2026-05-03",
                                texto="CERTIDÃO\n\nData de nascimento: 06/06/1972\n"))
        por_manobra = {m["codigo"]: m["achados"] for m in rel.manobras}
        self.assertEqual(por_manobra["coerencia"], [])
        self.assertIn("CTR-01", por_manobra["cotejo"])
