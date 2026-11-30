"""Primitives de sécurité : mots de passe, jetons, codes MFA (TOTP) et codes de secours."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

import pyotp

# scrypt : fonction de dérivation lente, résistante au matériel spécialisé (stdlib Python).
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
_SCRYPT_MAXMEM = 64 * 1024 * 1024
MIN_PASSWORD_LENGTH = 12
TOTP_ISSUER = "VMHub"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, dklen=32, maxmem=_SCRYPT_MAXMEM, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        # Calcul factice pour que la durée ne révèle pas si le compte existe.
        hashlib.scrypt(b"x", salt=b"0" * 16, dklen=32, maxmem=_SCRYPT_MAXMEM, **_SCRYPT)
        return False
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        candidate = hashlib.scrypt(
            password.encode("utf-8"),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=32,
            maxmem=_SCRYPT_MAXMEM,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, base64.b64decode(digest))


def password_problem(password: str, confirm: str, username: str) -> str | None:
    """Renvoie un message si le mot de passe est refusé, sinon None."""
    if password != confirm:
        return "Les deux mots de passe ne correspondent pas."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Le mot de passe doit faire au moins {MIN_PASSWORD_LENGTH} caractères."
    if username.lower() in password.lower():
        return "Le mot de passe ne doit pas contenir le nom d'utilisateur."
    return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Les jetons ne sont stockés que sous forme d'empreinte : une fuite de la base ne les révèle pas."""
    return hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()


# ------------------------------------------------------------------ TOTP


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, username: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=TOTP_ISSUER)


def verify_totp(secret: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """Vérifie un code à 6 chiffres. Renvoie le pas de temps utilisé, ou None si refusé.

    Accepte une dérive d'un pas (30 s) et refuse la réutilisation d'un code déjà accepté.
    """
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return None
    totp = pyotp.TOTP(secret)
    now = time.time() if now is None else now
    current = int(now // totp.interval)
    for step in (current, current - 1, current + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(totp.at(step * totp.interval), code):
            return step
    return None


# ------------------------------------------------------------------ codes de secours


def new_recovery_codes(count: int = 8) -> list[str]:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # sans caractères ambigus
    return ["-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2)) for _ in range(count)]


def normalize_recovery_code(code: str) -> str:
    raw = "".join(ch for ch in code.lower() if ch.isalnum())
    return f"{raw[:4]}-{raw[4:]}" if len(raw) == 8 else raw
