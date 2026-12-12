"""Testes do armazenamento do original (sem rede)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha import armazenamento


class CaminhoTest(unittest.TestCase):
    def test_caminho_leva_o_dono_na_frente(self):
        caminho = armazenamento.caminho_do_original("anon:abc", "doc1", "Certidão 2024.pdf")
        self.assertTrue(caminho.startswith("anon-abc/doc1/"))
        self.assertTrue(caminho.endswith(".pdf"))

    def test_nome_perigoso_nao_escapa_da_pasta(self):
        caminho = armazenamento.caminho_do_original("ana", "doc1", "../../etc/passwd")
        self.assertNotIn("..", caminho)
        self.assertNotIn("/etc/", caminho)

    def test_sem_dono_nao_quebra(self):
        caminho = armazenamento.caminho_do_original("", "doc1", "")
        self.assertTrue(caminho.startswith("sem-dono/doc1/"))


if __name__ == "__main__":
    unittest.main()
