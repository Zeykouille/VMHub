# Infrastructure du projet

## Vue d'ensemble

| Machine | Matériel | Rôle | KVM |
|---|---|---|---|
| **Serveur web** | VM Oracle Cloud, Ubuntu, **ARM64 (Ampere)**, IP publique | **VMHub Server** : interface web, API, base, audit. Point d'entrée HTTPS et hub WireGuard. | Non (pas de virtualisation imbriquée) |
| **`node-01`** | PC physique, 32 Go de RAM, Ubuntu, x86_64 | Hyperviseur principal : **VMHub Agent** + libvirt + VM de démo | Oui, natif |
| **`node-02`** | VM créée par VMHub sur `node-01` | Second hyperviseur : **VMHub Agent** + libvirt (démo multi-hyperviseur) | Oui, imbriqué |

```mermaid
flowchart TB
    INTERNET(["Internet<br/>formateur · membres du groupe"])

    subgraph ORACLE["Serveur web — VM Oracle Cloud — Ubuntu ARM64"]
        direction TB
        FW1["Pare-feu<br/>22/tcp · 443/tcp · 51820/udp"]
        CADDY["Caddy — HTTPS"]
        SERVER["VMHub Server<br/>127.0.0.1:8000"]
        WG0["WireGuard wg0<br/>10.10.0.1"]
        FW1 --> CADDY --> SERVER
        SERVER --> WG0
    end

    subgraph HOME["Domicile — derrière la box, aucun port ouvert"]
        subgraph PC["node-01 — PC physique — Ubuntu x86_64 — 32 Go"]
            direction TB
            WG1["WireGuard<br/>10.10.0.11"]
            AG1["VMHub Agent<br/>10.10.0.11:8443"]
            LV1["libvirt · KVM"]
            DEMO1["VM de démo"]
            WG1 --- AG1 --> LV1 --> DEMO1
            subgraph NODE2["node-02 — VM imbriquée"]
                direction TB
                WG2["WireGuard<br/>10.10.0.12"]
                AG2["VMHub Agent<br/>10.10.0.12:8443"]
                LV2["libvirt · KVM imbriqué"]
                DEMO2["VM de démo"]
                WG2 --- AG2 --> LV2 --> DEMO2
            end
            LV1 --> NODE2
        end
    end

    MEMBRES["Postes des membres<br/>10.10.0.21 à .24"]

    INTERNET -- "HTTPS 443" --> FW1
    WG1 == "tunnel sortant" ==> FW1
    WG2 == "tunnel sortant" ==> FW1
    MEMBRES -. "WireGuard (SSH, dev)" .-> FW1
    AG1 -. "push / pull" .- AG2
```

## État actuel

| Élément | État |
|---|---|
| Serveur Oracle : SSH par clé uniquement, root interdit, `MaxAuthTries 3` | Fait (30 nov.) |
| Serveur Oracle : fail2ban sur SSH (5 essais en 10 min → banni 1 h) | Fait (30 nov.) |
| Serveur Oracle : mises à jour de sécurité automatiques | Fait (déjà actif) |
| Serveur Oracle : Caddy (HTTPS) | Installé. Il sert déjà d'autres sites : le site VMHub sera ajouté comme un bloc séparé, sans toucher aux autres. |
| Serveur Oracle : hub WireGuard `wg0` (10.10.0.1, port 51820/udp), routage limité à wg0 ↔ wg0 | Fait (30 nov.), aucun pair encore déclaré |
| Serveur Oracle : port 51820/udp ouvert dans `iptables` (règles sauvegardées) | Fait (30 nov.) |
| Serveur Oracle : port 51820/udp ouvert dans la **Security List Oracle** | Fait (30 nov.), vérifié : des paquets de test arrivent jusqu'au pare-feu de la VM |
| Serveur Oracle : utilisateur système `vmhub` (`/opt/vmhub`, sans shell) | Fait (30 nov.) |
| Serveur Oracle : **VMHub Server** en ligne (connexion + MFA obligatoire) | Fait (30 nov.) |
| Serveur Oracle : **CA interne** pour le TLS mutuel Server ↔ Agents (`/var/lib/vmhub/pki`, droits 600) | Fait (30 nov.) |
| `node-01` (PC) | À faire (accès au PC nécessaire) |
| `node-02` | À faire (après `node-01` et l'Agent) |

Les clés privées WireGuard sont générées **sur chaque machine** et n'en sortent jamais. La clé publique du serveur s'obtient avec `sudo cat /etc/wireguard/server.pub` sur le serveur.

## Déploiement de VMHub Server

En ligne sur **https://vmhub.145-241-168-34.sslip.io**. Le serveur héberge d'autres sites : VMHub y est installé de façon isolée.

| Élément | Emplacement |
|---|---|
| Programme | `/opt/vmhub/venv` (environnement Python dédié), utilisateur système `vmhub` |
| Données (base SQLite, journal d'audit) | `/var/lib/vmhub` (droits 700, propriétaire `vmhub`) |
| Configuration | `/etc/vmhub/server.env` (modèle : [deploy/server.env.example](../deploy/server.env.example)), aucun secret |
| Service | `vmhub-server.service` ([deploy/vmhub-server.service](../deploy/vmhub-server.service)), écoute uniquement sur `127.0.0.1:8100`, durci (`ProtectSystem=strict`, `NoNewPrivileges`…) |
| HTTPS | bloc Caddy séparé ([deploy/Caddyfile.example](../deploy/Caddyfile.example)) avec HSTS |

### Mettre à jour

Avec le script d'installation (il conserve comptes, dépôts, clés et configuration) :

```bash
pip wheel --no-deps -w dist .                                  # sur un poste de développement
ssh b1 'rm -rf /tmp/vmhub-install && mkdir /tmp/vmhub-install'
scp -r deploy dist/vmhub-0.1.0-py3-none-any.whl b1:/tmp/vmhub-install/
ssh b1 'sudo bash /tmp/vmhub-install/deploy/install.sh server --wheel /tmp/vmhub-install/vmhub-0.1.0-py3-none-any.whl'
```

Par précaution, sauvegarder la base avant : `ssh b1 'sudo -u vmhub cp -p /var/lib/vmhub/vmhub.sqlite /var/lib/vmhub/vmhub.sqlite.$(date +%F)'`.

### VM de démonstration

En attendant les Agents des hyperviseurs, le Server lit les dépôts `.vmgit/` de `/var/lib/vmhub/repos` (nœud `srv-oracle`, hyperviseur simulé, vrais disques qcow2 ; nécessite `qemu-utils`). La VM `vmhub-demo` a été créée avec [deploy/demo-repo.sh](../deploy/demo-repo.sh) :

```bash
ssh b1 'cd /tmp && sudo -u vmhub env VMGIT=/opt/vmhub/venv/bin/vmgit /opt/vmhub/demo-repo.sh /var/lib/vmhub/repos'
```

### Gérer les comptes

Les comptes sont créés par un administrateur, sur le serveur. **Personne ne choisit le mot de passe d'un autre** : la commande affiche un lien d'activation à usage unique (30 minutes), que l'on transmet à la personne concernée.

```bash
ssh b1 'sudo -u vmhub env $(sudo cat /etc/vmhub/server.env | xargs) vmhub-server create-user <nom> --role admin'
ssh b1 'sudo -u vmhub env $(sudo cat /etc/vmhub/server.env | xargs) vmhub-server users'
ssh b1 'sudo -u vmhub env $(sudo cat /etc/vmhub/server.env | xargs) vmhub-server reset-user <nom>'     # téléphone perdu
ssh b1 'sudo -u vmhub env $(sudo cat /etc/vmhub/server.env | xargs) vmhub-server disable-user <nom>'
```

## Installer un Agent sur un hyperviseur (node-01, node-02)

L'Agent tourne sur chaque hyperviseur et n'écoute **que sur son adresse WireGuard**. Il n'accepte que le Server, en **TLS mutuel** : le Server présente un certificat client signé par la CA interne de VMHub (`/var/lib/vmhub/pki`), et vérifie le certificat de l'Agent avec la même CA.

1. **Sur le serveur Oracle**, créer un jeton d'enrôlement à usage unique (30 minutes) :

```bash
ssh b1 'sudo -u vmhub env $(sudo cat /etc/vmhub/server.env | xargs) vmhub-server enroll-token node-01'
```

2. **Sur l'hyperviseur**, depuis une copie du dépôt, tout installer et enrôler en une commande (`deploy/install.sh agent ...`, voir le README). Ou, étape par étape : installer VMHub avec `pip install "<wheel>[agent]"`, puis enrôler l'Agent. Sa clé privée est générée sur place et ne quitte jamais la machine ; seule une demande de signature (CSR) est envoyée :

```bash
sudo install -d -o vmhub -g vmhub -m 700 /var/lib/vmhub-agent
sudo -u vmhub env VMHUB_AGENT_DIR=/var/lib/vmhub-agent /opt/vmhub/venv/bin/vmhub-agent enroll \
  --server https://vmhub.145-241-168-34.sslip.io --token <jeton> --name node-01 --address 10.10.0.11:8443
```

3. Installer et démarrer le service ([deploy/vmhub-agent.service](../deploy/vmhub-agent.service)) :

```bash
sudo cp deploy/vmhub-agent.service /etc/systemd/system/ && sudo systemctl enable --now vmhub-agent
```

Le nœud apparaît alors dans l'interface. `vmhub-server nodes` liste les hyperviseurs enrôlés, `vmhub-server remove-node <nœud>` en retire un (le Server ne lui envoie plus d'ordres).

| Contrôle | Détail |
|---|---|
| Jeton d'enrôlement | Usage unique, 30 minutes, lié au nom du nœud, stocké sous forme d'empreinte ; 10 échecs par IP → blocage 15 minutes |
| Certificat de l'Agent | Nom imposé par le Server (`vmhub-agent-<nœud>`), valable pour son adresse WireGuard uniquement, usage « serveur » |
| Certificat du Server | Usage « client » : le certificat d'un Agent ne permet pas de se faire passer pour le Server |
| Nœud injoignable | Signalé dans l'interface sans bloquer les autres nœuds (erreur 503 pour ses VM) |

### Journal d'audit

```bash
ssh b1 'sudo tail -f /var/lib/vmhub/audit.jsonl'
```

## Pourquoi cette organisation

- **VMHub suit un modèle Server / Agents**, comme vCenter avec ESXi ou oVirt : un serveur central qui décide, et un Agent sur chaque hyperviseur qui exécute. Ajouter un hyperviseur revient à installer un Agent.
- **Le serveur n'a pas besoin de KVM.** Il ne fait tourner aucune VM. Une VM cloud ARM sans virtualisation imbriquée lui suffit.
- **Pas de Proxmox sur le PC.** VMHub joue lui-même ce rôle. Le PC tourne sous Ubuntu avec libvirt installé directement, donc KVM est natif et plus rapide.
- **`node-02` est créé avec VMHub** sur `node-01` : on utilise notre outil pour monter notre propre labo. Il permet une vraie démo multi-hyperviseur (`push` / `pull`, migration de VM) avec un seul PC.
- **Le PC n'expose rien sur Internet.** C'est lui qui ouvre le tunnel WireGuard vers le serveur.

---

## Serveur web : VM Oracle Cloud (ARM64)

### Points d'attention liés à ARM

- Le Server est en Python pur : il fonctionne sans modification sur ARM64.
- Le Server **n'installe pas** libvirt, QEMU ni libguestfs : ces dépendances sont réservées aux Agents (`pip install -e ".[server]"` contre `".[agent]"`).
- La CI GitHub Actions standard tourne sur x86_64 : les tests du Server doivent aussi passer sur ARM64 (vérification manuelle sur la VM, ou runner auto-hébergé).

### Sécurisation

- **SSH par clé uniquement** (`PasswordAuthentication no`, `PermitRootLogin no`)
- **Pare-feu à deux niveaux** :
  - les règles d'entrée de la *Security List* / du *Network Security Group* Oracle ;
  - le pare-feu de la VM. Les images Ubuntu d'Oracle utilisent des règles `iptables` préconfigurées : **il faut y ouvrir 443/tcp et 51820/udp en plus de la console Oracle**, sinon les ports restent fermés.
- Seuls `22/tcp`, `443/tcp` et `51820/udp` sont ouverts.
- **fail2ban** sur SSH
- **Caddy** pour le HTTPS automatique (Let's Encrypt). Le Server n'écoute que sur `127.0.0.1`.
- Mises à jour de sécurité automatiques (`unattended-upgrades`)
- Le Server tourne sous un **utilisateur dédié** sans droits `sudo`, via un service systemd.

---

## `node-01` : le PC physique

### Prérequis

- Virtualisation activée dans le BIOS (Intel VT-x ou AMD-V)
- Ubuntu Server ou Desktop 24.04 LTS, installé directement sur le PC

### Installation

```bash
sudo apt install qemu-kvm libvirt-daemon-system libvirt-dev \
                 qemu-utils libguestfs-tools python3-guestfs python3-venv wireguard
sudo usermod -aG libvirt,kvm "$USER"
virt-host-validate qemu        # tout doit être PASS
```

### Activer la virtualisation imbriquée (pour `node-02`)

```bash
# Intel
cat /sys/module/kvm_intel/parameters/nested     # doit afficher Y ou 1
echo "options kvm-intel nested=Y" | sudo tee /etc/modprobe.d/kvm-intel.conf

# AMD
cat /sys/module/kvm_amd/parameters/nested
echo "options kvm-amd nested=1" | sudo tee /etc/modprobe.d/kvm-amd.conf
```

Puis redémarrer. VMHub crée `node-02` avec le mode CPU `host-passthrough`, ce qui lui donne accès à KVM.

### Répartition de la mémoire (32 Go)

| Usage | RAM |
|---|---|
| Système du PC | ~4 Go |
| VM de démo sur `node-01` | ~12 Go |
| `node-02` (et ses propres VM de démo) | 10 Go |
| Marge (tests, VM temporaires, CI) | ~6 Go |

---

## `node-02` : le second hyperviseur

- VM Ubuntu Server créée **par VMHub** depuis un modèle, avec 4 vCPU, 10 Go de RAM et 100 Go de disque.
- Même installation que `node-01`, puis installation et enrôlement de son Agent.
- **Avant chaque démo**, faire un `vmgit commit` de `node-02` lui-même : on peut le remettre à zéro en une commande.

---

## Réseau : WireGuard

Le serveur Oracle est le **hub**. Les nœuds et les membres du groupe s'y connectent.

| Pair | Adresse VPN |
|---|---|
| Serveur Oracle (hub) | `10.10.0.1` |
| `node-01` | `10.10.0.11` |
| `node-02` | `10.10.0.12` |
| Membres du groupe | `10.10.0.21` à `10.10.0.24` |

Côté serveur, activer le routage entre pairs (`net.ipv4.ip_forward=1`) pour que `node-01` et `node-02` puissent se joindre pour le `push` / `pull`.

Exemple côté `node-01` (`/etc/wireguard/wg0.conf`, **jamais versionné**) :

```ini
[Interface]
Address    = 10.10.0.11/24
PrivateKey = <clé privée de node-01>

[Peer]
PublicKey           = <clé publique du serveur>
Endpoint            = <adresse publique du serveur>:51820
AllowedIPs          = 10.10.0.0/24
PersistentKeepalive = 25
```

Des modèles sans secrets sont fournis dans `config/wireguard/*.conf.example`.

### Flux autorisés

| Source | Destination | Port | Usage |
|---|---|---|---|
| Internet | Serveur | 443/tcp | Interface web et API (HTTPS) |
| Internet | Serveur | 51820/udp | WireGuard |
| Membres (clé SSH) | Serveur | 22/tcp | Administration |
| Serveur (10.10.0.1) | Agents | 8443/tcp | Ordres Server → Agent (mTLS) |
| `node-01` ↔ `node-02` | Agents | 8443/tcp | `push` / `pull` de couches qcow2 |
| Membres (10.10.0.2x) | Nœuds | 22/tcp | Développement et tests |

Tout le reste est refusé. Les Agents n'écoutent **que** sur leur adresse WireGuard. libvirt et VNC n'écoutent que localement.

---

## Sauvegardes et remise à zéro

- `node-02` est versionné par VMHub lui-même : remise à zéro avec `vmgit checkout`.
- Les VM de démo sont versionnées avec un tag `demo-propre` posé avant chaque tournage.
- La base SQLite du Server est sauvegardée chaque nuit (copie chiffrée hors du dépôt).
