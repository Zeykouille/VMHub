# Infrastructure du projet

## Vue d'ensemble

| Machine | Matériel | Rôle | KVM |
|---|---|---|---|
| **Serveur web** | VM Oracle Cloud, Ubuntu, **ARM64 (Ampere)**, IP publique | **VMHub Server** : interface web, API, base, audit. Point d'entrée HTTPS et hub WireGuard. | Non (pas de virtualisation imbriquée) |
| **`node-01`** | VM **Hyper-V** sur le PC (Windows 11 Pro, AMD, 32 Go), Ubuntu Server 24.04, 4 vCPU, 6 Go | Hyperviseur principal : **VMHub Agent** + libvirt + VM de démo | Oui, imbriqué dans Hyper-V |
| **`node-02`** | Seconde VM Hyper-V, **à côté** de `node-01` (pas dedans), Ubuntu Server 24.04, 4 vCPU, 4 Go | Second hyperviseur : **VMHub Agent** + libvirt (démo multi-hyperviseur) | Oui, imbriqué dans Hyper-V |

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
| Serveur Oracle : Caddy (HTTPS) | Fait : VMHub est un bloc séparé ([deploy/Caddyfile.example](../deploy/Caddyfile.example)), les autres sites du serveur ne sont pas touchés |
| Serveur Oracle : hub WireGuard `wg0` (10.10.0.1, port 51820/udp), routage limité à wg0 ↔ wg0 | Fait (30 nov.) ; pairs `node-01` et `node-02` déclarés le 12 déc. |
| Serveur Oracle : port 51820/udp ouvert dans `iptables` (règles sauvegardées) | Fait (30 nov.) |
| Serveur Oracle : port 51820/udp ouvert dans la **Security List Oracle** | Fait (30 nov.), vérifié : des paquets de test arrivent jusqu'au pare-feu de la VM |
| Serveur Oracle : utilisateur système `vmhub` (`/opt/vmhub`, sans shell) | Fait (30 nov.) |
| Serveur Oracle : **VMHub Server** en ligne (connexion + MFA obligatoire) | Fait (30 nov.) |
| Serveur Oracle : **CA interne** pour le TLS mutuel Server ↔ Agents (`/var/lib/vmhub/pki`, droits 600) | Fait (30 nov.) |
| `node-01` : VM Hyper-V, Ubuntu 24.04, SSH par clé uniquement, KVM imbriqué (`kvm-ok`) | Fait (12 déc.) |
| `node-01` : WireGuard `10.10.0.11` (environ 7 ms jusqu'au hub) | Fait (12 déc.) |
| `node-01` : **VMHub Agent** enrôlé et actif, appel Server → Agent en TLS mutuel vérifié | Fait (12 déc.) |
| `node-01` : VM de démo `demo-web` (Ubuntu minimal + nginx) versionnée avec vmgit, visible depuis le Server | Fait (12 déc.) ; supprimée après les essais |
| `node-02` : VM Hyper-V installée sans console (image cloud + cloud-init), WireGuard `10.10.0.12`, **Agent** enrôlé et actif | Fait (12 déc.) |
| Push d'une VM de `node-01` vers `node-02` à travers le Server, puis démarrage sur `node-02` | Vérifié (12 déc.) |
| Stockage et réseaux libvirt des deux nœuds dans l'interface ; pool `images` sur chaque nœud | Fait (12 déc.) |
| Modèle `ubuntu-24.04` (empreinte vérifiée) et clé SSH de l'administrateur dans `authorized_keys`, sur chaque nœud | Fait (12 déc.) |
| Création de VM depuis un modèle à travers l'Agent (environ 5 s sur `node-02`), SSH avec la clé, suppression | Vérifié (12 déc.) |
| Supervision des deux nœuds (CPU, RAM, disque, réseau, VM) et alertes dans le journal du Server | Fait (12 déc.) |
| Nœud de démonstration `srv-oracle` (hyperviseur simulé sur le serveur) | Retiré (12 déc.) : remplacé par les vrais nœuds |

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

### Nœud de démonstration du serveur (retiré)

Avant l'arrivée des Agents, le Server affichait les dépôts `.vmgit/` de `/var/lib/vmhub/repos` comme un nœud `srv-oracle` (hyperviseur simulé, vrais disques qcow2), avec une VM `vmhub-demo` créée par [deploy/demo-repo.sh](../deploy/demo-repo.sh). Sa VM a été supprimée le 12 décembre : un nœud local sans VM n'apparaît plus dans l'interface. Pour le recréer (développement, démonstration sans hyperviseur) :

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
New-VM -Name node-01 -Generation 2 -MemoryStartupBytes 6GB -Path $dir `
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
| VM poussée sur un autre nœud : elle démarre mais n'obtient pas d'adresse IP | Avant #63, VMHub donnait une nouvelle adresse MAC à la VM importée, alors que le netplan écrit par cloud-init est lié à l'ancienne MAC | Corrigé : un `push` / `pull` garde la MAC. Pour une VM forkée (nouvelle MAC), dans l'invité : `network: {config: disabled}` pour cloud-init et un netplan qui reconnaît l'interface par son nom (`match: {name: "en*"}`), puis commit |

### VM de démo des essais (12 déc.)

Depuis l'interface, une VM se crée maintenant **depuis un modèle** (bouton « Nouvelle VM ») : copie, cloud-init et `vmgit init` sont automatiques. La méthode manuelle ci-dessous a servi pour la première VM, avant cette fonctionnalité.


`demo-web` : image cloud minimal d'Ubuntu 24.04 (empreinte vérifiée), 1 vCPU, 1 Go, 10 Go, nginx installé par cloud-init. Une fois arrêtée et le seed retiré, elle est versionnée par l'Agent :

```bash
sudo -u vmhub vmgit init demo-web /var/lib/vmhub-agent/repos/demo-web --disk <disque.qcow2>
```

Le disque doit appartenir à `vmhub` : vmgit le **déplace** dans le dépôt, puis fait pointer la définition libvirt sur `.vmgit/worktree/<branche>.qcow2`.

Historique de `demo-web` : `v1` (commit initial), `v2` (page d'accueil modifiée), `v3` (réseau indépendant de la MAC).

### Démo multi-hyperviseur (12 déc.)

`demo-web` a été envoyée de `node-01` à `node-02` par le Server, qui relaie les couches d'un Agent à l'autre en TLS mutuel (même code que `POST …/push`) :

| Envoi | Couches envoyées | Volume | Durée |
|---|---|---|---|
| Premier `push` (`v2`) | 2 sur 2 | 1,01 Go | 128 s (environ 8 Mo/s, aller-retour par le serveur Oracle) |
| `push` suivant (`v3`) | 1 sur 3 | 21 Mo | 3 s |

Sur `node-02`, la VM démarre depuis la branche reçue et sert sa page en une quinzaine de secondes.

### Répartition de la mémoire (32 Go)

| Usage | RAM |
|---|---|
| Windows et applications (navigateur, etc.) | ~12 à 13 Go mesurés |
| `node-01` (mémoire fixe) et ses VM de démo | 6 Go |
| `node-02` (mémoire fixe) et ses VM de démo | 4 Go |
| Libre pour Windows | ~9 Go |

Avec la virtualisation imbriquée, la mémoire dynamique d'Hyper-V n'est pas disponible : **chaque nœud réserve toute sa mémoire dès son démarrage**, même s'il n'en utilise qu'une partie, et Hyper-V refuse de démarrer une VM s'il manque de RAM libre. Les tailles ont donc été ajustées à l'usage mesuré le 12 déc. (nœud au repos : environ 0,5 Go ; `demo-web` : environ 0,4 Go ; `node-02` avec `demo-web` en marche : 0,9 Go) : `node-01` est passé de 16 à 6 Go et `node-02` de 6 à 4 Go (`Set-VMMemory -VMName <nœud> -StartupBytes <taille>`, VM arrêtée). Pour libérer 4 Go de plus, arrêter `node-02` quand il ne sert pas (`Stop-VM node-02`).

---

## `node-02` : le second hyperviseur

Seconde VM Hyper-V, **sœur** de `node-01` : 4 vCPU, 4 Go fixes, VHDX dynamique de 100 Go. En service depuis le 12 déc.

Elle est installée **sans console** : image cloud Ubuntu 24.04 (serveur, pas *minimal*, pour garder les pilotes Hyper-V) convertie en VHDX, et configurée par cloud-init (nom, compte `bastien` avec clés SSH, SSH par clé seule, `wireguard-tools`, `linux-cloud-tools-virtual`, `ignore_msrs`). Préparation sur un nœud Linux :

```bash
curl -fsSLO https://cloud-images.ubuntu.com/noble/current/SHA256SUMS
curl -fsSLO https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img
sha256sum -c --ignore-missing SHA256SUMS
cloud-localds node-02-seed.iso user-data                       # user-data : #cloud-config
qemu-img convert -O vhdx -o subformat=dynamic noble-server-cloudimg-amd64.img node-02.vhdx
qemu-img resize node-02.vhdx 100G
```

Puis côté Windows, après avoir copié les deux fichiers dans `F:\Hyper-V\node-02\` :

```powershell
New-VM -Name node-02 -Generation 2 -MemoryStartupBytes 4GB -Path F:\Hyper-V -VHDPath F:\Hyper-V\node-02\node-02.vhdx -SwitchName 'Default Switch'
# mêmes réglages que node-01 (mémoire fixe, 4 vCPU + imbrication, usurpation MAC, Secure Boot « Microsoft UEFI CA »)
Add-VMDvdDrive -VMName node-02 -Path F:\Hyper-V\node-02\node-02-seed.iso    # seed cloud-init
Set-VMFirmware -VMName node-02 -FirstBootDevice (Get-VMHardDiskDrive -VMName node-02)
Start-VM node-02
```

Ensuite : `deploy/install.sh agent`, WireGuard en `10.10.0.12` (pair déclaré sur le hub), jeton `enroll-token node-02` et enrôlement, comme pour `node-01`.

### Modèles de VM et clés SSH sur chaque nœud

```bash
sudo -u vmhub vmhub-agent template-fetch ubuntu-24.04     # image officielle, empreinte SHA256 vérifiée
sudo -u vmhub vmhub-agent template-fetch debian-12        # empreinte SHA512 vérifiée
sudo -u vmhub vmhub-agent templates                       # catalogue du nœud
```

Les modèles sont dans `/var/lib/vmhub-agent/templates/`. Les clés SSH publiques à installer dans chaque nouvelle VM vont dans `/var/lib/vmhub-agent/authorized_keys` (propriétaire `vmhub`, une clé par ligne).

Le module `kvm` est chargé avant que cloud-init écrive `/etc/modprobe.d/vmhub-kvm-imbrique.conf` : au premier démarrage, appliquer `ignore_msrs` à chaud (`echo 1 | sudo tee /sys/module/kvm/parameters/ignore_msrs`) ; c'est automatique ensuite.

**Avant chaque démo**, poser un point de contrôle Hyper-V de `node-02` (`Checkpoint-VM -Name node-02 -SnapshotName demo-propre`) : on le remet à zéro avec `Restore-VMCheckpoint`.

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
- La base SQLite du Server est copiée **avant chaque mise à jour** (`vmhub.sqlite.<date>`, dans `/var/lib/vmhub`). Il n'y a pas de sauvegarde automatique planifiée ni de copie hors du serveur.
