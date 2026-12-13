"""Création d'une VM depuis un modèle, et suppression d'une VM.

Création, en une opération :
1. copie du modèle en disque autonome, agrandi à la taille demandée ;
2. configuration cloud-init écrite **dans le disque** (`/var/lib/cloud/seed/nocloud/`, avec libguestfs) :
   nom de la machine, clés SSH, réseau en DHCP reconnu par le nom de l'interface et non par son
   adresse MAC (la VM garde son réseau après un push ou un fork) — pas de disque de configuration
   à garder branché ; mot de passe du compte par défaut s'il est donné (haché, pour la console) ;
3. définition de la VM dans libvirt (virtio, VNC local uniquement) ;
4. `vmgit init` : le disque devient le commit initial, la VM est versionnée dès sa création.

En cas d'échec à n'importe quelle étape, tout ce qui a été créé est retiré.

`set_vm_password` change ensuite le mot de passe d'un compte d'une VM existante (VM arrêtée) en
écrivant /etc/shadow dans son disque actif : la modification apparaît comme un changement non commité.
"""

from __future__ import annotations

import os
import re
import shutil
import time
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

from . import disks
from .errors import InvalidRefNameError, OperationRefusedError, RefNotFoundError, VMHubError
from .passwords import check_account, check_hash, login_account, set_shadow_password
from .templates import template_meta, templates_dir
from .versioned_vm import VersionedVM

LIMITS = {"vcpus": (1, 8), "memory_mb": (256, 16384), "disk_gb": (2, 200)}
SSH_KEY = re.compile(
    r"^(ssh-(ed25519|rsa)|ecdsa-sha2-nistp(256|384|521)|sk-[a-z0-9@.-]+) [A-Za-z0-9+/=]+( [^\n\r]{0,100})?$"
)

NETWORK_CONFIG = """version: 2
ethernets:
  tous:
    match:
      name: "en*"
    dhcp4: true
"""


class ProvisionError(VMHubError):
    code = "provision"


def check_limits(vcpus: int, memory_mb: int, disk_gb: int) -> None:
    for key, value in (("vcpus", vcpus), ("memory_mb", memory_mb), ("disk_gb", disk_gb)):
        low, high = LIMITS[key]
        if not low <= value <= high:
            label = {"vcpus": "vCPU", "memory_mb": "mémoire (Mo)", "disk_gb": "disque (Go)"}[key]
            raise InvalidRefNameError(f"{label} : {value} hors limites ({low} à {high})")


def authorized_keys(agent_dir: Path, extra: str | None) -> list[str]:
    """Clés SSH installées dans la VM : celles du nœud (`authorized_keys` de l'Agent) et celle donnée."""
    keys = []
    node_file = Path(agent_dir) / "authorized_keys"
    if node_file.is_file():
        keys += [k.strip() for k in node_file.read_text(encoding="utf-8").splitlines() if SSH_KEY.match(k.strip())]
    if extra and extra.strip():
        if not SSH_KEY.match(extra.strip()):
            raise InvalidRefNameError("clé SSH publique invalide (une seule ligne, par exemple « ssh-ed25519 AAAA… »)")
        keys.append(extra.strip())
    return list(dict.fromkeys(keys))


def seed_files(name: str, keys: list[str], user: str | None = None, password_hash: str | None = None) -> dict[str, str]:
    # ssh_pwauth reste à false : le mot de passe sert à la console, SSH reste réservé aux clés
    user_data = ["#cloud-config", f"hostname: {name}", "ssh_pwauth: false"]
    if keys:
        user_data.append("ssh_authorized_keys:")
        user_data += [f"  - {k}" for k in keys]
    if password_hash:
        check_hash(password_hash)
        check_account(user or "")
        user_data += [
            "chpasswd:",
            "  expire: false",
            "  users:",
            f"    - {{name: {user}, password: '{password_hash}', type: hash}}",
        ]
    return {
        "meta-data": f"instance-id: {name}-{uuid.uuid4().hex[:8]}\nlocal-hostname: {name}\n",
        "user-data": "\n".join(user_data) + "\n",
        "network-config": NETWORK_CONFIG,
    }


def _edit_disk(disk: Path, edit):  # pragma: no cover - testé sur node-01
    """Monte le système de la VM en écriture (libguestfs), applique `edit(g)` et démonte proprement."""
    try:
        import guestfs  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ProvisionError("libguestfs est introuvable : installez python3-guestfs") from exc
    # lancé avec « sudo -u vmhub », XDG_RUNTIME_DIR peut désigner un dossier où libguestfs ne peut pas écrire
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and not os.access(runtime, os.W_OK):
        os.environ.pop("XDG_RUNTIME_DIR")
    g = guestfs.GuestFS(python_return_dict=True)
    try:
        g.add_drive_opts(str(disk), format="qcow2", readonly=0)
        g.launch()
        roots = g.inspect_os()
        if not roots:
            raise ProvisionError("aucun système d'exploitation reconnu dans le disque")
        mounts = g.inspect_get_mountpoints(roots[0])
        for mountpoint in sorted(mounts, key=len):
            g.mount(mounts[mountpoint], mountpoint)
        result = edit(g)
        g.umount_all()
        g.shutdown()
        return result
    except RuntimeError as exc:
        raise ProvisionError(f"modification du disque impossible (libguestfs) : {exc}") from exc
    finally:
        g.close()


def inject_cloud_init(disk: Path, files: dict[str, str]) -> None:  # pragma: no cover - testé sur node-01
    """Écrit la configuration cloud-init NoCloud dans le système de fichiers du disque."""

    def edit(g):
        g.mkdir_p("/var/lib/cloud/seed/nocloud")
        for filename, content in files.items():
            g.write(f"/var/lib/cloud/seed/nocloud/{filename}", content.encode())

    _edit_disk(disk, edit)


def write_password(disk: Path, user: str | None, password_hash: str) -> str:  # pragma: no cover - node-01
    """Remplace le mot de passe du compte dans /etc/shadow du disque ; renvoie le nom du compte."""
    today = int(time.time() // 86400)

    def edit(g):
        account = login_account(g.cat("/etc/passwd"), user)
        g.write("/etc/shadow", set_shadow_password(g.cat("/etc/shadow"), account, password_hash, today).encode())
        return account

    return _edit_disk(disk, edit)


def domain_xml(name: str, vcpus: int, memory_mb: int, disk: Path, network: str) -> str:
    # pmu off : sans effet sur du matériel nu, indispensable sous Hyper-V (KVM imbriqué, voir INFRASTRUCTURE.md)
    return f"""<domain type='kvm'>
  <name>{escape(name)}</name>
  <memory unit='MiB'>{memory_mb}</memory>
  <vcpu>{vcpus}</vcpu>
  <os><type arch='x86_64'>hvm</type><boot dev='hd'/></os>
  <features><acpi/><apic/><pmu state='off'/></features>
  <cpu mode='host-passthrough'/>
  <devices>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2'/>
      <source file='{escape(str(disk))}'/>
      <target dev='vda' bus='virtio'/>
    </disk>
    <interface type='network'><source network='{escape(network)}'/><model type='virtio'/></interface>
    <serial type='pty'/>
    <console type='pty'/>
    <graphics type='vnc' autoport='yes' listen='127.0.0.1'/>
    <video><model type='virtio'/></video>
    <rng model='virtio'><backend model='random'>/dev/urandom</backend></rng>
  </devices>
</domain>"""


def create_vm(
    node,
    name: str,
    template: str,
    author: str,
    vcpus: int = 1,
    memory_mb: int = 1024,
    disk_gb: int = 10,
    network: str = "default",
    ssh_key: str | None = None,
    password_hash: str | None = None,
    start: bool = False,
) -> dict:
    from .hypervisor import LibvirtHypervisor
    from .nodes import check_vm_name

    check_vm_name(name)
    if name in node.vm_names():
        raise OperationRefusedError(f"une VM « {name} » existe déjà sur {node.name}")
    check_limits(vcpus, memory_mb, disk_gb)
    agent_dir = node.repos_dir.parent
    image, meta = template_meta(templates_dir(agent_dir), template)
    nets = {n["name"]: n for n in node.resources.list_networks()}
    if network not in nets:
        raise RefNotFoundError(f"réseau inconnu sur {node.name} : « {network} »")
    if not nets[network]["active"]:
        raise OperationRefusedError(f"le réseau « {network} » est arrêté sur {node.name} : démarrez-le d'abord")
    keys = authorized_keys(agent_dir, ssh_key)
    if password_hash:
        check_hash(password_hash)
        if not meta.get("user"):
            raise OperationRefusedError(f"le modèle « {template} » ne précise pas son compte : mot de passe impossible")

    hv = LibvirtHypervisor() if node.hypervisor == "libvirt" else None
    if hv is not None and hv.exists(name):
        raise OperationRefusedError(f"une VM « {name} » existe déjà dans libvirt sur {node.name}")
    disk = agent_dir / "tmp" / f"creation-{name}-{uuid.uuid4().hex[:8]}.qcow2"
    defined = False
    try:
        disks.copy_standalone(image, disk, disk_gb << 30)
        if hv is not None:
            inject_cloud_init(disk, seed_files(name, keys, meta.get("user"), password_hash))
            hv.define_xml(domain_xml(name, vcpus, memory_mb, disk, network))
            defined = True
        vmv, first = VersionedVM.init(node.repos_dir / name, name, author, hypervisor=node.hypervisor, disk=disk)
        if meta.get("user"):
            vmv.repo.set_account(meta["user"])  # affiché dans l'interface (connexion par la console)
    except BaseException:
        if defined:
            try:
                hv.undefine(name)
            except VMHubError:
                pass
        disk.unlink(missing_ok=True)
        try:  # vmgit init a déjà retiré .vmgit/ : il ne reste au plus qu'un dossier vide
            (node.repos_dir / name).rmdir()
        except OSError:
            pass
        raise
    vmv.audit.write(
        "creation",
        "ok",
        user=author,
        vm=name,
        template=template,
        vcpus=vcpus,
        memory_mb=memory_mb,
        disk_gb=disk_gb,
        network=network,
        ssh_keys=len(keys),
        password=bool(password_hash) or None,
    )
    if start:
        vmv.start(author)
    return {
        **node.summary(name),
        "commit": first.id,
        "template": template,
        "user": meta.get("user"),
        "ssh_keys": len(keys),
        "password": bool(password_hash),
    }


def set_vm_password(node, name: str, password_hash: str, author: str, user: str | None = None) -> dict:
    """Mot de passe d'un compte de la VM (console) : VM arrêtée, écrit dans son disque actif."""
    check_hash(password_hash)
    if user is not None:
        check_account(user)
    vmv = node.vm(name)
    if not hasattr(vmv.hv, "vnc_port"):
        raise OperationRefusedError("mot de passe modifiable uniquement sur les VM KVM (hyperviseur réel)")
    with vmv._audited("mot-de-passe", author) as extra:
        vmv._ensure_stopped("changement de mot de passe")
        vmv._normalize()
        extra["account"] = account = write_password(vmv.active_disk(), user, password_hash)
        vmv.repo.set_account(account)
    return {**node.summary(name), "account": account}


def delete_vm(node, name: str, author: str, force: bool = False) -> dict:
    """Retire la VM de l'hyperviseur et supprime son dépôt (tous ses disques)."""
    vmv = node.vm(name)
    if vmv.hv.exists(name) and vmv.hv.is_running(name):
        if not force:
            raise OperationRefusedError(f"la VM « {name} » est en marche : arrêtez-la d'abord (ou forcez, admin)")
        vmv.hv.stop(name, force=True)
    if vmv.hv.exists(name) and hasattr(vmv.hv, "undefine"):
        vmv.hv.undefine(name)
    shutil.rmtree(node.repos_dir / name)
    return {"deleted": name, "node": node.name}
