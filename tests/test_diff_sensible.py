"""Fichiers sensibles : le diff dit qu'ils ont changé, sans jamais montrer leur contenu."""

import pytest

from vmhub.diffing import is_sensitive


@pytest.mark.parametrize(
    "path",
    [
        "/etc/shadow",
        "/etc/shadow-",
        "/etc/gshadow",
        "/etc/gshadow-",
        "/etc/security/opasswd",
        "/etc/ssl/private/site.key",
        "/etc/ssh/ssh_host_ed25519_key",
        "/etc/ssh/ssh_host_rsa_key",
        "/home/ubuntu/.ssh/id_ed25519",
        "/root/.ssh/id_rsa",
        "/var/lib/cloud/seed/nocloud/user-data",
        "/var/lib/cloud/instance/user-data.txt",
        "/var/lib/cloud/instances/demo-1/user-data.txt.i",
    ],
)
def test_fichier_sensible(path):
    assert is_sensitive(path)


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd",
        "/etc/group",
        "/etc/hostname",
        "/etc/ssh/ssh_host_ed25519_key.pub",
        "/home/ubuntu/.ssh/id_ed25519.pub",
        "/home/ubuntu/.ssh/authorized_keys",
        "/etc/nginx/nginx.conf",
        "/var/lib/cloud/seed/nocloud/meta-data",
    ],
)
def test_fichier_ordinaire(path):
    assert not is_sensitive(path)
