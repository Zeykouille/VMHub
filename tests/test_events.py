"""Mises à jour en direct (#21) : quels changements sont diffusés, et à qui."""

import asyncio
import shutil
import threading

import pytest
from fastapi.testclient import TestClient

from vmhub.server.api import EventBus, vm_event
from vmhub.server.app import create_app

ORIGIN = {"origin": "https://testserver"}


@pytest.mark.parametrize(
    ("method", "path", "status", "expected"),
    [
        ("POST", "/api/nodes/node-01/vms/web/commit", 200, ("node-01", "web", "commit")),
        ("POST", "/api/nodes/node-01/vms/web/checkout", 200, ("node-01", "web", "checkout")),
        ("DELETE", "/api/nodes/node-01/vms/web/branches/test", 200, ("node-01", "web", "branches/test")),
        ("POST", "/api/nodes/node-01/vms", 200, ("node-01", None, "create")),
        ("DELETE", "/api/nodes/node-01/vms/web", 200, ("node-01", "web", "delete")),
        ("POST", "/api/nodes/node-01/vms/web/commit", 409, None),  # refusé : rien n'a changé
        ("GET", "/api/nodes/node-01/vms/web", 200, None),  # lecture
        ("POST", "/api/networks", 200, None),  # pas une VM
    ],
)
def test_evenement_selon_la_requete(method, path, status, expected):
    event = vm_event(method, path, status, "alice")
    if expected is None:
        assert event is None
    else:
        assert (event["node"], event["vm"], event["action"]) == expected and event["user"] == "alice"


def test_bus_publie_depuis_un_thread():
    """Les routes tournent dans des threads : l'événement doit arriver dans la boucle de l'abonné."""
    bus = EventBus()

    async def main():
        sub = bus.subscribe()
        threading.Thread(target=bus.publish, args=({"vm": "web"},)).start()
        event = await asyncio.wait_for(sub[1].get(), timeout=5)
        bus.unsubscribe(sub)
        return event

    assert asyncio.run(main()) == {"vm": "web"}
    assert bus.count == 0


def test_bus_abonne_lent_garde_les_plus_recents():
    bus = EventBus()

    async def main():
        sub = bus.subscribe()
        for i in range(150):
            bus.publish({"i": i})
        await asyncio.sleep(0.05)
        q = sub[1]
        return [q.get_nowait()["i"] for _ in range(q.qsize())]

    got = asyncio.run(main())
    assert len(got) == 100 and got[-1] == 149


def test_flux_reserve_aux_sessions(tmp_path):
    from vmhub.server.app import Settings

    s = Settings(data_dir=tmp_path / "data", public_url="https://testserver", cookie_secure=True, node_name="srv-test")
    client = TestClient(create_app(s), base_url="https://testserver")
    assert client.get("/api/events").status_code == 401


@pytest.mark.skipif(not shutil.which("qemu-io"), reason="qemu-img et qemu-io sont nécessaires")
def test_api_publie_les_changements(tmp_path):
    from tests.test_api import client_as
    from vmhub import disks
    from vmhub.server.app import Settings
    from vmhub.versioned_vm import VersionedVM

    s = Settings(data_dir=tmp_path / "data", public_url="https://testserver", cookie_secure=True, node_name="srv-test")
    base = tmp_path / "base.qcow2"
    disks.create_base(base, "64M")
    VersionedVM.init(s.repos_dir / "demo", "demo", "init", hypervisor="simulation", disk=base)
    c = client_as(s, "dev", username="bob")
    published = []
    c.app.state.events.publish = published.append

    url = "/api/nodes/srv-test/vms/demo"
    assert c.post(f"{url}/commit", json={"message": "vide"}, headers=ORIGIN).status_code == 409
    assert c.post(f"{url}/simulate-write", headers=ORIGIN).status_code == 200
    assert c.post(f"{url}/commit", json={"message": "nginx"}, headers=ORIGIN).status_code == 200
    c.get(url)
    assert [(e["vm"], e["action"], e["user"]) for e in published] == [
        ("demo", "simulate-write", "bob"),
        ("demo", "commit", "bob"),
    ]
