"""Supervision côté Server : relevés des nœuds, historique court en mémoire, alertes journalisées.

Les nœuds sont interrogés (en parallèle) au plus une fois par intervalle, quand l'interface demande
les mesures : tant qu'un écran est ouvert, l'historique se remplit. Une alerte est écrite dans
l'audit du Server quand un nœud devient injoignable (puis quand il revient), et quand le disque
d'un nœud dépasse le seuil (puis quand il repasse en dessous) — une seule fois par changement.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from ..errors import VMHubError

ONLINE, OFFLINE = "en ligne", "injoignable"


class Monitor:
    def __init__(self, audit, interval: float = 10, history: int = 60, disk_threshold: float = 90):
        self.audit = audit
        self.interval = interval
        self.disk_threshold = disk_threshold
        self._size = history
        self._history: dict[str, deque] = {}
        self._status: dict[str, str] = {}
        self._disk_alert: set[str] = set()
        self._last = 0.0
        self._cache: list[dict] | None = None
        self._lock = threading.Lock()

    @staticmethod
    def _query(node):
        try:
            return node.stats(), None
        except VMHubError as exc:
            return None, exc.message

    def _point(self, name: str, s: dict) -> dict:
        hist = self._history.setdefault(name, deque(maxlen=self._size))
        prev = hist[-1] if hist else None
        pct = lambda used, total: round(100 * used / total, 1) if used is not None and total else None  # noqa: E731
        point = {
            "time": s["time"],
            "cpu": s.get("cpu_percent"),
            "memory": pct(s.get("memory_used"), s.get("memory_total")),
            "disk": pct(s.get("disk_used"), s.get("disk_total")),
            "net_rx": s.get("net_rx"),
            "net_tx": s.get("net_tx"),
            "rx_rate": None,
            "tx_rate": None,
        }
        if prev and s.get("net_rx") is not None and prev["net_rx"] is not None and s["time"] > prev["time"]:
            dt = s["time"] - prev["time"]
            point["rx_rate"] = max(0, round((s["net_rx"] - prev["net_rx"]) / dt))
            point["tx_rate"] = max(0, round((s["net_tx"] - prev["net_tx"]) / dt))
        hist.append(point)
        return point

    def _alerts(self, name: str, status: str, error: str | None, point: dict | None) -> None:
        before = self._status.get(name)
        if status == OFFLINE and before != OFFLINE:
            self.audit.write("alerte.noeud", "injoignable", node=name, error=error)
        elif status == ONLINE and before == OFFLINE:
            self.audit.write("alerte.noeud", "rétabli", node=name)
        self._status[name] = status
        disk = point and point["disk"]
        if disk is not None and disk >= self.disk_threshold and name not in self._disk_alert:
            self._disk_alert.add(name)
            self.audit.write("alerte.disque", "seuil dépassé", node=name, percent=disk, threshold=self.disk_threshold)
        elif disk is not None and disk < self.disk_threshold - 5 and name in self._disk_alert:
            self._disk_alert.discard(name)
            self.audit.write("alerte.disque", "rétabli", node=name, percent=disk)

    def sample(self, nodes: dict, force: bool = False) -> list[dict]:
        with self._lock:
            now = time.monotonic()
            if self._cache is not None and not force and now - self._last < self.interval:
                return self._cache
            names = list(nodes)
            with ThreadPoolExecutor(max_workers=max(1, len(names))) as pool:
                results = list(pool.map(lambda n: self._query(nodes[n]), names))
            out = []
            for name, (stats, error) in zip(names, results, strict=True):
                status = ONLINE if stats is not None else OFFLINE
                point = self._point(name, stats) if stats is not None else None
                self._alerts(name, status, error, point)
                entry = {
                    "name": name,
                    "kind": nodes[name].kind,
                    "status": status,
                    "history": list(self._history.get(name, [])),
                }
                if stats is not None:
                    entry["stats"] = stats
                else:
                    entry["error"] = error
                out.append(entry)
            for gone in set(self._history) - set(names):  # nœud retiré
                self._history.pop(gone, None)
                self._status.pop(gone, None)
            self._cache, self._last = out, now
            return out
