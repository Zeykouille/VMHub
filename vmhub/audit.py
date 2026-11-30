"""Journal d'audit au format JSON Lines : une ligne JSON par action.

Chaque entrée indique qui, quoi, quand, sur quelle cible et avec quel résultat.
Le journal ne contient jamais de secret (mot de passe, code MFA, jeton).
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

_lock = threading.Lock()


class AuditLog:
    def __init__(self, path: Path):
        self.path = Path(path)

    def write(self, action: str, result: str, user: str | None = None, **fields: object) -> dict:
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "user": user,
            "action": action,
            "result": result,
            **{k: v for k, v in fields.items() if v is not None},
        }
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _lock:
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        return entry

    def tail(self, limit: int = 50) -> list[dict]:
        if not self.path.is_file():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()[-limit:]
        out = []
        for line in reversed(lines):
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out
