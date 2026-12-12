"""Testes do OCR de imagem e de PDF escaneado."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha import ocr
from pracinha.catalogo import extrair_texto


def _imagem_com_texto(pasta: Path) -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1000, 300), "white")
    desenho = ImageDraw.Draw(img)
    desenho.text((60, 80), "CERTIDAO DE OBITO", fill="black")
    desenho.text((60, 140), "Nome: Joao da Silva", fill="black")
    caminho = pasta / "scan.png"
    img.save(caminho)
    return caminho.read_bytes()


@unittest.skipUnless(ocr.disponivel(), "tesseract não instalado")
class OcrTest(unittest.TestCase):
    def test_le_imagem(self):
        with tempfile.TemporaryDirectory() as pasta:
            dados = _imagem_com_texto(Path(pasta))
            texto, avisos = ocr.texto_de_imagem("scan.png", dados)
        self.assertIn("CERTIDA", texto.upper())
        self.assertIn("Joao", texto)
        self.assertTrue(any("OCR" in a for a in avisos))

    def test_extrair_texto_usa_ocr_na_imagem(self):
        with tempfile.TemporaryDirectory() as pasta:
            dados = _imagem_com_texto(Path(pasta))
            texto, _ = extrair_texto("scan.png", dados)
        self.assertIn("Joao", texto)

    def test_idioma_portugues_disponivel(self):
        self.assertIn(ocr.idioma_escolhido(), ("por", "eng"))


class SemOcrTest(unittest.TestCase):
    def test_imagem_sem_ocr_avisa(self):
        original = ocr.tesseract
        ocr.tesseract = lambda: ""
        try:
            texto, avisos = ocr.texto_de_imagem("scan.png", b"nao importa")
        finally:
            ocr.tesseract = original
        self.assertEqual(texto, "")
        self.assertTrue(any("tesseract" in a for a in avisos))


if __name__ == "__main__":
    unittest.main()
