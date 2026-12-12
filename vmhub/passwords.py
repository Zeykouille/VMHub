"""Mots de passe des comptes **dans les VM** (connexion par la console), au format de /etc/shadow.

Le mot de passe en clair ne sort pas du Server : il y est haché (SHA-512 crypt, « $6$ », le format
par défaut de Debian et Ubuntu), et seul le haché voyage jusqu'au nœud puis dans le disque de la VM.
Implémentation directe de la spécification d'Ulrich Drepper : le module `crypt` n'existe plus en
Python 3.13 et la bibliothèque standard n'offre pas ce format.
"""

from __future__ import annotations

import hashlib
import re
import secrets

from .errors import InvalidRefNameError

MAX_LENGTH = 128  # pas de longueur minimale : au choix de l'utilisateur
ITOA64 = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
SHA512_HASH = re.compile(r"^\$6\$[./A-Za-z0-9]{1,16}\$[./A-Za-z0-9]{86}$")
ACCOUNT = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
# ordre des octets du résultat dans l'encodage final (spécification SHA-crypt)
_ORDER = [
    (0, 21, 42), (22, 43, 1), (44, 2, 23), (3, 24, 45), (25, 46, 4), (47, 5, 26), (6, 27, 48),
    (28, 49, 7), (50, 8, 29), (9, 30, 51), (31, 52, 10), (53, 11, 32), (12, 33, 54), (34, 55, 13),
    (56, 14, 35), (15, 36, 57), (37, 58, 16), (59, 17, 38), (18, 39, 60), (40, 61, 19), (62, 20, 41),
]  # fmt: skip


def check_password(password: str) -> None:
    if not password:
        raise InvalidRefNameError("le mot de passe de la VM ne peut pas être vide")
    if len(password) > MAX_LENGTH:
        raise InvalidRefNameError(f"le mot de passe de la VM ne doit pas dépasser {MAX_LENGTH} caractères")
    if any(ord(c) < 32 or ord(c) == 127 for c in password):
        raise InvalidRefNameError("le mot de passe de la VM ne doit pas contenir de caractère de contrôle")


def check_hash(password_hash: str) -> None:
    if not SHA512_HASH.match(password_hash):
        raise InvalidRefNameError("mot de passe haché invalide (format SHA-512 « $6$… » attendu)")


def check_account(user: str) -> None:
    if not ACCOUNT.match(user):
        raise InvalidRefNameError(f"nom de compte invalide : « {user} »")


def _repeat(digest: bytes, length: int) -> bytes:
    return (digest * (length // len(digest) + 1))[:length]


def _b64(b2: int, b1: int, b0: int, n: int) -> str:
    w = (b2 << 16) | (b1 << 8) | b0
    out = []
    for _ in range(n):
        out.append(ITOA64[w & 0x3F])
        w >>= 6
    return "".join(out)


def sha512_crypt(password: str, salt: str | None = None, rounds: int = 5000) -> str:
    """Haché « $6$sel$… » (5000 tours, la valeur par défaut, notée sans « rounds= »)."""
    p = password.encode("utf-8")
    s = (salt if salt is not None else "".join(secrets.choice(ITOA64) for _ in range(16))).encode()[:16]
    b = hashlib.sha512(p + s + p).digest()
    a = hashlib.sha512(p + s)
    n = len(p)
    while n > 64:
        a.update(b)
        n -= 64
    a.update(b[:n])
    n = len(p)
    while n:
        a.update(b if n & 1 else p)
        n >>= 1
    c = a.digest()
    pp = _repeat(hashlib.sha512(p * len(p)).digest(), len(p))
    ss = _repeat(hashlib.sha512(s * (16 + c[0])).digest(), len(s))
    for i in range(rounds):
        h = hashlib.sha512(pp if i & 1 else c)
        if i % 3:
            h.update(ss)
        if i % 7:
            h.update(pp)
        h.update(c if i & 1 else pp)
        c = h.digest()
    encoded = "".join(_b64(c[x], c[y], c[z], 4) for x, y, z in _ORDER) + _b64(0, 0, c[63], 2)
    return f"$6${s.decode()}${encoded}"


def hash_password(password: str) -> str:
    check_password(password)
    return sha512_crypt(password)


def login_account(passwd: str, wanted: str | None = None) -> str:
    """Le compte dont on change le mot de passe : celui demandé, sinon le premier compte humain (UID ≥ 1000)."""
    accounts = []
    for line in passwd.splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isdigit():
            continue
        name, uid, shell = fields[0], int(fields[2]), fields[6]
        if wanted is not None:
            if name == wanted:
                return name
        elif 1000 <= uid < 60000 and not shell.endswith(("nologin", "false")):
            accounts.append((uid, name))
    if wanted is not None:
        raise InvalidRefNameError(f"le compte « {wanted} » n'existe pas dans la VM")
    if not accounts:
        raise InvalidRefNameError(
            "aucun compte utilisateur dans la VM (il est créé à son premier démarrage) : "
            "démarrez-la une fois, ou précisez le compte (par exemple root)"
        )
    return min(accounts)[1]


def set_shadow_password(shadow: str, user: str, password_hash: str, today: int) -> str:
    """/etc/shadow avec le nouveau haché pour `user` (compte déverrouillé, date de changement à aujourd'hui)."""
    check_hash(password_hash)
    lines, found = [], False
    for line in shadow.splitlines():
        fields = line.split(":")
        if fields[0] == user and len(fields) >= 3:
            fields[1], fields[2] = password_hash, str(today)
            line, found = ":".join(fields), True
        lines.append(line)
    if not found:
        raise InvalidRefNameError(f"le compte « {user} » est absent de /etc/shadow dans la VM")
    return "\n".join(lines) + "\n"
