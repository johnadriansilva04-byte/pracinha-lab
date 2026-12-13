"""Testes da porta de recepção e do catalogador (stdlib unittest)."""

import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.catalogo import (SQLiteCatalogo, analisar_selecionados, catalogar,
                               extrair_texto, triar)
from pracinha.scanner import Esteira


ARTIGO = """Resumo
Este artigo analisa a eugenia no Brasil. A metodologia usou amostra de 120 documentos.
Palavras-chave: eugenia; racismo; higiene racial.
Abstract
We analyze eugenics in Brazil.
Referências
SILVA, J. Eugenia e nação. Revista de História, 1935.
"""

DECISAO = """DECISÃO
Vistos os autos do processo 0001234-56.2026.8.24.0001.
Indefiro o pedido por falta de documento.
"""

PETICAO = """EXCELENTÍSSIMO SENHOR DOUTOR JUIZ
A requerente vem requerer a retificação do registro civil.
"""

CERTIDAO = """CERTIDÃO DE NASCIMENTO
Certifico que o assento nº 12345 foi lavrado neste cartório.
Nome: Maria Aparecida de Souza
"""


class TriagemTest(unittest.TestCase):
    def test_artigo_cientifico(self):
        t = triar("artigo_eugenia.pdf", ARTIGO)
        self.assertEqual(t["tipo_sugerido"], "artigo_cientifico")
        self.assertEqual(t["confianca"], "alta")
        self.assertEqual(t["tema"], "eugenia")
        self.assertEqual(t["papel_sugerido"], "A")

    def test_decisao(self):
        t = triar("decisao.txt", DECISAO)
        self.assertEqual(t["tipo_sugerido"], "decisao")
        self.assertEqual(t["papel_sugerido"], "D")

    def test_peticao(self):
        t = triar("peticao.txt", PETICAO)
        self.assertEqual(t["tipo_sugerido"], "peticao")
        # peça ao juízo é voz institucional (B₂); B¹ é o que o assistido contou
        self.assertEqual(t["papel_sugerido"], "B2")

    def test_certidao(self):
        t = triar("certidao.txt", CERTIDAO)
        self.assertEqual(t["tipo_sugerido"], "certidao")
        self.assertEqual(t["papel_sugerido"], "A")

    def test_tipo_declarado_vence(self):
        t = triar("x.txt", "texto qualquer", tipo_declarado="laudo")
        self.assertEqual(t["tipo_sugerido"], "laudo")
        self.assertEqual(t["confianca"], "declarada")

    def test_sinais_tem_linha(self):
        t = triar("decisao.txt", DECISAO)
        self.assertTrue(t["sinais"])
        self.assertTrue(all("linha" in s and s["linha"] >= 1 for s in t["sinais"]))

    def test_metricas(self):
        t = triar("decisao.txt", DECISAO)
        self.assertGreaterEqual(t["metricas"]["datas"], 0)
        self.assertGreater(t["metricas"]["caracteres"], 0)


class ExtracaoTest(unittest.TestCase):
    def test_txt(self):
        texto, avisos = extrair_texto("a.txt", b"BOLETIM\n\nTaxa: 12%")
        self.assertIn("12%", texto)
        self.assertEqual(avisos, [])

    def test_html(self):
        texto, _ = extrair_texto("a.html", b"<p>Taxa de <b>inflacao</b>: 12%</p>")
        self.assertIn("inflacao", texto)
        self.assertNotIn("<b>", texto)

    def test_json_usa_campo_texto(self):
        dados = json.dumps({"texto": "conteudo real"}).encode()
        texto, _ = extrair_texto("a.json", dados)
        self.assertEqual(texto, "conteudo real")

    def test_docx(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml",
                       "<w:document><w:body><w:p><w:r><w:t>Relatório da FEB</w:t>"
                       "</w:r></w:p></w:body></w:document>")
        texto, _ = extrair_texto("a.docx", buf.getvalue())
        self.assertIn("Relatório da FEB", texto)

    def test_pdf_simples(self):
        pdf = (b"%PDF-1.4\n1 0 obj\n<<>>\nstream\n"
               b"BT (Relatorio da Forca Expedicionaria) Tj ET\nendstream\nendobj\n")
        texto, avisos = extrair_texto("a.pdf", pdf)
        self.assertIn("Relatorio da Forca Expedicionaria", texto)
        self.assertTrue(avisos)


class EstanteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = SQLiteCatalogo(Path(self.tmp.name) / "estante.db")

    def tearDown(self):
        self.cat.conn.close()
        self.tmp.cleanup()

    def test_catalogar_e_listar(self):
        linha = catalogar(self.cat, "caso1", "artigo.txt", ARTIGO.encode())
        self.assertEqual(linha["caso"], "caso1")
        self.assertEqual(linha["tipo"], "artigo_cientifico")
        self.assertEqual(linha["triagem"]["tema"], "eugenia")
        self.assertEqual(linha["status"], "na_estante")
        self.assertEqual(len(self.cat.listar("caso1")), 1)
        self.assertEqual(self.cat.listar("outro"), [])

    def test_atualizar_e_remover(self):
        linha = catalogar(self.cat, "c", "a.txt", DECISAO.encode())
        novo = self.cat.atualizar(linha["id"], {"titulo": "outro título",
                                                "papel": "D"})
        self.assertEqual(novo["titulo"], "outro título")
        self.assertTrue(self.cat.remover(linha["id"]))
        self.assertIsNone(self.cat.obter(linha["id"]))

    def test_analisar_selecionados(self):
        a = catalogar(self.cat, "c", "certidao.txt",
                      ("CERTIDÃO\n\nNome: Maria\nData de nascimento: 06/06/1972\n").encode())
        b = catalogar(self.cat, "c", "peticao.txt",
                      ("PETIÇÃO\n\nData de nascimento: 02/06/1972\n"
                       "Requer a retificação do registro civil.\n").encode())
        est = Esteira("c")
        saida = analisar_selecionados(self.cat, est, [b["id"], a["id"]])
        self.assertEqual(len(saida), 2)
        self.assertEqual([x["doc"] for x in saida], ["doc_01", "doc_02"])
        self.assertEqual(est.achados[0].codigo, "CTR-01")
        self.assertEqual(self.cat.obter(a["id"])["status"], "analisado")

    def test_analisado_nao_repete(self):
        linha = catalogar(self.cat, "c", "a.txt", DECISAO.encode())
        est = Esteira("c")
        analisar_selecionados(self.cat, est, [linha["id"]])
        saida = analisar_selecionados(self.cat, est, [linha["id"]])
        self.assertEqual(saida[0].get("ignorado"), "já analisado")
        self.assertEqual(len(est.docs), 1)


if __name__ == "__main__":
    unittest.main()


class BibliotecaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = SQLiteCatalogo(Path(self.tmp.name) / "b.db")

    def tearDown(self):
        self.cat.conn.close()
        self.tmp.cleanup()

    def test_acervo_padrao_e_pessoal(self):
        linha = catalogar(self.cat, "c", "a.txt", DECISAO.encode())
        self.assertEqual(linha["acervo"], "pessoal")

    def test_garantir_biblioteca_uma_vez(self):
        from pracinha.catalogo import garantir_biblioteca
        caminho = Path(self.tmp.name) / "bib.json"
        caminho.write_text(json.dumps({"fonte": "teste", "documentos": [
            {"id": "x", "titulo": "Estudo de eugenia", "tipo": "estudo",
             "texto": "A eugenia defendia a seleção da população."}]}), "utf-8")
        self.assertEqual(garantir_biblioteca(self.cat, caminho), 1)
        self.assertEqual(garantir_biblioteca(self.cat, caminho), 0)
        self.assertEqual(len(self.cat.listar(acervo="pracinha")), 1)

    def test_copiar_para_caso(self):
        from pracinha.catalogo import copiar_para_caso, garantir_biblioteca
        caminho = Path(self.tmp.name) / "bib.json"
        caminho.write_text(json.dumps({"documentos": [
            {"id": "x", "titulo": "Certidão", "tipo": "certidão",
             "texto": "CERTIDÃO\n\nNome: Ana\n"}]}), "utf-8")
        garantir_biblioteca(self.cat, caminho)
        curado = self.cat.listar(acervo="pracinha")[0]
        novo = copiar_para_caso(self.cat, curado["id"], "caso9")
        self.assertEqual(novo["caso"], "caso9")
        self.assertEqual(novo["acervo"], "pessoal")
        self.assertEqual(novo["origem_id"], curado["id"])
        self.assertEqual(len(self.cat.listar("caso9")), 1)

    def test_listar_filtra_acervo(self):
        catalogar(self.cat, "c", "a.txt", DECISAO.encode())
        self.assertEqual(len(self.cat.listar(acervo="pessoal")), 1)
        self.assertEqual(self.cat.listar(acervo="pracinha"), [])
