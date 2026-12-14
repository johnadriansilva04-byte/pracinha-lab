"""Ingestão de documentos: classifica a fonte antes de extrair.

Regra de ouro: PDF com camada de texto NUNCA passa por OCR. O OCR é
condicional (scan/imagem) e devolve confiança por página para a triagem.
"""

from __future__ import annotations

import base64
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm"}
DOCX_EXTS = {".docx"}
PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


@dataclass
class Fonte:
    nome: str
    tipo: str
    texto: str
    paginas: int = 1
    ocr_usado: bool = False
    confianca: float | None = None
    erro: str | None = None
    metadados: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"nome": self.nome, "tipo": self.tipo, "paginas": self.paginas,
                "ocr_usado": self.ocr_usado, "confianca": self.confianca,
                "erro": self.erro, "metadados": self.metadados,
                "caracteres": len(self.texto or "")}


def _decodificar(dados: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return dados.decode(encoding)
        except UnicodeDecodeError:
            continue
    return dados.decode("utf-8", errors="ignore")


def _docx_texto(dados: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        xml = z.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragrafos = []
    for p in root.findall(".//w:p", ns):
        texto = "".join(t.text or "" for t in p.findall(".//w:t", ns))
        if texto.strip():
            paragrafos.append(texto)
    return "\n".join(paragrafos)


def _pdf_paginas(dados: bytes) -> list[str]:
    try:
        try:
            import pymupdf  # type: ignore
        except ImportError:
            import fitz as pymupdf  # type: ignore
        with pymupdf.open(stream=dados, filetype="pdf") as doc:
            return [page.get_text() for page in doc]
    except Exception:
        try:
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(io.BytesIO(dados))
            return [(page.extract_text() or "") for page in reader.pages]
        except Exception:
            return []


def _ocr_pdf(dados: bytes, dpi: int = 150) -> tuple[list[str], float | None, str | None]:
    try:
        try:
            import pymupdf  # type: ignore
        except ImportError:
            import fitz as pymupdf  # type: ignore
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except Exception as exc:
        return [], None, f"OCR indisponível: {exc}"
    engine = RapidOCR()
    paginas: list[str] = []
    notas: list[float] = []
    try:
        with pymupdf.open(stream=dados, filetype="pdf") as doc:
            for page in doc:
                pix = page.get_pixmap(dpi=dpi)
                result, _ = engine(pix.tobytes("png"))
                if result:
                    textos = [linha[1] for linha in result if linha and len(linha) >= 3]
                    scores = [float(linha[2]) for linha in result if linha and len(linha) >= 3]
                    paginas.append("\n".join(textos))
                    notas.extend(scores)
                else:
                    paginas.append("")
    except Exception as exc:
        return [], None, f"OCR falhou: {exc}"
    confianca = sum(notas) / len(notas) if notas else None
    return paginas, confianca, None


def _ocr_imagem(dados: bytes) -> tuple[str, float | None, str | None]:
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except Exception as exc:
        return "", None, f"OCR indisponível: {exc}"
    try:
        result, _ = RapidOCR()(dados)
    except Exception as exc:
        return "", None, f"OCR falhou: {exc}"
    if not result:
        return "", None, None
    textos = [linha[1] for linha in result if linha and len(linha) >= 3]
    scores = [float(linha[2]) for linha in result if linha and len(linha) >= 3]
    return "\n".join(textos), (sum(scores) / len(scores) if scores else None), None


def _precisa_ocr(paginas: list[str]) -> bool:
    if not paginas:
        return True
    total = sum(len(p.strip()) for p in paginas)
    if total < 40:
        return True
    return any(len(p.strip()) == 0 for p in paginas)


def extrair(nome: str, dados: bytes, dpi: int = 150) -> Fonte:
    """Classifica a fonte e extrai o texto. Nunca OCR em PDF com texto."""
    sufixo = Path(nome).suffix.lower()
    if sufixo in TEXT_EXTS:
        return Fonte(nome, "texto", _decodificar(dados))
    if sufixo in DOCX_EXTS:
        try:
            return Fonte(nome, "docx", _docx_texto(dados))
        except Exception as exc:
            return Fonte(nome, "docx", "", erro=f"DOCX inválido: {exc}")
    if sufixo in PDF_EXTS:
        paginas = _pdf_paginas(dados)
        texto = "\n".join(paginas)
        if _precisa_ocr(paginas):
            ocr_paginas, confianca, erro = _ocr_pdf(dados, dpi=dpi)
            ocr_texto = "\n".join(ocr_paginas)
            if ocr_texto.strip():
                return Fonte(nome, "pdf_scan", ocr_texto, len(ocr_paginas),
                             ocr_usado=True, confianca=confianca,
                             metadados={"paginas_sem_texto": [i + 1 for i, p in enumerate(paginas) if len(p.strip()) < 20]})
            if texto.strip():
                return Fonte(nome, "pdf_texto", texto, len(paginas),
                             confianca=None, erro=erro,
                             metadados={"paginas_sem_texto": [i + 1 for i, p in enumerate(paginas) if len(p.strip()) < 20]})
            return Fonte(nome, "pdf_scan", "", len(paginas), ocr_usado=False,
                         confianca=confianca, erro=erro or "sem texto extraível")
        return Fonte(nome, "pdf_texto", texto, len(paginas))
    if sufixo in IMAGE_EXTS:
        texto, confianca, erro = _ocr_imagem(dados)
        return Fonte(nome, "imagem", texto, 1, ocr_usado=bool(texto),
                     confianca=confianca, erro=erro)
    return Fonte(nome, "desconhecido", "", erro=f"extensão não suportada: {sufixo}")


def extrair_b64(nome: str, dados_b64: str, dpi: int = 150) -> Fonte:
    try:
        dados = base64.b64decode(dados_b64)
    except Exception as exc:
        return Fonte(nome, "desconhecido", "", erro=f"base64 inválido: {exc}")
    return extrair(nome, dados, dpi=dpi)


def extrair_caminho(caminho: str | Path, dpi: int = 150) -> Fonte:
    p = Path(caminho)
    return extrair(p.name, p.read_bytes(), dpi=dpi)
