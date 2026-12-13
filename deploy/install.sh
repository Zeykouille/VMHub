#!/usr/bin/env bash
# Installe ou met à jour VMHub en une commande (Ubuntu / Debian), sur un hyperviseur ou sur le serveur.
#
#   sudo deploy/install.sh agent  [--wheel FICHIER] [--server URL --token JETON --name node-01 --address IP:8443]
#   sudo deploy/install.sh server [--wheel FICHIER] [--url https://vmhub.example.org] [--node-name NOM]
#
# Sans --wheel, VMHub est installé depuis le dépôt qui contient ce script.
# Relancer le script met VMHub à jour : comptes, dépôts de VM, clés et configuration sont conservés.
set -euo pipefail

ROLE="${1:-}"; shift || true
WHEEL="" SERVER="" TOKEN="" NAME="" ADDRESS="" URL="" NODE_NAME="srv-local"
while [ $# -gt 0 ]; do
  case "$1" in
    --wheel) WHEEL="$2"; shift 2 ;;
    --server) SERVER="$2"; shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    --name) NAME="$2"; shift 2 ;;
    --address) ADDRESS="$2"; shift 2 ;;
    --url) URL="$2"; shift 2 ;;
    --node-name) NODE_NAME="$2"; shift 2 ;;
    *) echo "option inconnue : $1" >&2; exit 2 ;;
  esac
done

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31merreur :\033[0m %s\n' "$*" >&2; exit 1; }

[ "$ROLE" = "agent" ] || [ "$ROLE" = "server" ] || die "usage : sudo $0 agent|server [options] (voir l'en-tête du script)"
[ "$(id -u)" -eq 0 ] || die "à lancer avec sudo"
command -v apt-get >/dev/null || die "Ubuntu ou Debian requis"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="${WHEEL:-$(dirname "$HERE")}"
[ -n "$WHEEL" ] && { [ -f "$WHEEL" ] || die "paquet introuvable : $WHEEL"; SOURCE="$(cd "$(dirname "$WHEEL")" && pwd)/$(basename "$WHEEL")"; }
[ -z "$WHEEL" ] && { [ -f "$SOURCE/pyproject.toml" ] || die "lancez le script depuis le dépôt VMHub, ou donnez --wheel"; }

export DEBIAN_FRONTEND=noninteractive
VENV=/opt/vmhub/venv

# ------------------------------------------------------------------ paquets système
if [ "$ROLE" = "agent" ]; then
  [ -e /dev/kvm ] || die "/dev/kvm absent : activez la virtualisation (VT-x / AMD-V) dans le BIOS"
  say "Paquets : KVM, libvirt, qemu-utils, libguestfs"
  apt-get update -qq
  apt-get install -y -qq qemu-system qemu-utils libvirt-daemon-system python3-libvirt \
    libguestfs-tools python3-guestfs python3-venv >/dev/null
  systemctl enable --now libvirtd >/dev/null 2>&1 || systemctl enable --now virtqemud >/dev/null 2>&1 || true
  # libguestfs (vmgit diff) doit pouvoir lire le noyau, que Ubuntu protège par défaut
  chmod 0644 /boot/vmlinuz-* 2>/dev/null || true
  install -m 755 /dev/stdin /etc/kernel/postinst.d/zz-vmhub-noyau-lisible <<'HOOK'
#!/bin/sh
# VMHub : libguestfs a besoin de lire le noyau (installé par deploy/install.sh)
chmod 0644 /boot/vmlinuz-* 2>/dev/null || true
HOOK
else
  say "Paquets : Python, qemu-utils"
  apt-get update -qq
  apt-get install -y -qq python3-venv qemu-utils >/dev/null
fi

# ------------------------------------------------------------------ utilisateur et environnement Python
id vmhub >/dev/null 2>&1 || useradd --system --create-home --home-dir /opt/vmhub --shell /usr/sbin/nologin vmhub
if [ "$ROLE" = "agent" ]; then usermod -aG libvirt,kvm vmhub; fi
if [ ! -x "$VENV/bin/python" ]; then
  say "Environnement Python dans $VENV"
  # --system-site-packages : libvirt et guestfs viennent des paquets système
  sudo -u vmhub python3 -m venv --system-site-packages "$VENV"
fi
say "Installation de VMHub ($ROLE)"
STAGE="$(mktemp -d)"; trap 'rm -rf "$STAGE"' EXIT
if [ -n "$WHEEL" ]; then cp "$SOURCE" "$STAGE/"; PKG="$STAGE/$(basename "$SOURCE")"; else cp -r "$SOURCE" "$STAGE/src"; rm -rf "$STAGE/src/.venv" "$STAGE/src/.git"; PKG="$STAGE/src"; fi
chown -R vmhub:vmhub "$STAGE"
sudo -u vmhub "$VENV/bin/pip" install -q --upgrade pip >/dev/null
sudo -u vmhub "$VENV/bin/pip" install -q --force-reinstall --no-deps "$PKG"
sudo -u vmhub "$VENV/bin/pip" install -q "$PKG[$ROLE]"
for cmd in vmgit vmhub-agent vmhub-server; do ln -sf "$VENV/bin/$cmd" "/usr/local/bin/$cmd"; done

# ------------------------------------------------------------------ données, configuration, service
if [ "$ROLE" = "agent" ]; then
  install -d -o vmhub -g vmhub -m 0711 /var/lib/vmhub-agent
  install -m 644 "$HERE/vmhub-agent.service" /etc/systemd/system/vmhub-agent.service
  systemctl daemon-reload
  # Réseau « default » : adresse IP attribuée selon la MAC, comme les réseaux créés par VMHub
  # (DHCP_BY_MAC dans vmhub/resources.py : sinon une VM et ses forks reçoivent la même adresse).
  if command -v virsh >/dev/null && virsh -q net-info default >/dev/null 2>&1 \
     && ! virsh net-dumpxml --inactive default | grep -q dhcp-ignore-clid; then
    virsh net-dumpxml --inactive default | sed \
      -e '0,/<network/s//<network xmlns:dnsmasq="http:\/\/libvirt.org\/schemas\/network\/dnsmasq\/1.0"/' \
      -e 's#</network>#  <dnsmasq:options><dnsmasq:option value="dhcp-ignore-clid"/></dnsmasq:options>\n</network>#' \
      > "$STAGE/default-net.xml"
    virsh -q net-define "$STAGE/default-net.xml" >/dev/null
    if virsh net-info default | grep -q '^Active: *yes' && [ -n "$(virsh -q list --name)" ]; then
      say "Réseau default : IP selon la MAC au prochain redémarrage du réseau (des VM tournent)"
    else
      virsh -q net-destroy default >/dev/null 2>&1 || true
      virsh -q net-start default >/dev/null
      say "Réseau default : IP attribuée selon la MAC"
    fi
  fi
  if [ -n "$TOKEN" ]; then
    [ -n "$SERVER" ] && [ -n "$NAME" ] && [ -n "$ADDRESS" ] || die "--token demande aussi --server, --name et --address"
    say "Enrôlement de « $NAME » auprès de $SERVER"
    sudo -u vmhub env VMHUB_AGENT_DIR=/var/lib/vmhub-agent "$VENV/bin/vmhub-agent" enroll \
      --server "$SERVER" --token "$TOKEN" --name "$NAME" --address "$ADDRESS"
  fi
  if [ -f /var/lib/vmhub-agent/agent.json ]; then
    systemctl enable vmhub-agent >/dev/null 2>&1
    systemctl restart vmhub-agent
    sleep 2
    systemctl is-active --quiet vmhub-agent || die "le service vmhub-agent ne démarre pas : journalctl -u vmhub-agent"
    say "Agent actif : $(sudo -u vmhub env VMHUB_AGENT_DIR=/var/lib/vmhub-agent "$VENV/bin/vmhub-agent" status | head -1)"
  else
    say "Agent installé, pas encore enrôlé. Créez un jeton (Administration → Nœuds) puis relancez avec --server --token --name --address."
  fi
else
  install -d -o vmhub -g vmhub -m 0700 /var/lib/vmhub
  install -d -o root -g vmhub -m 0750 /etc/vmhub
  if [ ! -f /etc/vmhub/server.env ]; then
    [ -n "$URL" ] || die "première installation : indiquez l'adresse publique avec --url https://..."
    printf 'VMHUB_DATA_DIR=/var/lib/vmhub\nVMHUB_PUBLIC_URL=%s\nVMHUB_COOKIE_SECURE=1\nVMHUB_NODE_NAME=%s\nVMHUB_HYPERVISOR=simulation\n' \
      "$URL" "$NODE_NAME" | install -o root -g vmhub -m 640 /dev/stdin /etc/vmhub/server.env
  fi
  install -m 644 "$HERE/vmhub-server.service" /etc/systemd/system/vmhub-server.service
  systemctl daemon-reload
  sudo -u vmhub env $(xargs < /etc/vmhub/server.env) "$VENV/bin/vmhub-server" init >/dev/null
  systemctl enable vmhub-server >/dev/null 2>&1
  systemctl restart vmhub-server
  sleep 2
  systemctl is-active --quiet vmhub-server || die "le service vmhub-server ne démarre pas : journalctl -u vmhub-server"
  say "Server actif sur 127.0.0.1:8100 (à publier en HTTPS avec deploy/Caddyfile.example)."
  [ -n "$(sudo -u vmhub env $(xargs < /etc/vmhub/server.env) "$VENV/bin/vmhub-server" users)" ] || \
    say "Aucun compte : sudo -u vmhub env \$(sudo cat /etc/vmhub/server.env | xargs) vmhub-server create-user <nom> --role admin"
fi
say "Terminé. Version installée : $("$VENV/bin/pip" show vmhub 2>/dev/null | awk '/^Version/ {print $2}')"
