import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.destrinchar import destrinchar
from pracinha.scanner import Documento, Esteira


ET = """RELATÓRIO DE OCORRÊNCIA
Em 12 de março de 2026, por volta das 23h, luzes desceram sobre o campo na zona leste de São Paulo e queimaram o mato.
O mato encontra-se queimado até a presente data.
Três famílias relataram prejuízos materiais.
A aparição foi registrada na Revista X em 15 de março de 2026.
Conclui-se que o ET causou o incêndio e prejudicou a população.
Recomenda-se que a população corra do ET, pois os ETs são muito perigosos."""


class DestrincharTest(unittest.TestCase):
    def test_separa_fato_tese_e_encaminhamento(self):
        d = destrinchar(ET)
        a = " ".join(i["texto"] for i in d["A"])
        self.assertIn("queimaram o mato", a)
        self.assertIn("famílias relataram", a)
        self.assertIn("Revista X", a)
        self.assertTrue(any(i["causal"] for i in d["B1"]))
        self.assertEqual(d["B2"], [])
        self.assertTrue(any("Recomenda-se" in i["texto"] for i in d["D"]))

    def test_marca_fato_sem_documento_citado(self):
        d = destrinchar(ET)
        por_trecho = {i["texto"][:20]: i for i in d["A"]}
        queimado = next(i for i in d["A"] if "encontra-se queimado" in i["texto"])
        self.assertFalse(queimado["documentado"])
        revista = next(i for i in d["A"] if "Revista X" in i["texto"])
        self.assertTrue(revista["documentado"])
        self.assertGreaterEqual(d["resumo"]["A_sem_documento"], 1)

    def test_leitura_conta_sem_percentual(self):
        d = destrinchar(ET)
        leitura = d["resumo"]["leitura"]
        self.assertIn("B₂ ausente", leitura)
        self.assertNotIn("%", leitura)


    def test_voz_do_relator_poe_a_tese_em_b2(self):
        d = destrinchar(ET, voz="relator")
        self.assertEqual(d["B1"], [])
        self.assertTrue(any("ET causou" in i["texto"] for i in d["B2"]))

    def test_primeiro_fato_e_o_assunto_principal(self):
        d = destrinchar(ET)
        self.assertTrue(d["A"][0].get("principal"))
        self.assertIn("queimaram o mato", d["resumo"]["principal"])

    def test_d_paralelo_contrasta_documento_e_metodo(self):
        est = Esteira("et")
        rel = est.processar(Documento.from_dict({
            "id": "doc_01", "tipo": "relatório", "papel": "A",
            "titulo": "Relato de aparição", "texto": ET}))
        dp = rel.d_paralelo
        self.assertTrue(any("Recomenda-se" in t for t in dp["real"]))
        self.assertTrue(dp["metodo"])
        self.assertTrue(dp["divergencia"])

    def test_documento_fiel_fecha_em_acordo(self):
        texto = """OFÍCIO 12/2026
        Consta do laudo 45/2026, juntado em 03/02/2026, que o imóvel foi
        vistoriado em 02/02/2026.
        Conclui-se que a vistoria ocorreu em 02/02/2026, conforme laudo 45/2026."""
        est = Esteira("fiel")
        rel = est.processar(Documento.from_dict({
            "id": "doc_01", "tipo": "ofício", "papel": "A",
            "titulo": "Ofício 12/2026", "data_documento": "2026-02-03",
            "texto": texto}))
        self.assertEqual(rel.achados, [])
        self.assertTrue(rel.d_paralelo["acordo"])
        self.assertFalse(rel.d_paralelo["divergencia"])

    def test_auditoria_formula_b1_a_partir_do_achado(self):
        est = Esteira("et")
        rel = est.processar(Documento.from_dict({
            "id": "doc_01", "tipo": "relatório", "papel": "A",
            "titulo": "Relato de aparição", "texto": ET}))
        codigos = [i["codigo"] for i in rel.b1_sugerido]
        self.assertIn("GEN-03", codigos)
        self.assertTrue(all(i["local"]["documento"] == "doc_01"
                            for i in rel.b1_sugerido))


if __name__ == "__main__":
    unittest.main()
