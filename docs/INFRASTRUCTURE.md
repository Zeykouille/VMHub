# Infrastructure du projet

## Vue d'ensemble

```mermaid
flowchart LR
    subgraph Internet
        PROF["Formateur<br/>(navigateur)"]
        DEV["Membres du groupe"]
    end

    subgraph PUB["VM publique (Ubuntu, sans KVM)"]
        CADDY["Caddy<br/>HTTPS · reverse proxy"]
        WGH["WireGuard<br/>10.10.0.1"]
        RUN["Runner GitHub Actions<br/>tests en émulation"]
        REM["Remote vmgit<br/>stockage"]
    end

    subgraph LAB["PC du labo — Proxmox VE (32 Go)"]
        HV1["hv1<br/>Ubuntu + libvirt + KVM imbriqué<br/>hyperviseur principal + VMHub"]
        HV2["hv2<br/>Ubuntu + libvirt + KVM imbriqué<br/>second hyperviseur"]
    end

    PROF -- "443" --> CADDY
    DEV -- "WireGuard 51820/udp" --> WGH
    CADDY -- tunnel --> HV1
    WGH <-- "tunnel sortant<br/>(pas de port ouvert à la maison)" --> LAB
    HV1 <-- "push / pull" --> HV2
    HV1 <-- "push / pull" --> REM
```

## Pourquoi cette organisation

- **VMHub cible libvirt.** Proxmox n'utilise pas libvirt (il a son propre gestionnaire QEMU), donc VMHub ne tourne pas directement sur Proxmox. Il tourne **dans** les VM `hv1` et `hv2`, qui sont de vrais hyperviseurs KVM + libvirt grâce à la **virtualisation imbriquée**.
- **Proxmox sert uniquement à gérer le labo** : isoler les hyperviseurs, les sauvegarder, les réinitialiser si on casse tout. Il est déclaré comme composant réutilisé d'infrastructure, pas comme partie du projet.
- **Deux hyperviseurs sur un seul PC** rendent la démo multi-hyperviseur (`push` / `pull`) réelle.
- **La VM publique n'a pas KVM** (pas de virtualisation imbriquée chez l'hébergeur). Elle sert de point d'entrée, de remote, et de runner de CI avec de petites VM en émulation logicielle.

---

## PC du labo : Proxmox VE

### Prérequis

- Virtualisation activée dans le BIOS (Intel VT-x / AMD-V, et VT-d / IOMMU si disponible)
- Disque dédié (Proxmox efface le disque d'installation)

### Répartition des ressources (32 Go)

| Machine | RAM | vCPU | Disque | Rôle |
|---|---|---|---|---|
| Proxmox (hôte) | ~4 Go | — | — | Réservé au système |
| `hv1` | 14 Go | 6 | 200 Go | Hyperviseur principal, VMHub, démo |
| `hv2` | 8 Go | 4 | 100 Go | Second hyperviseur (push / pull) |
| Marge | ~6 Go | — | — | Tests, VM temporaires |

### Activer la virtualisation imbriquée

Sur l'hôte Proxmox :

```bash
# Intel
cat /sys/module/kvm_intel/parameters/nested     # doit afficher Y ou 1
echo "options kvm-intel nested=Y" > /etc/modprobe.d/kvm-intel.conf

# AMD
cat /sys/module/kvm_amd/parameters/nested
echo "options kvm-amd nested=1" > /etc/modprobe.d/kvm-amd.conf
```

Puis redémarrer l'hôte. Pour `hv1` et `hv2`, choisir le **type de CPU `host`** dans Proxmox.

Vérification dans `hv1` :

```bash
ls -l /dev/kvm                       # doit exister
virt-host-validate qemu              # tout doit être PASS
```

### Installation de `hv1` et `hv2`

```bash
sudo apt install qemu-kvm libvirt-daemon-system libvirt-dev \
                 qemu-utils libguestfs-tools python3-guestfs python3-venv
sudo usermod -aG libvirt,kvm "$USER"
```

### Sauvegardes

Faire un **snapshot Proxmox** de `hv1` et `hv2` avant chaque démo et avant chaque grosse expérimentation.

---

## Liaison avec la VM publique : WireGuard

Le PC du labo est derrière la box : c'est **lui qui ouvre le tunnel vers la VM publique**. Il n'y a aucun port à ouvrir à la maison.

| Pair | Adresse VPN |
|---|---|
| VM publique (serveur) | `10.10.0.1` |
| `hv1` | `10.10.0.11` |
| `hv2` | `10.10.0.12` |
| Membres du groupe | `10.10.0.21` à `10.10.0.24` |

Exemple côté `hv1` (`/etc/wireguard/wg0.conf`, **jamais versionné**) :

```ini
[Interface]
Address    = 10.10.0.11/24
PrivateKey = <clé privée de hv1>

[Peer]
PublicKey           = <clé publique de la VM publique>
Endpoint            = <adresse publique de la VM>:51820
AllowedIPs          = 10.10.0.0/24
PersistentKeepalive = 25
```

Un modèle sans secrets sera fourni dans `config/wireguard/*.conf.example`.

---

## VM publique : sécurisation

- **SSH par clé uniquement** (`PasswordAuthentication no`, `PermitRootLogin no`)
- **Pare-feu (ufw)** : seuls `22/tcp`, `443/tcp` et `51820/udp` sont ouverts
- **fail2ban** sur SSH
- **Caddy** pour le HTTPS automatique (certificat Let's Encrypt) vers l'interface web de `hv1`
- **Jamais** de libvirt, VNC ou API exposés directement sur Internet : tout passe par WireGuard ou par Caddy avec authentification
- Mises à jour de sécurité automatiques (`unattended-upgrades`)

### Runner GitHub Actions auto-hébergé

- Installé sous un utilisateur dédié, sans `sudo`
- Utilisé uniquement parce que le dépôt est **privé** : un runner auto-hébergé sur un dépôt public permettrait à n'importe qui d'exécuter du code via une pull request
