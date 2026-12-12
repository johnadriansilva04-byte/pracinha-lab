import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.calibracao import REFERENCIA, rodar


class CalibracaoTest(unittest.TestCase):
    def test_referencia_fecha_em_acordo(self):
        r = rodar(1)
        self.assertEqual(r["acordos"], r["total"])
        for item in r["itens"]:
            self.assertTrue(item["acordo"], item["id"])
            self.assertEqual(item["achados"], [], item["id"])

    def test_repeticao_da_o_mesmo_resultado(self):
        r = rodar(3)
        self.assertTrue(r["estavel"])
        self.assertIn("3 repetição", r["leitura"])
        self.assertNotIn("%", r["leitura"])

    def test_metodo_parte_do_fato_de_A(self):
        r = rodar(1)
        certidao = next(i for i in r["itens"] if i["id"] == "certidao")
        self.assertNotIn("o que A sustenta:", certidao["metodo"][0])
        self.assertIn("02 de junho de 1972", certidao["metodo"][0])

    def test_referencia_tem_documento_por_item(self):
        for item in REFERENCIA:
            self.assertTrue(item["documento"]["texto"])
            self.assertTrue(item["por_que"])


if __name__ == "__main__":
    unittest.main()
