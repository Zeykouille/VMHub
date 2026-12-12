"""Supervision : mesures d'un nœud (CPU, mémoire, disque, réseau) et de ses VM, lues par l'Agent.

Côté nœud, tout vient de `/proc` (Linux) ; côté VM, de libvirt. Le CPU est mesuré sur un court
intervalle (deux relevés), le même pour le nœud et pour ses VM. Sur une machine sans `/proc`
(développement sur macOS), les valeurs indisponibles valent `None`.
"""

from __future__ import annotations

import os
import platform
import shutil
import time
import xml.etree.ElementTree as ET
from pathlib import Path

SAMPLE_SECONDS = 0.3


def _cpu_times() -> tuple[int, int] | None:
    """(temps inactif, temps total) depuis le démarrage, en jiffies."""
    try:
        fields = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
    except (OSError, ValueError, IndexError):
        return None
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0)  # idle + iowait
    return idle, sum(fields[:8])


def _meminfo() -> tuple[int | None, int | None]:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            info[key] = int(value.split()[0]) * 1024
        return info["MemTotal"], info["MemTotal"] - info["MemAvailable"]
    except (OSError, ValueError, KeyError):
        return None, None


def _net_bytes() -> tuple[int | None, int | None]:
    """Octets reçus et envoyés par les interfaces physiques et WireGuard (hors boucle locale et ponts)."""
    try:
        rx = tx = 0
        for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
            name, data = line.split(":", 1)
            name = name.strip()
            if name == "lo" or name.startswith(("virbr", "vnet")):
                continue
            values = data.split()
            rx, tx = rx + int(values[0]), tx + int(values[8])
        return rx, tx
    except (OSError, ValueError, IndexError):
        return None, None


def _uptime() -> float | None:
    try:
        return float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


class _LibvirtVMs:  # pragma: no cover - testé sur node-01
    """Relevés des VM libvirt : deux appels à `sample()` encadrent l'intervalle de mesure du CPU."""

    def __init__(self):
        import libvirt  # type: ignore[import-not-found]

        libvirt.registerErrorHandler(lambda *_: None, None)
        self._lv = libvirt
        self._conn = libvirt.open(os.environ.get("VMHUB_LIBVIRT_URI", "qemu:///system"))
        self._doms = self._conn.listAllDomains(0)
        self._before = self._cpu()

    def _cpu(self) -> dict[str, int]:
        out = {}
        for d in self._doms:
            try:
                if d.isActive():
                    out[d.name()] = d.info()[4]
            except self._lv.libvirtError:
                pass
        return out

    def _ip_and_net(self, dom) -> tuple[str | None, int | None, int | None]:
        ip, rx, tx = None, None, None
        try:
            addrs = dom.interfaceAddresses(self._lv.VIR_DOMAIN_INTERFACE_ADDRESSES_SRC_LEASE)
            for iface in addrs.values():
                for a in iface.get("addrs") or []:
                    if a.get("type") == self._lv.VIR_IP_ADDR_TYPE_IPV4:
                        ip = ip or a.get("addr")
        except self._lv.libvirtError:
            pass
        try:
            for target in ET.fromstring(dom.XMLDesc(0)).findall("./devices/interface/target"):
                stats = dom.interfaceStats(target.get("dev"))
                rx, tx = (rx or 0) + stats[0], (tx or 0) + stats[4]
        except (self._lv.libvirtError, TypeError):
            pass
        return ip, rx, tx

    def collect(self, elapsed_ns: int) -> list[dict]:
        after = self._cpu()
        out = []
        for d in self._doms:
            try:
                state, max_kib, _, vcpus, _ = d.info()
                running = bool(d.isActive())
                cpu = None
                if running and d.name() in self._before and d.name() in after and elapsed_ns:
                    cpu = round(100 * (after[d.name()] - self._before[d.name()]) / (elapsed_ns * vcpus), 1)
                ip, rx, tx = self._ip_and_net(d) if running else (None, None, None)
                out.append(
                    {
                        "name": d.name(),
                        "running": running,
                        "vcpus": vcpus,
                        "memory": max_kib * 1024,
                        "cpu_percent": max(0.0, min(100.0, cpu)) if cpu is not None else None,
                        "ip": ip,
                        "net_rx": rx,
                        "net_tx": tx,
                    }
                )
            except self._lv.libvirtError:
                continue
        self._conn.close()
        return sorted(out, key=lambda v: v["name"])


def collect(data_dir: Path, hypervisor: str, versioned: list[str]) -> dict:
    """Mesures du nœud et de ses VM. `versioned` : noms des VM versionnées par VMHub."""
    vms_probe = _LibvirtVMs() if hypervisor == "libvirt" else None
    t0, c0 = time.monotonic_ns(), _cpu_times()
    time.sleep(SAMPLE_SECONDS)
    t1, c1 = time.monotonic_ns(), _cpu_times()
    cpu = None
    if c0 and c1 and c1[1] > c0[1]:
        cpu = round(100 * (1 - (c1[0] - c0[0]) / (c1[1] - c0[1])), 1)
    mem_total, mem_used = _meminfo()
    disk = shutil.disk_usage(data_dir if Path(data_dir).exists() else "/")
    rx, tx = _net_bytes()
    load = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
    vms = vms_probe.collect(t1 - t0) if vms_probe else []
    for v in vms:
        v["versioned"] = v["name"] in versioned
    return {
        "time": time.time(),
        "hostname": platform.node(),
        "kernel": platform.release(),
        "cores": os.cpu_count(),
        "cpu_percent": cpu,
        "load1": round(load, 2) if load is not None else None,
        "memory_total": mem_total,
        "memory_used": mem_used,
        "disk_total": disk.total,
        "disk_used": disk.used,
        "net_rx": rx,
        "net_tx": tx,
        "uptime": _uptime(),
        "vms": vms,
    }
