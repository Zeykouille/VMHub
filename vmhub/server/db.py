"""Base SQLite du Server : utilisateurs, sessions, jetons d'activation, codes de secours, échecs de connexion."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

ROLES = ("lecteur", "dev", "admin")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role          TEXT NOT NULL CHECK (role IN ('lecteur', 'dev', 'admin')),
    password_hash TEXT,
    totp_secret   TEXT,
    totp_enabled  INTEGER NOT NULL DEFAULT 0,
    totp_last_step INTEGER,
    disabled      INTEGER NOT NULL DEFAULT 0,
    created_at    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    stage      TEXT NOT NULL CHECK (stage IN ('mfa', 'full')),
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    ip         TEXT
);
CREATE TABLE IF NOT EXISTS setup_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL,
    used_at    INTEGER
);
CREATE TABLE IF NOT EXISTS recovery_codes (
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    used_at   INTEGER,
    PRIMARY KEY (user_id, code_hash)
);
CREATE TABLE IF NOT EXISTS login_failures (
    key TEXT NOT NULL,
    ts  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_failures ON login_failures(key, ts);
CREATE TABLE IF NOT EXISTS nodes (
    name        TEXT PRIMARY KEY,
    address     TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    enrolled_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS enrollment_tokens (
    token_hash TEXT PRIMARY KEY,
    node       TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at    INTEGER
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            yield conn
        finally:
            conn.close()

    def init(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            # migrations : colonnes ajoutées après la première version
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
            for column in ("last_login_at INTEGER", "last_login_ip TEXT"):
                if column.split()[0] not in columns:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {column}")
        self.path.chmod(0o600)

    # ---- utilisateurs

    def create_user(self, username: str, role: str) -> int:
        if role not in ROLES:
            raise ValueError(f"rôle inconnu : {role} (attendu : {', '.join(ROLES)})")
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO users (username, role, created_at) VALUES (?, ?, ?)",
                (username, role, int(time.time())),
            )
            return int(cur.lastrowid)

    def user_by_name(self, username: str) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    def user_by_id(self, user_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    def list_users(self) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM users ORDER BY username").fetchall()

    def update_user(self, user_id: int, **fields: object) -> None:
        allowed = {
            "password_hash",
            "totp_secret",
            "totp_enabled",
            "totp_last_step",
            "disabled",
            "role",
            "last_login_at",
            "last_login_ip",
        }
        if not fields or not set(fields) <= allowed:
            raise ValueError("champ non modifiable")
        cols = ", ".join(f"{k} = ?" for k in fields)
        with self.connect() as conn:
            conn.execute(f"UPDATE users SET {cols} WHERE id = ?", (*fields.values(), user_id))

    def delete_user(self, user_id: int) -> None:
        """Supprime le compte ; ses sessions, jetons d'activation et codes de secours partent avec (cascade)."""
        with self.connect() as conn:
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    # ---- jetons d'activation (définir son mot de passe)

    def add_setup_token(self, user_id: int, token_hash: str, ttl: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE setup_tokens SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (int(time.time()), user_id)
            )
            conn.execute(
                "INSERT INTO setup_tokens VALUES (?, ?, ?, NULL)", (token_hash, user_id, int(time.time()) + ttl)
            )

    def valid_setup_token(self, token_hash: str) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                "SELECT * FROM setup_tokens WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
                (token_hash, int(time.time())),
            ).fetchone()

    def use_setup_token(self, token_hash: str) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE setup_tokens SET used_at = ? WHERE token_hash = ?", (int(time.time()), token_hash))

    # ---- sessions

    def create_session(self, token_hash: str, user_id: int, stage: str, ttl: int, ip: str | None) -> None:
        now = int(time.time())
        with self.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            conn.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)", (token_hash, user_id, stage, now, now + ttl, ip)
            )

    def get_session(self, token_hash: str) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                "SELECT s.*, u.username, u.role, u.disabled, u.totp_enabled FROM sessions s "
                "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ?",
                (token_hash, int(time.time())),
            ).fetchone()

    def delete_session(self, token_hash: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def delete_user_sessions(self, user_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    # ---- codes de secours

    def set_recovery_codes(self, user_id: int, hashes: list[str]) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
            conn.executemany("INSERT INTO recovery_codes VALUES (?, ?, NULL)", [(user_id, h) for h in hashes])

    def use_recovery_code(self, user_id: int, code_hash: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE recovery_codes SET used_at = ? WHERE user_id = ? AND code_hash = ? AND used_at IS NULL",
                (int(time.time()), user_id, code_hash),
            )
            return cur.rowcount == 1

    def remaining_recovery_codes(self, user_id: int) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM recovery_codes WHERE user_id = ? AND used_at IS NULL", (user_id,)
            ).fetchone()
            return int(row[0])

    # ---- limitation des tentatives

    def add_failure(self, *keys: str) -> None:
        now = int(time.time())
        with self.connect() as conn:
            conn.executemany("INSERT INTO login_failures VALUES (?, ?)", [(k, now) for k in keys])

    def failures(self, key: str, window: int) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM login_failures WHERE key = ? AND ts > ?", (key, int(time.time()) - window)
            ).fetchone()
            return int(row[0])

    def clear_failures(self, key: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM login_failures WHERE key = ?", (key,))

    # ---- nœuds (Agents enrôlés)

    def add_enrollment_token(self, node: str, token_hash: str, ttl: int) -> None:
        now = int(time.time())
        with self.connect() as conn:
            conn.execute("UPDATE enrollment_tokens SET used_at = ? WHERE node = ? AND used_at IS NULL", (now, node))
            conn.execute("INSERT INTO enrollment_tokens VALUES (?, ?, ?, NULL)", (token_hash, node, now + ttl))

    def consume_enrollment_token(self, token_hash: str) -> str | None:
        """Utilise un jeton valide et renvoie le nom du nœud prévu, ou None. Usage unique, même en concurrence."""
        now = int(time.time())
        with self.connect() as conn:
            row = conn.execute(
                "SELECT node FROM enrollment_tokens WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
                (token_hash, now),
            ).fetchone()
            if row is None:
                return None
            cur = conn.execute(
                "UPDATE enrollment_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL", (now, token_hash)
            )
            return row["node"] if cur.rowcount == 1 else None

    def register_node(self, name: str, address: str, fingerprint: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO nodes VALUES (?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
                "address = excluded.address, fingerprint = excluded.fingerprint, enrolled_at = excluded.enrolled_at",
                (name, address, fingerprint, int(time.time())),
            )

    def list_nodes(self) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM nodes ORDER BY name").fetchall()

    def remove_node(self, name: str) -> bool:
        with self.connect() as conn:
            return conn.execute("DELETE FROM nodes WHERE name = ?", (name,)).rowcount == 1

    # ---- administration

    def list_sessions(self) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                "SELECT s.*, u.username, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.expires_at > ? ORDER BY s.created_at DESC",
                (int(time.time()),),
            ).fetchall()

    def delete_session_by_prefix(self, prefix: str) -> sqlite3.Row | None:
        """Ferme la session dont l'empreinte commence par `prefix` (16 caractères, unique en pratique)."""
        if len(prefix) < 16:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT s.*, u.username FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash LIKE ?",
                (prefix + "%",),
            ).fetchone()
            if row is not None:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (row["token_hash"],))
            return row

    def count_active_admins(self) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled = 0").fetchone()
            return int(row[0])
