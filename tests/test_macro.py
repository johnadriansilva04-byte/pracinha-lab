"""Testes do confronto macro (o que sobe da micro contra o A principal)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.macro import confrontar

FATOS = [{"titulo": "Lei 8.080 de 1990 assistencia a saude"}]


class ConfrontoTest(unittest.TestCase):
    def test_caso_que_aplica_o_fato_converge(self):
        r = confrontar(FATOS, [{"caso": "a", "B1": [],
                                "B2": ["o municipio observou a Lei 8.080 de 1990 "
                                       "e garantiu assistencia a saude"]}])
        self.assertEqual(r["casos"]["a"]["veredito"], "convergente")
        self.assertTrue(r["casos"]["a"]["fatos"][0]["enfrentado"])

    def test_caso_que_cita_e_afasta_diverge(self):
        r = confrontar(FATOS, [{"caso": "a", "B1": [],
                                "B2": ["a Lei 8.080 de 1990 nao se aplica a este caso"]}])
        self.assertEqual(r["casos"]["a"]["veredito"], "divergente")
        self.assertTrue(r["casos"]["a"]["fatos"][0]["afastado"])

    def test_caso_sem_mencao_silencia(self):
        r = confrontar(FATOS, [{"caso": "a", "B1": ["nada sobre o tema"], "B2": []}])
        self.assertEqual(r["casos"]["a"]["veredito"], "silente")

    def test_cai_para_o_a_quando_nao_ha_b(self):
        r = confrontar(FATOS, [{"caso": "a", "A": [
            "o municipio observou a Lei 8.080 de 1990 e garantiu assistencia a saude"]}])
        self.assertEqual(r["casos"]["a"]["veredito"], "convergente")
        self.assertEqual(r["casos"]["a"]["base"], "A")

    def test_sintese_conta_casos_por_fato(self):
        r = confrontar(FATOS, [
            {"caso": "a", "B2": ["a Lei 8.080 de 1990 garante assistencia a saude"]},
            {"caso": "b", "B2": ["a Lei 8.080 de 1990 nao se aplica"]},
            {"caso": "c", "B1": ["outro assunto"]}])
        s = r["sintese"][0]
        self.assertEqual((s["n"], s["de"]), (1, 3))
        self.assertEqual(s["afastam"], ["b"])

    def test_nao_fecha_com_caso_silente_ou_divergente(self):
        r = confrontar(FATOS, [{"caso": "a", "B1": ["outro assunto"]}])
        self.assertFalse(r["fechado"])

    def test_fecha_quando_todos_enfrentam(self):
        r = confrontar(FATOS, [{"caso": "a", "B2": [
            "observou a Lei 8.080 de 1990 e garantiu assistencia a saude"]}])
        self.assertTrue(r["fechado"])


if __name__ == "__main__":
    unittest.main()
