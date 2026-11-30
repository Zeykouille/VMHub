"""VMHub Agent : service installé sur chaque hyperviseur (node-01, node-02...).

Il reçoit les ordres du Server à travers le tunnel WireGuard (mTLS) et les exécute
avec la bibliothèque vmhub (libvirt, qemu-img, dépôts .vmgit/).
Implémentation : issues #41 (service et API Agent) et #42 (enrôlement et mTLS).
"""

import sys


def main() -> None:
    print("vmhub-agent : pas encore implémenté (issues #41 et #42).", file=sys.stderr)
    sys.exit(3)
