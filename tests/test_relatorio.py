import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.relatorio import rascunho
from pracinha.scanner import Documento, Esteira


def _caso():
    est = Esteira("caso_teste", "provar que o orgao descumpriu a politica de saude")
    est.fatos_macro = [{"id": "f1", "tipo": "lei", "titulo": "Lei 8.080 de 1990 assistencia a saude",
                        "fonte": "Wikisource", "url": "https://pt.wikisource.org/wiki/Lei_8080"}]
    est.processar(Documento.from_dict({
        "id": "doc_01", "tipo": "oficio", "papel": "B2", "titulo": "Oficio",
        "texto": "OFICIO 22/2024\nA Lei 8.080 de 1990 nao se aplica a este caso, "
                 "pois nao ha previsao de atendimento."}))
    return est


class RascunhoTest(unittest.TestCase):
    def setUp(self):
        self.md = rascunho(_caso(), {"pergunta": "pergunta macro"})

    def test_tem_as_secoes_do_modelo(self):
        for secao in ("# RELATÓRIO TÉCNICO", "## RESUMO", "## 1 INTRODUÇÃO",
                      "## 2 A FÓRMULA EM CADA DOCUMENTO", "## 3 ACHADOS",
                      "## 4 SÍNTESE DA FRAGILIDADE", "## 5 O QUE REQUERER",
                      "## 6 REFERÊNCIAS"):
            self.assertIn(secao, self.md)

    def test_mostra_a_formula_montada(self):
        self.assertIn("A  (fatos extraídos do documento)", self.md)
        self.assertIn("B² (instituição)", self.md)

    def test_cita_documento_e_linha_do_achado(self):
        self.assertIn("doc_01", self.md)
        self.assertIn("linha 2", self.md)
        self.assertIn("se aplica a este caso", self.md)

    def test_referencia_o_fato_macro(self):
        self.assertIn("Lei 8.080 de 1990", self.md)
        self.assertIn("pt.wikisource.org", self.md)
