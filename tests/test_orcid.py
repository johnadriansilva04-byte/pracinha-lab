"""Testes do ORCID: formato, dígito verificador e exigência no fato."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha import orcid
from pracinha.catalogo import SQLiteCatalogo, catalogar, propor_fato
from pracinha.contas import Contas

VALIDO = "0000-0002-1825-0097"
OUTRO = "0000-0002-1694-233X"


class FormatoTest(unittest.TestCase):
    def test_aceita_com_hifen_sem_hifen_e_link(self):
        for entrada in (VALIDO, "0000000218250097",
                        f"https://orcid.org/{VALIDO}"):
            self.assertEqual(orcid.normalizar(entrada), VALIDO)
            self.assertTrue(orcid.valido(entrada), entrada)

    def test_ultimo_digito_x(self):
        self.assertTrue(orcid.valido(OUTRO))

    def test_recusa_digito_errado(self):
        self.assertFalse(orcid.valido("0000-0002-1825-0098"))
        self.assertFalse(orcid.valido("0000-0002-1825-009X"))

    def test_recusa_lixo(self):
        for entrada in ("", "1234", "0000-0002-1825", "abcdefghijklmnop",
                        "0000-0002-1825-0097-9"):
            self.assertFalse(orcid.valido(entrada), entrada)

    def test_link(self):
        self.assertEqual(orcid.link(VALIDO), f"https://orcid.org/{VALIDO}")

    def test_tem_caminho_para_quem_nao_tem(self):
        passos = orcid.como_tirar()
        self.assertTrue(passos)
        self.assertIn("orcid.org/register", " ".join(passos))


class ContaOrcidTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.contas = Contas(Path(self.pasta.name) / "contas.db")
        self.conta = self.contas.criar("ana@exemplo.com", "segredo1", "", OUTRO)

    def tearDown(self):
        self.pasta.cleanup()

    def test_conta_nasce_com_o_orcid(self):
        self.assertEqual(self.conta["orcid"], OUTRO)

    def test_troca_normaliza(self):
        conta = self.contas.definir_orcid(self.conta["id"], "0000000218250097")
        self.assertEqual(conta["orcid"], VALIDO)

    def test_criar_sem_orcid_nao_abre_conta(self):
        with self.assertRaises(ValueError):
            self.contas.criar("bia@exemplo.com", "segredo1")

    def test_criar_com_orcid_errado_nao_abre_conta(self):
        with self.assertRaises(ValueError):
            self.contas.criar("bia@exemplo.com", "segredo1", "",
                              "0000-0002-1825-0098")

    def test_recusa_invalido(self):
        with self.assertRaises(ValueError):
            self.contas.definir_orcid(self.conta["id"], "0000-0002-1825-0098")

    def test_nao_aceita_o_mesmo_orcid_em_duas_contas(self):
        outra = self.contas.criar("bia@exemplo.com", "segredo1", "", OUTRO)
        self.contas.definir_orcid(self.conta["id"], VALIDO)
        with self.assertRaises(ValueError):
            self.contas.definir_orcid(outra["id"], VALIDO)


class FatoExigeOrcidTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.cat = SQLiteCatalogo(Path(self.pasta.name) / "estante.db")
        self.doc = catalogar(self.cat, "caso1", "lei.txt",
                             b"LEI 8080\nArt. 196. A saude e direito de todos e "
                             b"dever do Estado, garantido mediante politicas "
                             b"sociais e economicas.\n",
                             dono="ana")
        self.fato = {"titulo": "A saude e direito de todos e dever do Estado",
                     "data": "19/09/1990", "fonte": f"documento:{self.doc['id']}",
                     "citacao": "A saude e direito de todos e dever do Estado"}

    def tearDown(self):
        self.pasta.cleanup()

    def test_sem_orcid_nao_entra(self):
        with self.assertRaises(ValueError) as erro:
            propor_fato(self.cat, self.fato, "ana")
        self.assertIn("ORCID", str(erro.exception))

    def test_com_orcid_entra_e_guarda_o_cracha(self):
        fato = propor_fato(self.cat, self.fato, "ana", VALIDO)
        self.assertEqual(fato["triagem"]["orcid"], VALIDO)
        self.assertEqual(fato["triagem"]["status_fato"], "verificado")


if __name__ == "__main__":
    unittest.main()
