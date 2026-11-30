#!/usr/bin/env bash
# Crée une VM de démonstration versionnée (hyperviseur simulé, vrais disques qcow2) pour VMHub Server.
#
#   deploy/demo-repo.sh <dossier des dépôts> [nom de la VM]
#
# Sur le serveur Oracle : sudo -u vmhub deploy/demo-repo.sh /var/lib/vmhub/repos
# Nécessite qemu-img et qemu-io (paquet qemu-utils) et la commande vmgit.
set -euo pipefail

REPOS="${1:?usage : demo-repo.sh <dossier des dépôts> [nom de la VM]}"
VM="${2:-vmhub-demo}"
VMGIT="${VMGIT:-vmgit}"
export VMHUB_AUTHOR="${VMHUB_AUTHOR:-demo}"

if [ -e "$REPOS/$VM/.vmgit" ]; then
  echo "La VM de démonstration « $VM » existe déjà dans $REPOS : rien à faire."
  exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$REPOS"
qemu-img create -q -f qcow2 "$TMP/$VM.qcow2" 1G

write() { qemu-io -c "write -P $1 $2 1M" "$REPOS/$VM/.vmgit/worktree/$3.qcow2" >/dev/null; }

"$VMGIT" init "$VM" "$REPOS/$VM" --hypervisor simulation --disk "$TMP/$VM.qcow2"
cd "$REPOS/$VM"
"$VMGIT" tag v1
write 0x11 0M main;   VMHUB_AUTHOR=alice "$VMGIT" commit -m "Installation de nginx"
"$VMGIT" tag nginx-installe
write 0x22 8M main;   VMHUB_AUTHOR=alice "$VMGIT" commit -m "Configuration du site"
"$VMGIT" branch test-maj nginx-installe
"$VMGIT" checkout test-maj
write 0x33 16M test-maj; VMHUB_AUTHOR=bob "$VMGIT" commit -m "Test d'une mise à jour risquée"
write 0x44 24M test-maj; VMHUB_AUTHOR=bob "$VMGIT" commit -m "Configuration cassée"
"$VMGIT" checkout main
"$VMGIT" fsck
echo "VM de démonstration « $VM » prête dans $REPOS/$VM"
