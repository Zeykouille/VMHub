"""Stockage (pools et volumes) et réseaux virtuels d'un nœud : une version simple, à la Proxmox.

Deux implémentations, comme pour l'hyperviseur :
- `LibvirtResources` : la vraie, sur les nœuds KVM ;
- `SimulatedResources` : un état enregistré dans un fichier JSON, pour développer et tester sans libvirt.

Toutes les méthodes renvoient des dictionnaires prêts pour l'API. Les erreurs de libvirt sont
traduites en messages clairs (`VMHubError`).
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

from .errors import InvalidRefNameError, OperationRefusedError, RefNotFoundError, VMHubError

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MODES = {"nat": "NAT", "isole": "isolé"}
POOLS_DIR = "/var/lib/libvirt/pools"


# Adresse IP attribuée selon l'adresse MAC, et non selon l'identifiant DHCP de l'invité : un systemd
# récent le dérive de /etc/machine-id, identique dans une VM et ses forks, qui recevaient alors la même
# adresse (conflit). VMHub renouvelle la MAC d'un fork et la garde lors d'un push : l'IP suit la MAC.
DNSMASQ_NS = "http://libvirt.org/schemas/network/dnsmasq/1.0"
DHCP_BY_MAC = "<dnsmasq:options><dnsmasq:option value='dhcp-ignore-clid'/></dnsmasq:options>"


class ResourceError(VMHubError):
    code = "libvirt"


def check_name(kind: str, name: str) -> str:
    if not NAME.match(name or ""):
        raise InvalidRefNameError(f"nom de {kind} invalide : « {name} » (minuscules, chiffres, - et _, 32 caractères)")
    return name


def parse_subnet(cidr: str) -> ipaddress.IPv4Network:
    """Sous-réseau privé IPv4 d'un réseau virtuel, de /16 à /28 (la passerelle prend la première adresse)."""
    try:
        net = ipaddress.IPv4Network(cidr, strict=True)
    except ValueError as exc:
        raise InvalidRefNameError(f"sous-réseau invalide : « {cidr} » (exemple : 192.168.150.0/24)") from exc
    if not net.is_private or not 16 <= net.prefixlen <= 28:
        raise InvalidRefNameError("le sous-réseau doit être privé, de /16 à /28 (exemple : 192.168.150.0/24)")
    return net


def pools_dir() -> Path:
    return Path(os.environ.get("VMHUB_POOLS_DIR", POOLS_DIR))


def _refuse_delete(name: str, users: list[str]) -> None:
    if name == "default":
        raise OperationRefusedError("le réseau « default » est celui des VM par défaut : il ne peut pas être supprimé")
    if users:
        raise OperationRefusedError(
            f"le réseau « {name} » est utilisé par des VM ({', '.join(sorted(users))}) : "
            "supprimez-les ou changez leur réseau d'abord"
        )


def _overlap(cidr: str, networks: list[dict]) -> None:
    new = ipaddress.IPv4Network(cidr)
    for n in networks:
        if n.get("cidr") and ipaddress.IPv4Network(n["cidr"], strict=False).overlaps(new):
            raise OperationRefusedError(
                f"le sous-réseau {cidr} chevauche celui du réseau « {n['name']} » ({n['cidr']})"
            )


# ---------------------------------------------------------------------------------------------- simulé


class SimulatedResources:
    """État des pools et réseaux dans un fichier JSON ; un réseau « default » et un pool « default » au départ."""

    def __init__(self, state_file: Path):
        self.state_file = Path(state_file)

    def _load(self) -> dict:
        if self.state_file.is_file():
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        return {
            "networks": {"default": {"mode": "nat", "cidr": "192.168.122.0/24", "active": True}},
            "pools": {"default": {"path": "/var/lib/libvirt/images", "capacity": 50 << 30, "allocation": 6 << 30}},
        }

    def _save(self, state: dict) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def list_networks(self) -> list[dict]:
        out = []
        for name, n in sorted(self._load()["networks"].items()):
            net = ipaddress.IPv4Network(n["cidr"])
            hosts = list(net.hosts())
            out.append(
                {
                    "name": name,
                    "mode": MODES[n["mode"]],
                    "cidr": n["cidr"],
                    "gateway": str(hosts[0]),
                    "dhcp": [str(hosts[1]), str(hosts[-1])],
                    "bridge": None,
                    "active": n["active"],
                    "autostart": True,
                }
            )
        return out

    def create_network(self, name: str, mode: str, cidr: str) -> dict:
        check_name("réseau", name)
        if mode not in MODES:
            raise InvalidRefNameError("mode inconnu : nat ou isole")
        cidr = str(parse_subnet(cidr))
        state = self._load()
        if name in state["networks"]:
            raise OperationRefusedError(f"un réseau « {name} » existe déjà")
        _overlap(cidr, self.list_networks())
        state["networks"][name] = {"mode": mode, "cidr": cidr, "active": True}
        self._save(state)
        return next(n for n in self.list_networks() if n["name"] == name)

    def set_network_active(self, name: str, active: bool) -> dict:
        state = self._load()
        if name not in state["networks"]:
            raise RefNotFoundError(f"réseau inconnu : « {name} »")
        if state["networks"][name]["active"] == active:
            raise OperationRefusedError(f"le réseau « {name} » est déjà {'actif' if active else 'arrêté'}")
        state["networks"][name]["active"] = active
        self._save(state)
        return next(n for n in self.list_networks() if n["name"] == name)

    def delete_network(self, name: str, users: list[str] | None = None) -> dict:
        """Supprime le réseau (`users` : VM branchées dessus, qui empêchent la suppression)."""
        state = self._load()
        if name not in state["networks"]:
            raise RefNotFoundError(f"réseau inconnu : « {name} »")
        _refuse_delete(name, users or [])
        del state["networks"][name]
        self._save(state)
        return {"name": name, "deleted": True}

    def list_pools(self) -> list[dict]:
        out = []
        for name, p in sorted(self._load()["pools"].items()):
            out.append(
                {
                    "name": name,
                    "type": "dossier",
                    "path": p["path"],
                    "active": True,
                    "autostart": True,
                    "capacity": p["capacity"],
                    "allocation": p["allocation"],
                    "available": p["capacity"] - p["allocation"],
                    "volumes": len(p.get("volumes", [])),
                }
            )
        return out

    def create_pool(self, name: str) -> dict:
        check_name("pool", name)
        state = self._load()
        if name in state["pools"]:
            raise OperationRefusedError(f"un pool « {name} » existe déjà")
        state["pools"][name] = {"path": str(pools_dir() / name), "capacity": 50 << 30, "allocation": 0}
        self._save(state)
        return next(p for p in self.list_pools() if p["name"] == name)

    def list_volumes(self, pool: str) -> list[dict]:
        pools = self._load()["pools"]
        if pool not in pools:
            raise RefNotFoundError(f"pool inconnu : « {pool} »")
        return pools[pool].get("volumes", [])


# ---------------------------------------------------------------------------------------------- libvirt


class LibvirtResources:  # pragma: no cover - testé dans le job CI « libvirt » et sur node-01
    def __init__(self, uri: str | None = None):
        uri = uri or os.environ.get("VMHUB_LIBVIRT_URI", "qemu:///system")
        try:
            import libvirt  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ResourceError("libvirt-python est introuvable : installez le paquet python3-libvirt.") from exc
        self._lv = libvirt
        # libvirt affiche lui-même chaque erreur sur la sortie d'erreur ; on les traduit nous-mêmes
        libvirt.registerErrorHandler(lambda *_: None, None)
        try:
            self._conn = libvirt.open(uri)
        except libvirt.libvirtError as exc:
            raise ResourceError(f"connexion à libvirt impossible ({uri}) : {exc.get_error_message()}") from exc

    def _fail(self, what: str, exc) -> ResourceError:
        return ResourceError(f"{what} : {exc.get_error_message()}")

    # ---- réseaux

    def _network(self, name: str):
        try:
            return self._conn.networkLookupByName(name)
        except self._lv.libvirtError as exc:
            raise RefNotFoundError(f"réseau inconnu : « {name} »") from exc

    def _network_dict(self, net) -> dict:
        root = ET.fromstring(net.XMLDesc(0))
        fwd = root.find("forward")
        mode = fwd.get("mode", "nat") if fwd is not None else "isole"
        ip = root.find("ip")
        cidr = gateway = dhcp = None
        if ip is not None and ip.get("address"):
            gateway = ip.get("address")
            prefix = ip.get("prefix") or ipaddress.IPv4Network(f"0.0.0.0/{ip.get('netmask')}").prefixlen
            cidr = str(ipaddress.IPv4Interface(f"{gateway}/{prefix}").network)
            rng = ip.find("dhcp/range")
            if rng is not None:
                dhcp = [rng.get("start"), rng.get("end")]
        bridge = root.find("bridge")
        return {
            "name": net.name(),
            "mode": MODES.get(mode, mode),
            "cidr": cidr,
            "gateway": gateway,
            "dhcp": dhcp,
            "bridge": bridge.get("name") if bridge is not None else None,
            "active": bool(net.isActive()),
            "autostart": bool(net.autostart()),
        }

    def list_networks(self) -> list[dict]:
        try:
            nets = self._conn.listAllNetworks(0)
        except self._lv.libvirtError as exc:
            raise self._fail("liste des réseaux impossible", exc) from exc
        return sorted((self._network_dict(n) for n in nets), key=lambda n: n["name"])

    def create_network(self, name: str, mode: str, cidr: str) -> dict:
        check_name("réseau", name)
        if mode not in MODES:
            raise InvalidRefNameError("mode inconnu : nat ou isole")
        net = parse_subnet(cidr)
        existing = self.list_networks()
        if any(n["name"] == name for n in existing):
            raise OperationRefusedError(f"un réseau « {name} » existe déjà")
        _overlap(str(net), existing)
        hosts = list(net.hosts())
        forward = "<forward mode='nat'/>" if mode == "nat" else ""
        xml = (
            f"<network xmlns:dnsmasq='{DNSMASQ_NS}'><name>{escape(name)}</name>{forward}<bridge stp='on' delay='0'/>"
            f"<ip address='{hosts[0]}' prefix='{net.prefixlen}'>"
            f"<dhcp><range start='{hosts[1]}' end='{hosts[-1]}'/></dhcp></ip>{DHCP_BY_MAC}</network>"
        )
        try:
            obj = self._conn.networkDefineXML(xml)
        except self._lv.libvirtError as exc:
            raise self._fail(f"création du réseau « {name} » impossible", exc) from exc
        try:
            obj.create()
            obj.setAutostart(1)
        except self._lv.libvirtError as exc:
            try:
                obj.undefine()
            except self._lv.libvirtError:
                pass
            raise self._fail(f"démarrage du réseau « {name} » impossible", exc) from exc
        return self._network_dict(obj)

    def _users(self, name: str) -> list[str]:
        """VM en marche branchées sur ce réseau."""
        out = []
        for dom in self._conn.listAllDomains(self._lv.VIR_CONNECT_LIST_DOMAINS_ACTIVE):
            root = ET.fromstring(dom.XMLDesc(0))
            if any(s.get("network") == name for s in root.findall("./devices/interface/source")):
                out.append(dom.name())
        return out

    def _all_users(self, name: str) -> list[str]:
        """Toutes les VM (en marche ou non) dont une interface est branchée sur ce réseau."""
        out = []
        for dom in self._conn.listAllDomains(0):
            root = ET.fromstring(dom.XMLDesc(0))
            if any(s.get("network") == name for s in root.findall("./devices/interface/source")):
                out.append(dom.name())
        return out

    def delete_network(self, name: str, users: list[str] | None = None) -> dict:
        net = self._network(name)
        _refuse_delete(name, self._all_users(name))
        try:
            if net.isActive():
                net.destroy()
            net.undefine()
        except self._lv.libvirtError as exc:
            raise self._fail(f"suppression du réseau « {name} » impossible", exc) from exc
        return {"name": name, "deleted": True}

    def set_network_active(self, name: str, active: bool) -> dict:
        net = self._network(name)
        if bool(net.isActive()) == active:
            raise OperationRefusedError(f"le réseau « {name} » est déjà {'actif' if active else 'arrêté'}")
        if not active:
            users = self._users(name)
            if users:
                raise OperationRefusedError(
                    f"le réseau « {name} » est utilisé par des VM en marche ({', '.join(users)}) : arrêtez-les d'abord"
                )
        try:
            net.create() if active else net.destroy()
        except self._lv.libvirtError as exc:
            raise self._fail(f"{'démarrage' if active else 'arrêt'} du réseau « {name} » impossible", exc) from exc
        return self._network_dict(net)

    # ---- stockage

    def _pool(self, name: str):
        try:
            return self._conn.storagePoolLookupByName(name)
        except self._lv.libvirtError as exc:
            raise RefNotFoundError(f"pool inconnu : « {name} »") from exc

    def _pool_dict(self, pool) -> dict:
        root = ET.fromstring(pool.XMLDesc(0))
        active = bool(pool.isActive())
        if active:
            try:
                pool.refresh(0)
            except self._lv.libvirtError:
                pass
        _, capacity, allocation, available = pool.info()
        kind = root.get("type")
        path = root.find("target/path")
        return {
            "name": pool.name(),
            "type": "dossier" if kind == "dir" else kind,
            "path": path.text if path is not None else None,
            "active": active,
            "autostart": bool(pool.autostart()),
            "capacity": capacity,
            "allocation": allocation,
            "available": available,
            "volumes": pool.numOfVolumes() if active else None,
        }

    def list_pools(self) -> list[dict]:
        try:
            pools = self._conn.listAllStoragePools(0)
        except self._lv.libvirtError as exc:
            raise self._fail("liste des pools impossible", exc) from exc
        return sorted((self._pool_dict(p) for p in pools), key=lambda p: p["name"])

    def create_pool(self, name: str) -> dict:
        check_name("pool", name)
        if any(p["name"] == name for p in self.list_pools()):
            raise OperationRefusedError(f"un pool « {name} » existe déjà")
        path = pools_dir() / name
        xml = f"<pool type='dir'><name>{escape(name)}</name><target><path>{escape(str(path))}</path></target></pool>"
        try:
            pool = self._conn.storagePoolDefineXML(xml, 0)
        except self._lv.libvirtError as exc:
            raise self._fail(f"création du pool « {name} » impossible", exc) from exc
        try:
            pool.build(0)
            pool.create(0)
            pool.setAutostart(1)
        except self._lv.libvirtError as exc:
            try:
                pool.undefine()
            except self._lv.libvirtError:
                pass
            raise self._fail(f"création du dossier du pool « {name} » ({path}) impossible", exc) from exc
        return self._pool_dict(pool)

    def list_volumes(self, pool: str) -> list[dict]:
        obj = self._pool(pool)
        if not obj.isActive():
            raise OperationRefusedError(f"le pool « {pool} » est arrêté")
        try:
            obj.refresh(0)
            vols = obj.listAllVolumes(0)
        except self._lv.libvirtError as exc:
            raise self._fail(f"liste des volumes du pool « {pool} » impossible", exc) from exc
        out = []
        for v in vols:
            _, capacity, allocation = v.info()
            fmt = ET.fromstring(v.XMLDesc(0)).find("target/format")
            out.append(
                {
                    "name": v.name(),
                    "path": v.path(),
                    "format": fmt.get("type") if fmt is not None else None,
                    "capacity": capacity,
                    "allocation": allocation,
                }
            )
        return sorted(out, key=lambda v: v["name"])


def open_resources(kind: str, state_file: Path):
    """`kind` : « simulation » ou « libvirt » (le type d'hyperviseur du nœud)."""
    if kind == "simulation":
        return SimulatedResources(state_file)
    return LibvirtResources()
