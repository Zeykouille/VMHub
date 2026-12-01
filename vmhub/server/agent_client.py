"""Client du Server vers un Agent : mêmes méthodes que `LocalNode`, mais à travers le réseau en TLS mutuel.

Le Server présente son certificat client (signé par la CA, « authentification client ») et vérifie le
certificat de l'Agent avec la même CA : ni l'un ni l'autre ne parle à un inconnu.
"""

from __future__ import annotations

import ssl
from pathlib import Path
from urllib.parse import quote

import httpx

from ..errors import NodeUnavailableError, RemoteError


class AgentNode:
    kind = "agent"

    def __init__(self, name: str, address: str, ca: Path, cert: Path, key: Path, timeout: float = 60):
        self.name = name
        self.address = address
        # Contexte TLS explicite : CA de VMHub pour vérifier l'Agent, certificat client du Server.
        context = ssl.create_default_context(cafile=str(ca))
        context.load_cert_chain(str(cert), str(key))
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        self._client = httpx.Client(
            base_url=f"https://{address}/agent/v1",
            verify=context,
            timeout=httpx.Timeout(timeout, connect=5),
        )

    def close(self) -> None:
        self._client.close()

    def _call(self, method: str, path: str, **kwargs) -> dict:
        try:
            resp = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise NodeUnavailableError(f"le nœud {self.name} ({self.address}) est injoignable") from exc
        if resp.status_code >= 400:
            try:
                err = resp.json()["error"]
                raise RemoteError(err["code"], err["message"], resp.status_code)
            except (ValueError, KeyError, TypeError):
                raise RemoteError(
                    "agent", f"erreur {resp.status_code} sur le nœud {self.name}", resp.status_code
                ) from None
        return resp.json()

    @staticmethod
    def _vm(name: str) -> str:
        return f"/vms/{quote(name, safe='')}"

    def health(self) -> dict:
        return self._call("GET", "/health")

    def list_vms(self) -> list[dict]:
        return self._call("GET", "/vms")["vms"]

    def vm_detail(self, name: str) -> dict:
        return self._call("GET", self._vm(name))

    def layers(self, name: str, commit: str) -> dict:
        return self._call("GET", f"{self._vm(name)}/commits/{quote(commit, safe='')}/layers")

    def diff(self, name: str, rev_from: str, rev_to: str | None = None) -> dict:
        params = {"rev_from": rev_from} | ({"rev_to": rev_to} if rev_to else {})
        return self._call("GET", f"{self._vm(name)}/diff", params=params)

    def audit(self, name: str) -> dict:
        return self._call("GET", f"{self._vm(name)}/audit")

    def start(self, name: str, author: str) -> dict:
        return self._call("POST", f"{self._vm(name)}/start", json={"author": author})

    def stop(self, name: str, author: str, force: bool = False) -> dict:
        return self._call("POST", f"{self._vm(name)}/stop", json={"author": author, "force": force})

    def commit(self, name: str, message: str, author: str, live: bool = False) -> dict:
        return self._call("POST", f"{self._vm(name)}/commit", json={"message": message, "author": author, "live": live})

    def checkout(self, name: str, rev: str, author: str, force: bool = False) -> dict:
        return self._call("POST", f"{self._vm(name)}/checkout", json={"rev": rev, "force": force, "author": author})

    def create_branch(self, name: str, branch: str, start: str, author: str) -> dict:
        return self._call("POST", f"{self._vm(name)}/branches", json={"name": branch, "start": start, "author": author})

    def delete_branch(self, name: str, branch: str, author: str) -> dict:
        return self._call("DELETE", f"{self._vm(name)}/branches/{quote(branch, safe='/')}", params={"author": author})

    def create_tag(self, name: str, tag: str, rev: str, author: str) -> dict:
        return self._call("POST", f"{self._vm(name)}/tags", json={"name": tag, "start": rev, "author": author})

    def simulate_write(self, name: str, author: str) -> dict:
        return self._call("POST", f"{self._vm(name)}/simulate-write", json={"author": author})
