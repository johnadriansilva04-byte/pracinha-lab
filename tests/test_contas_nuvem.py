"""Contas no Supabase: exercita a lógica sem tocar na rede."""

import unittest
from unittest import mock

from pracinha import contas as modulo
from pracinha.contas import ContasNuvem

ORCID = "0000-0002-1825-0097"


class NuvemFalsa(ContasNuvem):
    """Troca o transporte HTTP por duas listas em memória."""

    def __init__(self):
        self.url, self.chave = "https://exemplo.supabase.co", "chave"
        self.tabelas = {"contas": [], "sessoes": []}

    def _req(self, metodo, tabela, params=None, corpo=None, extra=None):
        linhas = self.tabelas[tabela]
        params = params or {}
        if metodo == "GET":
            saida = list(linhas)
            for chave, valor in params.items():
                if chave in ("select", "limit"):
                    continue
                if valor == "is.null":
                    saida = [l for l in saida if l.get(chave) is None]
                elif valor == "not.is.null":
                    saida = [l for l in saida if l.get(chave) is not None]
                elif valor.startswith("eq."):
                    saida = [l for l in saida if l.get(chave) == valor[3:]]
                elif valor.startswith("lt."):
                    saida = [l for l in saida if (l.get(chave) or "") < valor[3:]]
                elif valor.startswith("gte."):
                    saida = [l for l in saida if (l.get(chave) or "") >= valor[4:]]
            return saida[: int(params.get("limit", len(saida) or 1))]
        if metodo == "POST":
            if tabela == "contas" and any(l["email"] == corpo["email"]
                                          for l in linhas):
                raise ValueError("este e-mail já tem conta")
            linhas.append(dict(corpo))
            return [dict(corpo)]
        if metodo == "PATCH":
            alvo = params.get("id", params.get("token", "")).replace("eq.", "")
            for linha in linhas:
                if linha.get("id") == alvo or linha.get("token") == alvo:
                    linha.update(corpo)
                    return [linha]
            return []
        if metodo == "DELETE":
            alvo = params.get("token", "").replace("eq.", "")
            self.tabelas[tabela] = [l for l in linhas if l.get("token") != alvo]
            return []
        return []


class TestContasNuvem(unittest.TestCase):
    def setUp(self):
        self.contas = NuvemFalsa()

    def test_criar_exige_orcid(self):
        with self.assertRaises(ValueError):
            self.contas.criar("a@b.com", "segredo1", "Ana")
        self.assertEqual(self.contas.tabelas["contas"], [])

    def test_criar_autenticar_e_repetir_email(self):
        conta = self.contas.criar("a@b.com", "segredo1", "Ana", ORCID)
        self.assertEqual(conta["orcid"], "0000-0002-1825-0097")
        self.assertEqual(self.contas.autenticar("A@B.com", "segredo1")["id"],
                         conta["id"])
        self.assertIsNone(self.contas.autenticar("a@b.com", "errada"))
        with self.assertRaises(ValueError):
            self.contas.criar("a@b.com", "outra12", "Ana", ORCID)

    def test_sessao_anonima_vira_sessao_da_conta(self):
        conta = self.contas.criar("a@b.com", "segredo1", "Ana", ORCID)
        sessao = self.contas.abrir()
        self.assertIsNone(sessao["conta_id"])
        self.assertTrue(sessao["anon_id"])

        virada = self.contas.trocar_sessao(sessao["token"], conta["id"])
        self.assertEqual(virada["conta_id"], conta["id"])
        self.assertEqual(self.contas.sessao(sessao["token"])["conta_id"],
                         conta["id"])

        self.contas.encerrar(sessao["token"])
        self.assertIsNone(self.contas.sessao(sessao["token"]))

    def test_anonimos_vencidos_nao_apaga_quem_esta_vivo(self):
        antigo = self.contas.abrir()
        novo = self.contas.abrir()
        for linha in self.contas.tabelas["sessoes"]:
            if linha["token"] == antigo["token"]:
                linha["visto_em"] = "2000-01-01T00:00:00+00:00"
        self.assertEqual(self.contas.anonimos_vencidos(), [antigo["anon_id"]])
        self.assertIn(novo["anon_id"], {l["anon_id"] for l in
                                        self.contas.tabelas["sessoes"]})

    def test_orcid_repetido_e_recusado(self):
        a = self.contas.criar("a@b.com", "segredo1", "Ana", ORCID)
        b = self.contas.criar("c@d.com", "segredo1", "Bia", ORCID)
        self.assertEqual(a["orcid"], b["orcid"])
        with self.assertRaises(ValueError):
            self.contas.definir_orcid(b["id"], ORCID)


class TestEscolhaDeBackend(unittest.TestCase):
    def test_sem_supabase_usa_sqlite(self):
        with mock.patch.dict("os.environ", {"SUPABASE_URL": "",
                                            "SUPABASE_KEY": ""}, clear=False):
            with self.assertRaises(RuntimeError):
                modulo.Contas()
            guardado = modulo.Contas("/tmp/pracinha_teste_contas.db")
            self.assertIsInstance(guardado, modulo.ContasSQLite)


if __name__ == "__main__":
    unittest.main()
