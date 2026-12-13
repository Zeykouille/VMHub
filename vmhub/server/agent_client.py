"""Client du Server vers un Agent : mêmes méthodes que `LocalNode`, mais à travers le réseau en TLS mutuel.

Le Server présente son certificat client (signé par la CA, « authentification client ») et vérifie le
certificat de l'Agent avec la même CA : ni l'un ni l'autre ne parle à un inconnu.
"""

from __future__ import annotations

import base64
import json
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
        self.ssl_context = context  # réutilisé pour la WebSocket de la console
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
            self._raise(resp)
        return resp.json()

    def _raise(self, resp: httpx.Response) -> None:
        """Relaie l'erreur de l'Agent avec son code et son statut HTTP."""
        try:
            err = resp.json()["error"]
            code, message = err["code"], err["message"]
        except (ValueError, KeyError, TypeError):
            code, message = "agent", f"erreur {resp.status_code} sur le nœud {self.name}"
        raise RemoteError(code, message, resp.status_code)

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

    # ---- échange de couches

    def sync_manifest(self, name: str, ref: str) -> dict:
        return self._call("GET", f"{self._vm(name)}/sync/manifest", params={"ref": ref})

    def sync_have(self, name: str, ids: list[str]) -> list[str]:
        return self._call("POST", f"{self._vm(name)}/sync/have", json={"ids": ids})["ids"]

    def download_object(self, name: str, commit_id: str, dest: Path) -> None:
        try:
            with self._client.stream("GET", f"{self._vm(name)}/sync/objects/{commit_id}", timeout=None) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    self._raise(resp)
                with open(dest, "wb") as fh:
                    for chunk in resp.iter_bytes(1 << 20):
                        fh.write(chunk)
        except httpx.HTTPError as exc:
            raise NodeUnavailableError(f"transfert interrompu depuis {self.name}") from exc

    def upload_commit(self, name: str, commit: dict, src: Path, author: str) -> dict:
        headers = {"x-vmhub-commit": base64.b64encode(json.dumps(commit).encode()).decode(), "x-vmhub-author": author}
        try:
            with open(src, "rb") as fh:
                resp = self._client.put(
                    f"{self._vm(name)}/sync/objects/{commit['id']}", content=fh, headers=headers, timeout=None
                )
        except httpx.HTTPError as exc:
            raise NodeUnavailableError(f"transfert interrompu vers {self.name}") from exc
        if resp.status_code >= 400:
            self._raise(resp)
        return resp.json()

    def sync_finish(
        self, name: str, branch: str, tip: str, author: str, force: bool = False, definition: str | None = None
    ) -> dict:
        return self._call(
            "POST",
            f"{self._vm(name)}/sync/finish",
            json={"branch": branch, "tip": tip, "author": author, "force": force, "definition": definition},
        )

    def fork(self, name: str, new_name: str, rev: str, author: str) -> dict:
        return self._call("POST", f"{self._vm(name)}/fork", json={"name": new_name, "rev": rev, "author": author})

    def simulate_write(self, name: str, author: str) -> dict:
        return self._call("POST", f"{self._vm(name)}/simulate-write", json={"author": author})

    def console_url(self, name: str) -> str:
        return f"wss://{self.address}/agent/v1{self._vm(name)}/console"

    def stats(self) -> dict:
        return self._call("GET", "/stats", timeout=15)

    # ---- modèles, création et suppression de VM

    def list_templates(self) -> list[dict]:
        return self._call("GET", "/templates")["templates"]

    def create_vm(self, name: str, template: str, author: str, **options) -> dict:
        # copie du modèle + configuration du disque : jusqu'à quelques minutes sur un nœud imbriqué
        body = {"name": name, "template": template, "author": author, **options}
        return self._call("POST", "/vms", json=body, timeout=600)

    def delete_vm(self, name: str, author: str, force: bool = False) -> dict:
        return self._call("DELETE", self._vm(name), params={"author": author, "force": force}, timeout=120)

    def set_password(self, name: str, password_hash: str, author: str, user: str | None = None) -> dict:
        body = {"password_hash": password_hash, "author": author, "user": user}
        return self._call("POST", f"{self._vm(name)}/password", json=body, timeout=180)

    # ---- stockage et réseaux

    def list_networks(self) -> list[dict]:
        return self._call("GET", "/networks")["networks"]

    def create_network(self, name: str, mode: str, cidr: str) -> dict:
        return self._call("POST", "/networks", json={"name": name, "mode": mode, "cidr": cidr})

    def set_network_active(self, name: str, active: bool) -> dict:
        return self._call("POST", f"/networks/{quote(name, safe='')}/{'start' if active else 'stop'}")

    def delete_network(self, name: str) -> dict:
        return self._call("DELETE", f"/networks/{quote(name, safe='')}")

    def list_pools(self) -> list[dict]:
        return self._call("GET", "/pools")["pools"]

    def create_pool(self, name: str) -> dict:
        return self._call("POST", "/pools", json={"name": name})

    def list_volumes(self, pool: str) -> list[dict]:
        return self._call("GET", f"/pools/{quote(pool, safe='')}/volumes")["volumes"]
