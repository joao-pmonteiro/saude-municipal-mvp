"""Hash de senha com scrypt (biblioteca padrão), compartilhado entre ETL e API."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

N, R, P = 2**14, 8, 1


def gerar_hash(senha: str) -> str:
    sal = os.urandom(16)
    dk = hashlib.scrypt(senha.encode(), salt=sal, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${base64.b64encode(sal).decode()}${base64.b64encode(dk).decode()}"


def conferir(senha: str, armazenado: str | None) -> bool:
    if not armazenado or not armazenado.startswith("scrypt$"):
        return False
    _, n, r, p, sal, dk = armazenado.split("$")
    calc = hashlib.scrypt(senha.encode(), salt=base64.b64decode(sal), n=int(n), r=int(r), p=int(p), dklen=32)
    return hmac.compare_digest(calc, base64.b64decode(dk))


def senha_temporaria() -> str:
    return secrets.token_urlsafe(9)


def validar_nova(senha: str) -> str | None:
    """Devolve o motivo da recusa, ou None se a senha serve."""
    if len(senha) < 8:
        return "a senha precisa ter pelo menos 8 caracteres"
    if senha.isdigit() or senha.isalpha():
        return "use letras e números"
    return None
