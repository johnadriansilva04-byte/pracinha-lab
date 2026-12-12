"""ORCID: o número que diz quem é o autor.

Formato 0000-0000-0000-0000 (o último dígito pode ser X). O dígito final é
verificação módulo 11 — número inventado não passa.
"""

from __future__ import annotations

import re

REGISTRO = "https://orcid.org/register"
EXPLICACAO = "https://support.orcid.org/hc/pt-br/articles/360006973133"


def normalizar(texto: str) -> str:
    """Aceita com ou sem hífen, com ou sem link, e devolve 0000-0000-0000-0000."""
    bruto = (texto or "").strip()
    bruto = re.sub(r"^https?://orcid\.org/", "", bruto)
    digitos = re.sub(r"[^0-9Xx]", "", bruto).upper()
    if len(digitos) != 16:
        return ""
    return "-".join(digitos[i:i + 4] for i in range(0, 16, 4))


def digito_verificador(base15: str) -> str:
    total = 0
    for caractere in base15:
        total = (total + int(caractere)) * 2
    resto = (12 - total % 11) % 11
    return "X" if resto == 10 else str(resto)


def valido(texto: str) -> bool:
    numero = normalizar(texto)
    if not numero:
        return False
    digitos = numero.replace("-", "")
    if not digitos[:15].isdigit():
        return False
    return digito_verificador(digitos[:15]) == digitos[15]


def link(numero: str) -> str:
    limpo = normalizar(numero)
    return f"https://orcid.org/{limpo}" if limpo else ""


def como_tirar() -> list[str]:
    return [
        "abre orcid.org/register (é grátis e leva uns 2 minutos)",
        "preenche nome, e-mail e uma senha; confirma o e-mail",
        "escolhe a privacidade (pode deixar público só o nome)",
        "o número aparece no seu perfil, no formato 0000-0000-0000-0000",
        "cola aqui — o dígito final é conferido na hora",
    ]
