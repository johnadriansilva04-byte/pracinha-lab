"""Testes da fusão: ingestão, split, datas com papel, matemática,
triagem, impacto e linguagem."""

import sys
import unittest
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha import datas, fases, impacto, ingest, linguagem, matematica, pipeline, triagem
from pracinha.scanner import Achado, Documento, Local


class IngestTest(unittest.TestCase):
    def test_texto(self):
        f = ingest.extrair("a.txt", "Olá, mundo".encode("utf-8"))
        self.assertEqual(f.tipo, "texto")
        self.assertEqual(f.texto, "Olá, mundo")
        self.assertFalse(f.ocr_usado)

    def test_pdf_com_texto_nao_ocr(self):
        self.assertFalse(ingest._precisa_ocr([
            "Ofício datado de 11/05/2026, referente a fatos ocorridos em 14/05/2026."]))
        self.assertTrue(ingest._precisa_ocr(["", ""]))
        self.assertTrue(ingest._precisa_ocr(["curto"]))

    def test_docx(self):
        xml = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
               'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Certidão</w:t></w:r>'
               '</w:p></w:body></w:document>')
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", xml)
        f = ingest.extrair("a.docx", buf.getvalue())
        self.assertEqual(f.tipo, "docx")
        self.assertIn("Certidão", f.texto)


class FasesTest(unittest.TestCase):
    def test_single(self):
        atos = fases.dividir("oficio.txt", "OFÍCIO\n\nSantos, 11/05/2026.")
        self.assertEqual(len(atos), 1)
        self.assertEqual(atos[0].fase, "única")

    def test_split_por_ato(self):
        texto = ("[1.1] PETIÇÃO INICIAL\n\nProposta de ANPP em 02/02/2026.\n\n"
                 "[2.1] DECISÃO\n\nHomologação em 10/03/2026.")
        atos = fases.dividir("processo.txt", texto, paginas=2)
        self.assertEqual(len(atos), 2)
        self.assertEqual(atos[0].fase, "proposta")
        self.assertEqual(atos[1].fase, "homologação")


class DatasTest(unittest.TestCase):
    def test_data_de_assinatura_com_ponto(self):
        texto = ("DECISÃO\n\nConsiderando a petição de 10/01/2026, indefiro.\n\n"
                 "Santos, 05/01/2026.")
        self.assertEqual(datas.data_ato(texto), date(2026, 1, 5))

    def test_papeis_e_conflitos(self):
        texto = (
            "OFÍCIO\n\nOfício datado de 11/05/2026.\n"
            "No dia 14/05/2026 ocorreu a visita.\n"
            "Conforme ofício de 12/05/2026, o fato é anterior.\n"
            "A conversa anexa de 15/05/2026 comprova.\n"
            "Santos, 11/05/2026."
        )
        self.assertEqual(datas.data_ato(texto), date(2026, 5, 11))
        papeis = {(p.data, p.papel) for p in datas.extrair_com_papel(texto)}
        self.assertIn((date(2026, 5, 14), "fato"), papeis)
        self.assertIn((date(2026, 5, 15), "anexo"), papeis)
        conflitos = datas.conflitos(texto)
        self.assertGreaterEqual(len(conflitos), 3)
        self.assertTrue(all(c.data_ato == date(2026, 5, 11) for c in conflitos))


class MatematicaTest(unittest.TestCase):
    def _codes(self, texto: str) -> set[str]:
        return {a.codigo[:3] for a in matematica.detectar(Documento(id="d", texto=texto))}

    def test_cnj(self):
        self.assertNotIn("CNJ", self._codes("Processo nº 9000424-91.2025.4.04.7200."))
        self.assertIn("CNJ", self._codes("Processo nº 0001234-56.2026.8.24.0001."))

    def test_cpf_cnpj(self):
        self.assertNotIn("CPF", self._codes("CPF 529.982.247-25."))
        self.assertIn("CPF", self._codes("CPF 123.456.789-00."))
        self.assertIn("CNP", self._codes("CNPJ 11.111.111/1111-11."))

    def test_aritmetica(self):
        self.assertIn("SOM", self._codes("Valor alegado R$ 2.500,00; soma documentada R$ 2.000,00."))
        self.assertIn("PER", self._codes("Percentual alegado 30%; R$ 500,00 / R$ 2.000,00."))
        self.assertIn("PRA", self._codes("Prazo de 30 dias a partir de 01/01/2026; decisão em 15/02/2026."))
        self.assertIn("IDA", self._codes("48 anos. Nascimento em 02/06/1972. Em 10/05/2026."))

    def test_datas(self):
        self.assertIn("FUT", self._codes("Documento de 10/01/2027."))
        self.assertIn("DAT", self._codes("Data 31/02/2026."))

    def test_contradicao_e_cronologia(self):
        self.assertIn("CTR", self._codes("Defiro o pedido e, no mesmo ato, indefiro o pedido."))
        self.assertIn("CRO", self._codes(
            "Ofício datado de 11/05/2026, referente a fatos ocorridos em 14/05/2026. Santos, 11/05/2026."))


class TriagemTest(unittest.TestCase):
    def test_amostra_inclui_fim(self):
        amostra = triagem.amostra_paginas(130, 2)
        self.assertIn(1, amostra)
        self.assertIn(130, amostra)

    def test_status(self):
        doc = Documento(id="d", texto="x")
        fatal = Achado(0, "CRO-01", "CRO", "alta", Local("d"), "diz", "porque")
        formal = Achado(0, "CNJ-01", "CNJ", "alta", Local("d"), "diz", "porque")
        self.assertEqual(triagem.triar(doc, [fatal], 10).status, "MINADO")
        self.assertEqual(triagem.triar(doc, [fatal], 10).paginas_evitadas, 10)
        self.assertEqual(triagem.triar(doc, [formal], 10).status, "VIVO")
        self.assertEqual(triagem.triar(doc, [], 10).status, "LIMPO")

    def test_bundle_nunca_executa(self):
        doc = Documento(id="b", texto="processo inteiro")
        fatal = Achado(0, "CRO-01", "CRO", "alta", Local("b"), "diz", "porque")
        t = triagem.triar(doc, [fatal], 130, bundle=True)
        self.assertEqual(t.status, "VIVO")
        self.assertTrue(t.bundle)
        self.assertEqual(t.paginas_evitadas, 0)


class PipelineTest(unittest.TestCase):
    def test_lote(self):
        res = pipeline.processar_lote("caso", [
            {"nome": "oficio.txt", "texto": (
                "OFÍCIO\n\nOfício datado de 11/05/2026, referente a fatos ocorridos "
                "em 14/05/2026.\n\nSantos, 11/05/2026.")},
            {"nome": "decisao.txt", "texto": (
                "DECISÃO\n\nVistos. Defiro o pedido.\n\nSantos, 05/01/2026.")},
        ])
        self.assertEqual(len(res["documentos"]), 2)
        self.assertIn("MAPA DO BATEDOR", res["mapa"])
        self.assertIn("MINADO", res["mapa"])
        self.assertIn("não declara nulidade", res["relatorio_dano_texto"].lower())
        self.assertTrue(res["impacto"])

    def test_sem_nulidade(self):
        res = pipeline.processar_lote("caso", [
            {"nome": "oficio.txt", "texto": (
                "Ofício datado de 11/05/2026, referente a fatos ocorridos em 14/05/2026.")},
        ])
        texto = res["relatorio_dano_texto"].lower()
        self.assertIn("não declara nulidade", texto)
        self.assertNotIn("é nulo", texto)
        self.assertNotIn("declaro nulo", texto)


if __name__ == "__main__":
    unittest.main()
