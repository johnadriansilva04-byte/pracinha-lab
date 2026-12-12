"""Leitura de imagem e de PDF escaneado com tesseract.

Chama os binários `tesseract` e `pdftoppm` por subprocesso — sem dependência
Python. Quando eles não existem, devolve texto vazio e um aviso claro, e o
resto do catalogador segue funcionando.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

EXTENSOES_IMAGEM = ("png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp", "gif")
MINIMO_TEXTO_PDF = 60
MAXIMO_PAGINAS = 40


def tesseract() -> str:
    return shutil.which("tesseract") or ""


def pdftoppm() -> str:
    return shutil.which("pdftoppm") or ""


def disponivel() -> bool:
    return bool(tesseract())


def idiomas() -> list[str]:
    binario = tesseract()
    if not binario:
        return []
    try:
        saida = subprocess.run([binario, "--list-langs"], capture_output=True,
                               text=True, timeout=20).stdout
    except Exception:
        return []
    return [l.strip() for l in saida.splitlines()[1:] if l.strip()]


def idioma_escolhido() -> str:
    return _idioma()


def _idioma() -> str:
    disponiveis = idiomas()
    if "por" in disponiveis:
        return "por"
    return "eng" if "eng" in disponiveis else "por"


def _preparar(caminho: Path) -> Path:
    """Amplia e acinzenta a página: letra pequena rende bem mais no OCR."""
    try:
        from PIL import Image
    except Exception:
        return caminho
    try:
        with Image.open(caminho) as img:
            img = img.convert("L")
            if img.width < 1600:
                fator = 1600 / img.width
                img = img.resize((1600, int(img.height * fator)), Image.LANCZOS)
            destino = caminho.with_name(caminho.stem + "_ocr.png")
            img.save(destino)
            return destino
    except Exception:
        return caminho


def ler_imagem(caminho: str | Path) -> str:
    binario = tesseract()
    if not binario:
        return ""
    caminho = _preparar(Path(caminho))
    try:
        saida = subprocess.run(
            [binario, str(caminho), "stdout", "-l", _idioma()],
            capture_output=True, text=True, timeout=180)
    except Exception:
        return ""
    return saida.stdout if saida.returncode == 0 else ""


def texto_de_imagem(nome: str, dados: bytes) -> tuple[str, list[str]]:
    """OCR de um arquivo de imagem enviado."""
    if not disponivel():
        return "", ["Imagem sem leitura automática: instale o tesseract para ler "
                    "documento escaneado."]
    ext = nome.lower().rsplit(".", 1)[-1] if "." in nome else "png"
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / f"pagina.{ext}"
        arquivo.write_bytes(dados)
        texto = ler_imagem(arquivo)
    if not texto.strip():
        return "", ["A imagem não rendeu texto (foto tremida, escura ou sem letra)."]
    return texto.strip(), ["Texto lido por OCR — confira nomes e números no original."]


def texto_de_pdf_escaneado(dados: bytes) -> tuple[str, list[str]]:
    """Converte o PDF em imagens e lê cada página por OCR."""
    if not (disponivel() and pdftoppm()):
        return "", ["PDF sem camada de texto e sem OCR disponível — instale "
                    "tesseract e poppler-utils."]
    with tempfile.TemporaryDirectory() as pasta:
        origem = Path(pasta) / "doc.pdf"
        origem.write_bytes(dados)
        try:
            subprocess.run([pdftoppm(), "-r", "200", "-png", "-f", "1",
                            "-l", str(MAXIMO_PAGINAS), str(origem),
                            str(Path(pasta) / "pg")],
                           capture_output=True, timeout=300)
        except Exception:
            return "", ["Não foi possível abrir o PDF para OCR."]
        paginas = sorted(Path(pasta).glob("pg-*.png"))
        textos = [ler_imagem(p) for p in paginas]
    texto = "\n\n".join(t.strip() for t in textos if t.strip())
    if not texto:
        return "", ["PDF escaneado sem texto legível pelo OCR."]
    aviso = ("Texto lido por OCR de PDF escaneado — confira nomes e números "
             "no original.")
    if len(paginas) >= MAXIMO_PAGINAS:
        aviso += f" Só as {MAXIMO_PAGINAS} primeiras páginas foram lidas."
    return texto, [aviso]
