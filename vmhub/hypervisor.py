"""Accès à l'hyperviseur : savoir si une VM tourne, quel disque elle utilise, et le changer.

Deux implémentations :
- `LibvirtHypervisor` : la vraie, pour les nœuds KVM (node-01, node-02) ;
- `SimulatedHypervisor` : un état enregistré dans le dépôt, pour développer et tester
  sans KVM (par exemple sur macOS). Les disques, eux, sont de vrais fichiers qcow2.
"""

from __future__ import annotations

import json
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Protocol

from .errors import OperationRefusedError, VMHubError


class HypervisorError(VMHubError):
    code = "hypervisor"


class Hypervisor(Protocol):
    name: str

    def exists(self, vm: str) -> bool: ...
    def is_running(self, vm: str) -> bool: ...
    def get_disk(self, vm: str) -> Path: ...
    def set_disk(self, vm: str, disk: Path) -> None: ...
    def start(self, vm: str) -> None: ...
    def stop(self, vm: str, force: bool = False) -> None: ...
    def snapshot_external(self, vm: str, new_disk: Path) -> None: ...
    def export_definition(self, vm: str) -> str | None: ...
    def import_definition(self, vm: str, definition: str | None, disk: Path, keep_mac: bool = False) -> None: ...


class SimulatedHypervisor:
    """Hyperviseur simulé : l'état des VM est un fichier JSON."""

    name = "simulation"

    def __init__(self, state_file: Path):
        self.state_file = Path(state_file)

    def _load(self) -> dict:
        if self.state_file.is_file():
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        return {}

    def _save(self, state: dict) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def define(self, vm: str, disk: Path, running: bool = False) -> None:
        state = self._load()
        state[vm] = {"disk": str(Path(disk).resolve()), "running": running}
        self._save(state)

    def _vm(self, vm: str) -> dict:
        state = self._load()
        if vm not in state:
            raise HypervisorError(f"VM inconnue de l'hyperviseur simulé : « {vm} »")
        return state[vm]

    def exists(self, vm: str) -> bool:
        return vm in self._load()

    def is_running(self, vm: str) -> bool:
        return bool(self._vm(vm)["running"])

    def set_running(self, vm: str, running: bool) -> None:
        state = self._load()
        self._vm(vm)
        state[vm]["running"] = running
        self._save(state)

    def start(self, vm: str) -> None:
        if self.is_running(vm):
            raise OperationRefusedError(f"la VM « {vm} » est déjà en marche")
        self.set_running(vm, True)

    def stop(self, vm: str, force: bool = False) -> None:
        if not self.is_running(vm):
            raise OperationRefusedError(f"la VM « {vm} » est déjà arrêtée")
        self.set_running(vm, False)

    def snapshot_external(self, vm: str, new_disk: Path) -> None:
        """Comme QEMU : la VM continue sur un nouveau disque posé sur l'actuel, qui devient figé."""
        if not self.is_running(vm):
            raise OperationRefusedError(f"la VM « {vm} » est arrêtée : faites un commit normal")
        from . import disks

        disks.create_overlay(new_disk, self.get_disk(vm))
        self.set_disk(vm, new_disk)

    def export_definition(self, vm: str) -> str | None:
        return None

    def import_definition(self, vm: str, definition: str | None, disk: Path, keep_mac: bool = False) -> None:
        """Déclare une VM reçue (push / pull) ou copiée (fork), arrêtée, sur `disk`."""
        if self.exists(vm):
            raise OperationRefusedError(f"une VM « {vm} » existe déjà sur ce nœud")
        self.define(vm, disk)

    def undefine(self, vm: str) -> None:
        state = self._load()
        self._vm(vm)
        del state[vm]
        self._save(state)

    def get_disk(self, vm: str) -> Path:
        return Path(self._vm(vm)["disk"])

    def set_disk(self, vm: str, disk: Path) -> None:
        state = self._load()
        self._vm(vm)
        state[vm]["disk"] = str(Path(disk).resolve())
        self._save(state)


class LibvirtHypervisor:
    """Hyperviseur réel, via libvirt (paquet système python3-libvirt)."""

    name = "libvirt"

    def __init__(self, uri: str | None = None):
        uri = uri or os.environ.get("VMHUB_LIBVIRT_URI", "qemu:///system")
        try:
            import libvirt  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - dépend du système
            raise HypervisorError("libvirt-python est introuvable : installez le paquet python3-libvirt.") from exc
        self._libvirt = libvirt
        # libvirt affiche lui-même chaque erreur sur la sortie d'erreur ; on les traduit nous-mêmes
        libvirt.registerErrorHandler(lambda *_: None, None)
        try:
            self._conn = libvirt.open(uri)
        except libvirt.libvirtError as exc:  # pragma: no cover
            raise HypervisorError(f"connexion à libvirt impossible ({uri}) : {exc}") from exc

    def _domain(self, vm: str):  # pragma: no cover - testé sur node-01
        try:
            return self._conn.lookupByName(vm)
        except self._libvirt.libvirtError as exc:
            raise HypervisorError(f"VM inconnue de libvirt : « {vm} »") from exc

    def define_xml(self, xml: str) -> None:  # pragma: no cover - testé sur node-01
        """Déclare une nouvelle VM (création depuis un modèle)."""
        try:
            self._conn.defineXML(xml)
        except self._libvirt.libvirtError as exc:
            raise HypervisorError(f"définition de la VM refusée par libvirt : {exc.get_error_message()}") from exc

    def vnc_port(self, vm: str) -> int:  # pragma: no cover - testé sur node-01
        """Port de l'écran VNC de la VM en marche (VNC n'écoute que sur 127.0.0.1 du nœud)."""
        dom = self._domain(vm)
        if not dom.isActive():
            raise OperationRefusedError(f"la VM « {vm} » est arrêtée : démarrez-la pour ouvrir sa console")
        for graphics in ET.fromstring(dom.XMLDesc(0)).findall("./devices/graphics"):
            port = graphics.get("port")
            if graphics.get("type") == "vnc" and port and port != "-1":
                return int(port)
        raise OperationRefusedError(f"la VM « {vm} » n'a pas d'écran VNC")

    def undefine(self, vm: str) -> None:  # pragma: no cover - testé sur node-01
        """Retire la VM de libvirt (ses disques sont supprimés à part, avec le dépôt)."""
        dom = self._domain(vm)
        lv = self._libvirt
        flags = getattr(lv, "VIR_DOMAIN_UNDEFINE_NVRAM", 0) | getattr(lv, "VIR_DOMAIN_UNDEFINE_SNAPSHOTS_METADATA", 0)
        try:
            dom.undefineFlags(flags)
        except lv.libvirtError as exc:
            raise HypervisorError(f"suppression refusée par libvirt : {exc.get_error_message()}") from exc

    def exists(self, vm: str) -> bool:  # pragma: no cover
        try:
            self._conn.lookupByName(vm)
            return True
        except self._libvirt.libvirtError:
            return False

    def is_running(self, vm: str) -> bool:  # pragma: no cover
        return bool(self._domain(vm).isActive())

    def _first_disk(self, root: ET.Element) -> ET.Element:  # pragma: no cover
        return _first_disk(root)

    def get_disk(self, vm: str) -> Path:  # pragma: no cover
        root = ET.fromstring(self._domain(vm).XMLDesc(self._libvirt.VIR_DOMAIN_XML_INACTIVE))
        source = self._first_disk(root).find("source")
        return Path(source.get("file"))

    def set_disk(self, vm: str, disk: Path) -> None:  # pragma: no cover
        dom = self._domain(vm)
        if dom.isActive():
            raise HypervisorError("la VM doit être arrêtée pour changer de disque")
        root = ET.fromstring(dom.XMLDesc(self._libvirt.VIR_DOMAIN_XML_INACTIVE))
        node = self._first_disk(root)
        node.find("source").set("file", str(Path(disk).resolve()))
        driver = node.find("driver")
        if driver is not None:
            driver.set("type", "qcow2")
        backing = node.find("backingStore")
        if backing is not None:  # libvirt redécouvre la chaîne lui-même
            node.remove(backing)
        self._conn.defineXML(ET.tostring(root, encoding="unicode"))

    def start(self, vm: str) -> None:  # pragma: no cover - testé dans le job CI « libvirt »
        dom = self._domain(vm)
        if dom.isActive():
            raise OperationRefusedError(f"la VM « {vm} » est déjà en marche")
        try:
            dom.create()
        except self._libvirt.libvirtError as exc:
            raise HypervisorError(f"démarrage impossible : {exc.get_error_message()}") from exc

    def stop(self, vm: str, force: bool = False, timeout: float = 60) -> None:  # pragma: no cover
        """Arrêt propre (ACPI) ; avec force, coupure immédiate comme un débranchement."""
        dom = self._domain(vm)
        if not dom.isActive():
            raise OperationRefusedError(f"la VM « {vm} » est déjà arrêtée")
        try:
            if force:
                dom.destroy()
                return
            dom.shutdown()
        except self._libvirt.libvirtError as exc:
            raise HypervisorError(f"arrêt impossible : {exc.get_error_message()}") from exc
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not dom.isActive():
                return
            time.sleep(1)
        raise HypervisorError(f"la VM « {vm} » ne s'est pas arrêtée en {int(timeout)} s : utilisez l'arrêt forcé")

    def snapshot_external(self, vm: str, new_disk: Path) -> None:  # pragma: no cover - job CI « libvirt »
        """Snapshot externe à chaud du premier disque : la VM écrit désormais dans `new_disk`."""
        lv = self._libvirt
        dom = self._domain(vm)
        if not dom.isActive():
            raise OperationRefusedError(f"la VM « {vm} » est arrêtée : faites un commit normal")
        root = ET.fromstring(dom.XMLDesc(0))
        targets = [
            d.find("target").get("dev")
            for d in root.findall("./devices/disk")
            if d.get("device", "disk") == "disk" and d.find("source") is not None
        ]
        first, others = targets[0], targets[1:]
        current = self._first_disk(root).find("source").get("file")
        # Le nouveau disque est créé ici, par l'utilisateur de l'Agent et lisible par lui (0644), puis
        # réutilisé par libvirt (REUSE_EXT). Créé par libvirt, il serait en 0600 au nom de libvirt-qemu :
        # l'Agent, qui ne tourne pas en root, ne pourrait plus le lire (état de la VM, diff, push).
        # « -u » : le disque actuel, ouvert en écriture par QEMU, n'est pas relu (taille donnée).
        size = dom.blockInfo(first)[0]
        from .disks import _qemu_img

        _qemu_img("create", "-q", "-f", "qcow2", "-u", "-b", current, "-F", "qcow2", str(new_disk), str(size))
        Path(new_disk).chmod(0o644)
        disks_xml = f"<disk name='{first}' snapshot='external'><driver type='qcow2'/><source file='{new_disk}'/></disk>"
        disks_xml += "".join(f"<disk name='{t}' snapshot='no'/>" for t in others)
        xml = f"<domainsnapshot><disks>{disks_xml}</disks></domainsnapshot>"
        base = (
            lv.VIR_DOMAIN_SNAPSHOT_CREATE_DISK_ONLY
            | lv.VIR_DOMAIN_SNAPSHOT_CREATE_ATOMIC
            | lv.VIR_DOMAIN_SNAPSHOT_CREATE_NO_METADATA
            | lv.VIR_DOMAIN_SNAPSHOT_CREATE_REUSE_EXT
        )
        try:
            # avec l'agent invité, le système de fichiers est figé pendant le snapshot (cohérence)
            dom.snapshotCreateXML(xml, base | lv.VIR_DOMAIN_SNAPSHOT_CREATE_QUIESCE)
        except lv.libvirtError:
            try:
                dom.snapshotCreateXML(xml, base)
            except lv.libvirtError as exc:
                Path(new_disk).unlink(missing_ok=True)
                raise HypervisorError(f"snapshot à chaud impossible : {exc.get_error_message()}") from exc
        # La définition persistante doit pointer sur le nouveau disque (prochain démarrage), sans copie de
        # la chaîne : libvirt y inscrit la chaîne du moment (<backingStore>), qui ne correspond plus aux
        # en-têtes dès que les disques sont remis en forme (objets figés) ; au démarrage suivant, QEMU
        # se voyait alors refuser l'accès au disque de base (profil AppArmor bâti sur cette copie).
        inactive = ET.fromstring(dom.XMLDesc(lv.VIR_DOMAIN_XML_INACTIVE))
        node = self._first_disk(inactive)
        backing = node.find("backingStore")
        if Path(node.find("source").get("file")) != Path(new_disk) or backing is not None:
            node.find("source").set("file", str(new_disk))
            if backing is not None:
                node.remove(backing)
            self._conn.defineXML(ET.tostring(inactive, encoding="unicode"))

    def export_definition(self, vm: str) -> str | None:  # pragma: no cover - job CI « libvirt »
        return self._domain(vm).XMLDesc(self._libvirt.VIR_DOMAIN_XML_INACTIVE)

    def _used_macs(self) -> set[str]:  # pragma: no cover
        macs: set[str] = set()
        for dom in self._conn.listAllDomains():
            for mac in ET.fromstring(dom.XMLDesc(self._libvirt.VIR_DOMAIN_XML_INACTIVE)).findall(
                "./devices/interface/mac"
            ):
                macs.add((mac.get("address") or "").lower())
        return macs

    def import_definition(  # pragma: no cover
        self, vm: str, definition: str | None, disk: Path, keep_mac: bool = False
    ) -> None:
        """Crée la VM à partir de la définition d'une autre (voir `prepare_definition`)."""
        if self.exists(vm):
            raise OperationRefusedError(f"une VM « {vm} » existe déjà sur ce nœud")
        used = self._used_macs() if keep_mac else set()
        self._conn.defineXML(prepare_definition(definition, vm, disk, keep_mac=keep_mac, used_macs=used))


def prepare_definition(
    definition: str | None, vm: str, disk: Path, keep_mac: bool = False, used_macs: set[str] | None = None
) -> str:
    """Adapte la définition libvirt d'une VM à sa nouvelle place : nom, disque, UUID renouvelé.

    Adresses MAC : un push / pull est une migration (la VM quitte un nœud pour un autre, qui a son
    propre réseau) : on garde la MAC, sinon l'invité, dont la configuration réseau (netplan écrit
    par cloud-init) est liée à l'ancienne MAC, n'a plus de réseau (#63). Un fork crée une seconde VM
    sur le même nœud : la MAC est renouvelée pour éviter un doublon. Une MAC déjà prise sur le nœud
    (`used_macs`) est toujours renouvelée.
    """
    root = ET.fromstring(definition if definition is not None else MINIMAL_DOMAIN)
    root.find("name").text = vm
    node = root.find("uuid")
    if node is not None:
        root.remove(node)
    used = {m.lower() for m in used_macs or ()}
    for iface in root.findall("./devices/interface"):
        mac = iface.find("mac")
        if mac is None:
            continue
        if not keep_mac or (mac.get("address") or "").lower() in used:
            iface.remove(mac)  # libvirt en génère une nouvelle
    node = _first_disk(root)
    node.find("source").set("file", str(Path(disk).resolve()))
    driver = node.find("driver")
    if driver is not None:
        driver.set("type", "qcow2")
    backing = node.find("backingStore")
    if backing is not None:
        node.remove(backing)
    return ET.tostring(root, encoding="unicode")


def _first_disk(root: ET.Element) -> ET.Element:
    for disk in root.findall("./devices/disk"):
        if disk.get("device", "disk") == "disk" and disk.find("source") is not None:
            return disk
    raise HypervisorError("aucun disque trouvé dans la définition de la VM")


MINIMAL_DOMAIN = """<domain type='kvm'><name>vm</name><memory unit='MiB'>1024</memory><vcpu>1</vcpu>
<os><type arch='x86_64'>hvm</type></os><devices>
<disk type='file' device='disk'><driver name='qemu' type='qcow2'/><source file='/dev/null'/>
<target dev='vda' bus='virtio'/></disk>
<graphics type='vnc' listen='127.0.0.1' autoport='yes'/></devices></domain>"""


def open_hypervisor(kind: str, repo_git_dir: Path) -> Hypervisor:
    if kind == "simulation":
        return SimulatedHypervisor(repo_git_dir / "simulation.json")
    if kind == "libvirt":
        return LibvirtHypervisor()
    raise HypervisorError(f"hyperviseur inconnu : « {kind} » (attendu : libvirt ou simulation)")
