"""Réseaux et pools avec un vrai libvirt (job CI « libvirt », ou sur un nœud : VMHUB_TEST_LIBVIRT=1, en root)."""

import os
import uuid

import pytest

from vmhub.errors import OperationRefusedError

pytestmark = pytest.mark.skipif(os.environ.get("VMHUB_TEST_LIBVIRT") != "1", reason="nécessite libvirt (job CI dédié)")


@pytest.fixture
def lv(tmp_path, monkeypatch):
    monkeypatch.setenv("VMHUB_POOLS_DIR", str(tmp_path / "pools"))
    from vmhub.resources import LibvirtResources

    res = LibvirtResources()
    created: list[tuple[str, str]] = []
    yield res, created
    for kind, name in created:  # nettoyage, même si le test échoue
        try:
            obj = res._conn.networkLookupByName(name) if kind == "net" else res._conn.storagePoolLookupByName(name)
            if obj.isActive():
                obj.destroy()
            obj.undefine()
        except Exception:
            pass


def test_reseau_isole_reel(lv):
    res, created = lv
    name = "vmhub-t-" + uuid.uuid4().hex[:6]
    created.append(("net", name))
    net = res.create_network(name, "isole", "10.251.7.0/24")
    assert net["mode"] == "isolé" and net["active"] and net["autostart"]
    assert net["cidr"] == "10.251.7.0/24" and net["gateway"] == "10.251.7.1" and net["bridge"]
    assert name in [n["name"] for n in res.list_networks()]
    # IP attribuée selon la MAC (forks : même machine-id, MAC différente)
    assert "dhcp-ignore-clid" in res._conn.networkLookupByName(name).XMLDesc(0)
    with pytest.raises(OperationRefusedError, match="chevauche"):
        res.create_network(name + "b", "nat", "10.251.7.128/25")
    assert res.set_network_active(name, False)["active"] is False
    assert res.set_network_active(name, True)["active"] is True


def test_pool_dossier_reel(lv, tmp_path):
    res, created = lv
    name = "vmhub-t-" + uuid.uuid4().hex[:6]
    created.append(("pool", name))
    pool = res.create_pool(name)
    assert pool["type"] == "dossier" and pool["active"] and pool["path"] == str(tmp_path / "pools" / name)
    assert (tmp_path / "pools" / name).is_dir() and pool["volumes"] == 0 and pool["capacity"] > 0
    # un volume créé dans le dossier apparaît après rafraîchissement
    (tmp_path / "pools" / name / "disque.qcow2").write_bytes(b"\0" * 4096)
    assert [v["name"] for v in res.list_volumes(name)] == ["disque.qcow2"]
