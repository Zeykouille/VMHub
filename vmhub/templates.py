"""Modèles de VM d'un nœud : images cloud officielles, téléchargées et vérifiées une fois pour toutes.

Les modèles sont dans `<dossier de l'Agent>/templates/` : `<nom>.qcow2` (l'image) et `<nom>.json`
(description). On les ajoute sur le nœud avec `vmhub-agent template-fetch <nom>` : l'empreinte
publiée par l'éditeur (SHA256SUMS / SHA512SUMS) est vérifiée avant toute utilisation.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path

from . import disks
from .errors import CorruptObjectError, RefNotFoundError, VMHubError

TEMPLATE_NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{0,40}$")

CATALOG = {
    "ubuntu-24.04": {
        "label": "Ubuntu Server 24.04 (minimal)",
        "url": "https://cloud-images.ubuntu.com/minimal/releases/noble/release/ubuntu-24.04-minimal-cloudimg-amd64.img",
        "sums": "https://cloud-images.ubuntu.com/minimal/releases/noble/release/SHA256SUMS",
        "algo": "sha256",
        "user": "ubuntu",
    },
    "debian-12": {
        "label": "Debian 12 (cloud)",
        "url": "https://cloud.debian.org/images/cloud/bookworm/latest/debian-12-genericcloud-amd64.qcow2",
        "sums": "https://cloud.debian.org/images/cloud/bookworm/latest/SHA512SUMS",
        "algo": "sha512",
        "user": "debian",
    },
    "debian-13": {
        "label": "Debian 13 (cloud)",
        "url": "https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2",
        "sums": "https://cloud.debian.org/images/cloud/trixie/latest/SHA512SUMS",
        "algo": "sha512",
        "user": "debian",
    },
}


def templates_dir(agent_dir: Path) -> Path:
    return Path(agent_dir) / "templates"


def list_templates(directory: Path) -> list[dict]:
    out = []
    for meta in sorted(Path(directory).glob("*.json")):
        image = meta.with_suffix(".qcow2")
        if not image.is_file():
            continue
        data = json.loads(meta.read_text(encoding="utf-8"))
        out.append(
            {
                "name": meta.stem,
                "label": data.get("label", meta.stem),
                "user": data.get("user"),
                "size": disks.info(image).virtual_size,
                "file_size": image.stat().st_size,
                "checksum": data.get("checksum"),
                "fetched": data.get("fetched"),
            }
        )
    return out


def template_meta(directory: Path, name: str) -> tuple[Path, dict]:
    """Image et description d'un modèle présent sur le nœud."""
    image, meta = Path(directory) / f"{name}.qcow2", Path(directory) / f"{name}.json"
    if not TEMPLATE_NAME.match(name or "") or not image.is_file() or not meta.is_file():
        raise RefNotFoundError(f"modèle absent de ce nœud : « {name} » (vmhub-agent template-fetch {name})")
    return image, json.loads(meta.read_text(encoding="utf-8"))


def _download(url: str, dest: Path, algo: str) -> str:
    digest = hashlib.new(algo)
    req = urllib.request.Request(url, headers={"User-Agent": "vmhub-agent"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as fh:
        while chunk := resp.read(1 << 20):
            digest.update(chunk)
            fh.write(chunk)
    return digest.hexdigest()


def expected_checksum(sums_text: str, filename: str) -> str:
    for line in sums_text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename:
            return parts[0].lower()
    raise CorruptObjectError(f"empreinte de {filename} introuvable dans la liste publiée")


def fetch_template(directory: Path, name: str, log=print) -> dict:
    """Télécharge l'image officielle, vérifie son empreinte, la convertit en qcow2 dans `directory`."""
    if name not in CATALOG:
        raise RefNotFoundError(f"modèle inconnu : « {name} » (disponibles : {', '.join(CATALOG)})")
    entry = CATALOG[name]
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    filename = entry["url"].rsplit("/", 1)[1]
    with urllib.request.urlopen(urllib.request.Request(entry["sums"], headers={"User-Agent": "vmhub-agent"})) as r:
        expected = expected_checksum(r.read().decode(), filename)
    part = directory / f"{name}.download"
    try:
        log(f"Téléchargement de {entry['url']}")
        actual = _download(entry["url"], part, entry["algo"])
        if actual != expected:
            raise CorruptObjectError(
                f"empreinte {entry['algo']} différente de celle publiée : image rejetée ({filename})"
            )
        log(f"Empreinte {entry['algo']} vérifiée")
        image = directory / f"{name}.qcow2"
        tmp = directory / f"{name}.qcow2.part"
        disks.copy_standalone(part, tmp)
        tmp.replace(image)
    except VMHubError:
        raise
    except OSError as exc:
        raise VMHubError(f"téléchargement du modèle « {name} » impossible : {exc}") from exc
    finally:
        part.unlink(missing_ok=True)
        (directory / f"{name}.qcow2.part").unlink(missing_ok=True)
    meta = {
        "label": entry["label"],
        "source": entry["url"],
        "checksum": f"{entry['algo']}:{expected}",
        "user": entry["user"],
        "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (directory / f"{name}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta
