# Infrastructure du projet

## Vue d'ensemble

| Machine | Matériel | Rôle | KVM |
|---|---|---|---|
| **Serveur web** | VM Oracle Cloud, Ubuntu, **ARM64 (Ampere)**, IP publique | **VMHub Server** : interface web, API, base, audit. Point d'entrée HTTPS et hub WireGuard. | Non (pas de virtualisation imbriquée) |
| **`node-01`** | VM **Hyper-V** sur le PC (Windows 11 Pro, AMD, 32 Go), Ubuntu Server 24.04, 4 vCPU, 16 Go | Hyperviseur principal : **VMHub Agent** + libvirt + VM de démo | Oui, imbriqué dans Hyper-V |
| **`node-02`** | Seconde VM Hyper-V, **à côté** de `node-01` (pas dedans) | Second hyperviseur : **VMHub Agent** + libvirt (démo multi-hyperviseur) | Oui, imbriqué dans Hyper-V |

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
        subgraph PC["PC — Windows 11 Pro — Hyper-V — 32 Go"]
            direction TB
            subgraph NODE1["node-01 — VM Hyper-V — Ubuntu 24.04"]
                direction TB
                WG1["WireGuard<br/>10.10.0.11"]
                AG1["VMHub Agent<br/>10.10.0.11:8443"]
                LV1["libvirt · KVM imbriqué"]
                DEMO1["VM de démo"]
                WG1 --- AG1 --> LV1 --> DEMO1
            end
            subgraph NODE2["node-02 — VM Hyper-V — Ubuntu 24.04"]
                direction TB
                WG2["WireGuard<br/>10.10.0.12"]
                AG2["VMHub Agent<br/>10.10.0.12:8443"]
                LV2["libvirt · KVM imbriqué"]
                DEMO2["VM de démo"]
                WG2 --- AG2 --> LV2 --> DEMO2
            end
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
| Serveur Oracle : hub WireGuard `wg0` (10.10.0.1, port 51820/udp), routage limité à wg0 ↔ wg0 | Fait (30 nov.) ; pair `node-01` déclaré le 12 déc. |
| Serveur Oracle : port 51820/udp ouvert dans `iptables` (règles sauvegardées) | Fait (30 nov.) |
| Serveur Oracle : port 51820/udp ouvert dans la **Security List Oracle** | Fait (30 nov.), vérifié : des paquets de test arrivent jusqu'au pare-feu de la VM |
| Serveur Oracle : utilisateur système `vmhub` (`/opt/vmhub`, sans shell) | Fait (30 nov.) |
| Serveur Oracle : **VMHub Server** en ligne (connexion + MFA obligatoire) | Fait (30 nov.) |
| Serveur Oracle : **CA interne** pour le TLS mutuel Server ↔ Agents (`/var/lib/vmhub/pki`, droits 600) | Fait (30 nov.) |
| `node-01` : VM Hyper-V, Ubuntu 24.04, SSH par clé uniquement, KVM imbriqué (`kvm-ok`) | Fait (12 déc.) |
| `node-01` : WireGuard `10.10.0.11` (environ 7 ms jusqu'au hub) | Fait (12 déc.) |
| `node-01` : **VMHub Agent** enrôlé et actif, appel Server → Agent en TLS mutuel vérifié | Fait (12 déc.) |
| `node-01` : VM de démo `demo-web` (Ubuntu minimal + nginx) versionnée avec vmgit, visible depuis le Server | Fait (12 déc.) |
| `node-02` | À faire : seconde VM Hyper-V, mêmes étapes que `node-01` |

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
- **Pas de Proxmox sur le PC.** VMHub joue lui-même ce rôle.
- **Le PC garde Windows 11 Pro** (décision du 12 déc.) : les nœuds sont des VM Hyper-V avec la virtualisation imbriquée, et libvirt / KVM tournent dans ces VM. C'est un peu plus lent que du KVM natif, mais largement suffisant pour des VM de démo.
- **`node-02` est une VM Hyper-V sœur de `node-01`**, et non une VM dans `node-01` : trois niveaux d'imbrication (Hyper-V → KVM → KVM) seraient trop lents. Il permet quand même une vraie démo multi-hyperviseur (`push` / `pull`, migration de VM) avec un seul PC.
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

## Les nœuds : VM Hyper-V sur le PC Windows

Le PC (Windows 11 Pro, processeur AMD 24 threads, 32 Go) héberge les nœuds dans Hyper-V. Les disques des VM sont sur `F:\Hyper-V` (SSD NVMe) : `C:` manque de place.

### Prérequis Windows

- Hyper-V activé, et son compte dans le groupe **« Administrateurs Hyper-V »** (SID `S-1-5-32-578`), pour gérer les VM sans PowerShell administrateur. Puis se déconnecter et se reconnecter.

  ```powershell
  Add-LocalGroupMember -SID 'S-1-5-32-578' -Member "$env:USERDOMAIN\$env:USERNAME"   # PowerShell administrateur
  ```

- ISO officielle d'Ubuntu Server 24.04, empreinte vérifiée (`Get-FileHash` contre `SHA256SUMS`).

### Créer la VM (exemple de `node-01`)

```powershell
$dir = 'F:\Hyper-V'
New-VM -Name node-01 -Generation 2 -MemoryStartupBytes 16GB -Path $dir `
  -NewVHDPath "$dir\node-01\node-01.vhdx" -NewVHDSizeBytes 150GB -SwitchName 'Default Switch'
Set-VMMemory  -VMName node-01 -DynamicMemoryEnabled $false        # pas de mémoire dynamique avec l'imbrication
Set-VMProcessor -VMName node-01 -Count 4 -ExposeVirtualizationExtensions $true
Set-VMNetworkAdapter -VMName node-01 -MacAddressSpoofing On       # réseau des VM imbriquées
Set-VMFirmware -VMName node-01 -SecureBootTemplate MicrosoftUEFICertificateAuthority   # nécessaire pour Ubuntu
Add-VMDvdDrive -VMName node-01 -Path <ISO>
Set-VMFirmware -VMName node-01 -FirstBootDevice (Get-VMDvdDrive -VMName node-01)
Set-VM -Name node-01 -AutomaticCheckpointsEnabled $false
Start-VM node-01; vmconnect localhost node-01
```

Le VHDX est **dynamique** : 150 Go est un plafond, le fichier ne grossit qu'avec les données écrites.

### Installer Ubuntu dans la VM

- Ubuntu Server (pas « minimized »), réseau en DHCP, disque entier avec LVM, **OpenSSH activé**.
- L'installateur ne donne que la moitié du disque au volume racine : l'étendre ensuite avec `sudo lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv`.
- SSH par clé uniquement (`/etc/ssh/sshd_config.d/10-cle-seule.conf` : `PasswordAuthentication no`, `PermitRootLogin no`).
- `linux-cloud-tools-virtual`, pour que Hyper-V puisse lire l'IP de la VM.
- Vérifier KVM : `kvm-ok` doit répondre « KVM acceleration can be used ».
- `sudo apt install wireguard-tools`, puis `sudo deploy/install.sh agent` depuis une copie du dépôt (voir plus haut pour l'enrôlement).
- Sur `node-01`, `bastien` a `sudo` sans mot de passe (`/etc/sudoers.d/90-bastien`) pour l'administration à distance ; à retirer quand ce n'est plus utile.

L'adresse donnée par le « Default Switch » **change à chaque redémarrage de Windows**. Ce n'est pas gênant : le Server joint les nœuds par leur adresse WireGuard, qui est fixe. Pour retrouver l'adresse locale : `Get-VMNetworkAdapter -VMName node-01 | % IPAddresses`, ou à défaut `Get-NetNeighbor -LinkLayerAddress <MAC de la VM>`.

### Pièges de KVM imbriqué dans Hyper-V (AMD)

| Symptôme | Cause | Correctif |
|---|---|---|
| La VM imbriquée semble figée, `Unhandled WRMSR(0xc0010007)` dans `dmesg` du nœud | L'invité écrit dans un compteur de performance AMD que KVM ne gère pas sous Hyper-V | `options kvm ignore_msrs=1 report_ignored_msrs=0` dans `/etc/modprobe.d/vmhub-kvm-imbrique.conf`, et `<pmu state='off'/>` dans la définition de la VM (`virt-install --xml './features/pmu/@state=off'`) |
| Image cloud *minimal* : cloud-init ne démarre pas, pas de réseau ni de clé SSH | Son noyau `linux-kvm` n'a pas de pilote SATA : le CD-ROM de configuration (`cidata`) est invisible | Brancher le seed en disque **virtio** : `--disk path=seed.iso,format=raw,bus=virtio,readonly=on` |
| `install.sh` échoue avec `set: pipefail: invalid option name` | Dépôt copié depuis Windows avec `core.autocrlf=true` : scripts en CRLF | `.gitattributes` impose `eol=lf` ; pour une copie, `git -c core.autocrlf=false archive` |

### VM de démo sur `node-01`

`demo-web` : image cloud minimal d'Ubuntu 24.04 (empreinte vérifiée), 1 vCPU, 1 Go, 10 Go, nginx installé par cloud-init. Une fois arrêtée et le seed retiré, elle est versionnée par l'Agent :

```bash
sudo -u vmhub vmgit init demo-web /var/lib/vmhub-agent/repos/demo-web --disk <disque.qcow2>
```

Le disque doit appartenir à `vmhub` : vmgit le **déplace** dans le dépôt, puis fait pointer la définition libvirt sur `.vmgit/worktree/<branche>.qcow2`.

### Répartition de la mémoire (32 Go)

| Usage | RAM |
|---|---|
| Windows | ~6 Go |
| `node-01` (mémoire fixe) et ses VM de démo | 16 Go |
| `node-02` (mémoire fixe) et ses VM de démo | 8 Go |
| Marge | ~2 Go |

---

## `node-02` : le second hyperviseur

- Seconde VM Hyper-V, **sœur** de `node-01` : 4 vCPU, 8 Go fixes, VHDX dynamique de 100 Go, même création et même installation que `node-01`.
- WireGuard en `10.10.0.12`, puis installation et enrôlement de son Agent.
- **Avant chaque démo**, poser un point de contrôle Hyper-V de `node-02` (`Checkpoint-VM -Name node-02 -SnapshotName demo-propre`) : on le remet à zéro avec `Restore-VMCheckpoint`.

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

Côté `node-01` (`/etc/wireguard/wg0.conf`, **jamais versionné**). La clé privée est générée sur place (`wg genkey > /etc/wireguard/node-01.key`, droits 600) et lue au démarrage, comme sur le serveur :

```ini
[Interface]
Address    = 10.10.0.11/24
PostUp     = wg set %i private-key /etc/wireguard/node-01.key

[Peer]
PublicKey           = <clé publique du serveur>
Endpoint            = <adresse publique du serveur>:51820
AllowedIPs          = 10.10.0.0/24
PersistentKeepalive = 25
```

Côté serveur, chaque nœud est déclaré dans `/etc/wireguard/wg0.conf` (`[Peer]` avec sa clé publique et `AllowedIPs = 10.10.0.11/32`) et appliqué à chaud avec `sudo wg set wg0 peer <clé> allowed-ips 10.10.0.11/32`.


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

- `node-01` et `node-02` sont des VM Hyper-V : remise à zéro avec un point de contrôle Hyper-V.
- Les VM de démo sont versionnées avec un tag `demo-propre` posé avant chaque tournage.
- La base SQLite du Server est sauvegardée chaque nuit (copie chiffrée hors du dépôt).
