"""Testes de conta, sessão e dono dos documentos (stdlib unittest)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.catalogo import (SQLiteCatalogo, adotar, apagar_de_anonimos,
                               catalogar, dono_de, publicar, publico_de,
                               despublicar, visivel)
from pracinha.contas import Contas

ORCID = "0000-0002-1825-0097"


class ContasTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.contas = Contas(Path(self.pasta.name) / "contas.db")

    def tearDown(self):
        self.pasta.cleanup()

    def test_criar_e_autenticar(self):
        conta = self.contas.criar("Ana@Exemplo.com ", "segredo1", "Ana", ORCID)
        self.assertEqual(conta["email"], "ana@exemplo.com")
        self.assertEqual(conta["nome"], "Ana")
        self.assertIsNotNone(self.contas.autenticar("ana@exemplo.com", "segredo1"))

    def test_senha_errada_nao_entra(self):
        self.contas.criar("ana@exemplo.com", "segredo1", "", ORCID)
        self.assertIsNone(self.contas.autenticar("ana@exemplo.com", "outra"))
        self.assertIsNone(self.contas.autenticar("ninguem@exemplo.com", "segredo1"))

    def test_email_repetido_e_senha_curta(self):
        self.contas.criar("ana@exemplo.com", "segredo1", "", ORCID)
        with self.assertRaises(ValueError):
            self.contas.criar("ana@exemplo.com", "segredo1", "", ORCID)
        with self.assertRaises(ValueError):
            self.contas.criar("bia@exemplo.com", "123", "", ORCID)
        with self.assertRaises(ValueError):
            self.contas.criar("semarroba", "segredo1", "", ORCID)

    def test_senha_nao_fica_em_texto_puro(self):
        self.contas.criar("ana@exemplo.com", "segredo1", "", ORCID)
        linha = self.contas.conn.execute("select senha, sal from contas").fetchone()
        self.assertNotEqual(linha["senha"], "segredo1")
        self.assertGreater(len(linha["sal"]), 10)

    def test_sessao_anonima_e_de_conta(self):
        anon = self.contas.abrir()
        self.assertIsNone(anon["conta_id"])
        self.assertTrue(anon["anon_id"])
        conta = self.contas.criar("ana@exemplo.com", "segredo1", "", ORCID)
        propria = self.contas.abrir(conta["id"])
        self.assertEqual(self.contas.sessao(propria["token"])["conta_id"], conta["id"])
        self.assertIsNone(self.contas.sessao("token-inventado"))

    def test_anonimo_vira_conta(self):
        anon = self.contas.abrir()
        conta = self.contas.criar("ana@exemplo.com", "segredo1", "", ORCID)
        self.contas.trocar_sessao(anon["token"], conta["id"])
        sessao = self.contas.sessao(anon["token"])
        self.assertEqual(sessao["conta_id"], conta["id"])
        self.assertEqual(sessao["anon_id"], anon["anon_id"])

    def test_limpeza_de_sessoes(self):
        anon = self.contas.abrir()
        self.contas.conn.execute(
            "update sessoes set criado_em = '2020-01-01T00:00:00+00:00', "
            "visto_em = '2020-01-01T00:00:00+00:00' where token = ?",
            (anon["token"],))
        self.contas.conn.commit()
        self.assertEqual(self.contas.anonimos_vencidos(), [anon["anon_id"]])
        self.contas.limpar()
        self.assertIsNone(self.contas.sessao(anon["token"]))


class DonoTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.cat = SQLiteCatalogo(Path(self.pasta.name) / "estante.db")

    def tearDown(self):
        self.pasta.cleanup()

    def _subir(self, dono, nome="certidao.txt"):
        return catalogar(self.cat, "caso1", nome,
                         b"CERTIDAO DE NASCIMENTO\nNome: Maria\n", dono=dono)

    def test_documento_nasce_do_dono(self):
        doc = self._subir("ana")
        self.assertEqual(dono_de(doc), "ana")
        self.assertFalse(publico_de(doc))

    def test_cada_um_ve_o_seu(self):
        self._subir("ana", "a.txt")
        self._subir("bia", "b.txt")
        docs = self.cat.listar(acervo="pessoal")
        self.assertEqual(len(visivel(docs, "pessoal", "ana")), 1)
        self.assertEqual(len(visivel(docs, "pessoal", "bia")), 1)
        self.assertEqual(len(visivel(docs, "pessoal", "carla")), 0)

    def test_publicar_e_retirar(self):
        doc = self._subir("ana")
        publicado = publicar(self.cat, doc["id"], "ana")
        self.assertTrue(publico_de(publicado))
        self.assertEqual(publicado["acervo"], "pracinha")
        self.assertEqual(dono_de(publicado), "ana")
        self.assertEqual(len(visivel(self.cat.listar(acervo="pracinha"),
                                     "pracinha", "bia")), 1)
        voltou = despublicar(self.cat, doc["id"], "ana")
        self.assertFalse(publico_de(voltou))
        self.assertEqual(voltou["acervo"], "pessoal")

    def test_ninguem_publica_o_que_nao_e_seu(self):
        doc = self._subir("ana")
        with self.assertRaises(PermissionError):
            publicar(self.cat, doc["id"], "bia")

    def test_conta_nova_adota_o_anonimo(self):
        self._subir("anon:abc")
        self._subir("anon:abc", "outro.txt")
        self._subir("anon:xyz")
        quantos = adotar(self.cat, "anon:abc", "ana")
        self.assertEqual(quantos, 2)
        self.assertEqual(len(visivel(self.cat.listar(acervo="pessoal"),
                                     "pessoal", "ana")), 2)

    def test_limpeza_nao_apaga_o_que_e_publico(self):
        privado = self._subir("anon:abc", "privado.txt")
        publico = self._subir("anon:abc", "publico.txt")
        publicar(self.cat, publico["id"], "anon:abc")
        apagados = apagar_de_anonimos(self.cat, ["anon:abc"])
        self.assertEqual(apagados, 1)
        self.assertIsNone(self.cat.obter(privado["id"]))
        self.assertIsNotNone(self.cat.obter(publico["id"]))


if __name__ == "__main__":
    unittest.main()
