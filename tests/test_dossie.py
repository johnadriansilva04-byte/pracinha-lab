"""Dossiê qualitativo e comparação entre casos."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.dossie import comparar, dossie_markdown
from pracinha.scanner import Documento, Esteira


def doc(id, tipo, papel, texto, data="2026-05-01"):
    return Documento.from_dict({"id": id, "tipo": tipo, "papel": papel,
                                "titulo": tipo, "data_documento": data,
                                "texto": texto})


def caso_com_contradicao(nome="c"):
    est = Esteira(nome)
    est.processar(doc("doc_01", "certidão", "A",
                      "CERTIDÃO\n\nNome: Maria\nData de nascimento: 06/06/1972\n"))
    est.processar(doc("doc_02", "petição", "B1",
                      "PETIÇÃO\n\nData de nascimento: 02/06/1972\n"
                      "Requer a retificação do registro civil.\n", "2026-06-01"))
    return est


class DossieTest(unittest.TestCase):
    def test_dossie_cita_documento_secao_linha(self):
        md = dossie_markdown(caso_com_contradicao())
        self.assertIn("Dossiê qualitativo", md)
        self.assertIn("CTR-01", md)
        self.assertIn("linha", md)
        self.assertIn("Método", md)
        self.assertIn("doc_01", md)

    def test_dossie_sem_achado(self):
        est = Esteira("limpo")
        est.processar(doc("doc_01", "certidão", "A", "CERTIDÃO\n\nNome: Ana\n"))
        self.assertIn("Nenhum achado", dossie_markdown(est))


class CompararTest(unittest.TestCase):
    def test_padrao_recorrente_entre_casos(self):
        j = comparar([caso_com_contradicao("caso1"), caso_com_contradicao("caso2")])
        self.assertEqual(set(j["casos"]), {"caso1", "caso2"})
        padroes = [r["padrao"] for r in j["recorrentes"]]
        self.assertIn("CTR", padroes)
        ctr = next(r for r in j["recorrentes"] if r["padrao"] == "CTR")
        self.assertEqual(ctr["casos"], ["caso1", "caso2"])
        self.assertIn("contradição de dado/registro", j["leitura"])

    def test_casos_sem_recorrencia(self):
        a = Esteira("a")
        a.processar(doc("doc_01", "decisão", "D", "DECISÃO\n\nIndefiro o pedido.\n"))
        j = comparar([a])
        self.assertEqual(j["recorrentes"], [])
        self.assertIn("Nenhum padrão se repete", j["leitura"])


if __name__ == "__main__":
    unittest.main()
