# VMHub — plateforme de virtualisation KVM versionnée

[![CI](https://github.com/Zeykouille/VMHub/actions/workflows/ci.yml/badge.svg)](https://github.com/Zeykouille/VMHub/actions/workflows/ci.yml)

> **TP final — Développement d'une solution basée sur KVM · Parcours B (composant alternatif)**
>
> **Positionnement :** VMHub est un **composant alternatif** qui remplace et améliore la gestion des snapshots de `virsh` / libvirt (parcours B). Il est livré dans une plateforme qui couvre aussi l'ensemble des fonctions du parcours A : authentification, inventaire, création, démarrage, arrêt, suppression, stockage, réseau et snapshots (versions).
>
> VMHub est une petite plateforme de virtualisation multi-hyperviseurs, dans l'esprit de Proxmox, avec une fonctionnalité que Proxmox n'a pas : **la gestion de versions des machines virtuelles façon Git**. `commit`, `branch`, `checkout`, `diff`, `push`/`pull` entre hyperviseurs, `fork`, pull requests, CI et retour dans le temps.

> **Statut au rendu (13 décembre 2026) :** V1 (versioning) et V2 (plateforme) fonctionnent sur deux vrais hyperviseurs, `node-01` et `node-02`, pilotés depuis le serveur public. Ne sont **pas réalisés** : les vignettes de commit, et tout le niveau V3 (pull requests, CI de VM, `bisect`, `--with-ram`, rewind…). Les tableaux de la section 2 indiquent l'état de chaque fonctionnalité (✅ fait, ❌ non fait), et la section 10 liste les limites.

**Documents du projet :**
[Méthode de travail](CONTRIBUTING.md) ·
[Roadmap](docs/ROADMAP.md) ·
[Infrastructure](docs/INFRASTRUCTURE.md) ·
[Journal IA](docs/journal-ia.md) ·
[Interface web](docs/maquette/README.md) ·
[Script de la vidéo](docs/VIDEO.md) ·
[Tableau de suivi](https://github.com/users/Zeykouille/projects/1)

---

## Sommaire

1. [Le concept](#1-le-concept)
2. [Fonctionnalités](#2-fonctionnalités)
3. [Architecture](#3-architecture)
4. [Fonctionnement technique](#4-fonctionnement-technique)
5. [Composants réutilisés / développés](#5-composants-réutilisés--développés)
6. [Installation et lancement](#6-installation-et-lancement)
7. [Utilisation](#7-utilisation)
8. [Sécurité et traçabilité](#8-sécurité-et-traçabilité)
9. [Tests](#9-tests)
10. [Limites connues](#10-limites-connues)
11. [Feuille de route](#11-feuille-de-route)
12. [Équipe et contributions](#12-équipe-et-contributions)
13. [Bilan des IA utilisées](#13-bilan-des-ia-utilisées)

---

## 1. Le concept

VMHub se compose de trois pièces :

| Pièce | Rôle | Où |
|---|---|---|
| **VMHub Server** | Le « cerveau » : interface web, API, utilisateurs, rôles, journal d'audit, pull requests, CI | Serveur web public (VM Oracle Cloud, ARM) |
| **VMHub Agent** | Les « mains » : exécute les ordres sur l'hyperviseur (libvirt, disques, `.vmgit/`) | Chaque hyperviseur KVM (`node-01`, `node-02`) |
| **vmgit** | La ligne de commande, façon `git` | Sur un hyperviseur, ou sur un poste relié au serveur |

**Côté plateforme**, VMHub gère plusieurs hyperviseurs depuis une seule interface : tableau de bord des nœuds, création et cycle de vie des VM, console dans le navigateur, stockage, réseaux, supervision.

**Côté versioning**, libvirt sait faire des snapshots, mais ils sont **linéaires**, sans branches, sans diff de contenu, sans collaboration et sans relecture. VMHub remplace et étend cette gestion avec un vrai modèle de gestion de versions :

```bash
vmgit init debian-lab                  # met la VM sous contrôle de version
vmgit commit -m "Installation propre"
vmgit branch test-nginx
vmgit checkout test-nginx              # la VM bascule sur la branche
# ... on installe nginx, on casse des choses ...
vmgit commit -m "nginx configuré"
vmgit diff main test-nginx             # fichiers ajoutés / modifiés / supprimés DANS la VM
vmgit checkout main                    # retour à l'état propre en ~1 seconde
vmgit push node-02 main                # envoi de la branche vers un autre hyperviseur
```

**Cas d'usage phare — salle de TP :** l'enseignant prépare une VM et la publie. Chaque étudiant la *forke* en une seconde, travaille sur sa branche, puis ouvre une *pull request*. L'enseignant voit le diff, les captures d'écran et le résultat des tests avant de valider.

---

## 2. Fonctionnalités

Les fonctionnalités sont organisées en **trois niveaux**. Un niveau n'est commencé que lorsque le précédent fonctionne de bout en bout. Le projet est rendu le **dimanche 13 décembre 2026** ; le niveau V3 (bonus) n'a pas été commencé (voir la [roadmap](docs/ROADMAP.md)). Colonne **État** : ✅ réalisé et testé, ❌ non réalisé.

| Niveau | Objectif |
|---|---|
| **V1 — Socle** | Versioning de VM complet en ligne de commande, sur un hyperviseur. Indispensable. |
| **V2 — Plateforme** | Server + Agents : gestion multi-hyperviseurs, interface web, échanges entre nœuds |
| **V3 — Bonus** | Fonctionnalités avancées, seulement si V2 est terminée à temps |

### Module 1 — vmgit (cœur du versioning)

| Fonctionnalité | Description | Niveau | État |
|---|---|---|---|
| `init` | Place une VM libvirt existante sous contrôle de version | V1 | ✅ |
| `commit` | Fige l'état du disque (à froid, ou à chaud avec `--live`) | V1 | ✅ |
| `branch` / `checkout` | Crée une branche, fait basculer la VM dessus | V1 | ✅ |
| `log --graph` | Historique des commits sous forme d'arbre | V1 | ✅ |
| `diff` | Fichiers ajoutés / modifiés / supprimés entre deux commits, diff texte des fichiers de configuration | V1 | ✅ |
| `tag` | Nom fixe sur un commit (`v1`, `avant-maj`…) | V1 | ✅ |
| `fsck` | Vérifie l'intégrité des disques et des branches | V1 | ✅ |
| `commit --with-ram` | Sauvegarde aussi la mémoire : la VM reprend exactement où elle en était | V3 | ❌ |
| `stash` | Met de côté les changements non commités | V3 | ❌ |
| `cherry-pick <fichier>` | Récupère un fichier précis depuis un autre commit | V3 | ❌ |
| `gc` / `squash` | Fusionne les chaînes de disques trop longues | V3 | ❌ |

### Module 2 — Gestion de la plateforme (à la Proxmox)

| Fonctionnalité | Description | Niveau | État |
|---|---|---|---|
| Enrôlement des nœuds | Un hyperviseur rejoint la plateforme en installant l'Agent avec un jeton à usage unique | V2 | ✅ |
| Tableau de bord | Liste des nœuds et de leurs VM, état, CPU, RAM, disque, mis à jour en direct | V2 | ✅ |
| Cycle de vie des VM | Créer, démarrer, arrêter (propre ou forcé), redémarrer, supprimer | V2 | ✅ |
| Modèles de VM | Création d'une VM en quelques secondes depuis un modèle (Ubuntu 24.04, Debian 12, Debian 13), versionnée dès sa création | V2 | ✅ |
| Console | Écran de la VM dans le navigateur (noVNC), relayé par le Server et l'Agent | V2 | ✅ |
| Stockage | Pools et volumes libvirt : liste, occupation, création d'un pool (dossier) | V2 | ✅ |
| Réseaux | Réseaux virtuels libvirt : liste, création d'un réseau NAT ou isolé, démarrage / arrêt | V2 | ✅ |
| Supervision | Graphiques en direct de la charge des nœuds, état des VM, alertes journalisées | V2 | ✅ |

### Module 3 — Remotes et multi-hyperviseur

| Fonctionnalité | Description | Niveau | État |
|---|---|---|---|
| `remote add` | Déclare un autre nœud comme remote | V2 | ✅ |
| `push` / `pull` | Envoie / récupère une branche (uniquement les couches manquantes) ; dans l'interface, « Push » vers un autre nœud | V2 | ✅ |
| `clone` | Copie complète d'une VM versionnée (toutes ses branches et ses tags) vers un nœud où elle n'existe pas : `vmgit clone <dépôt> [dossier]`, `POST …/clone`, bouton « Cloner » | V2 | ✅ |
| `fork` | Clone instantané (*linked clone* qcow2) quasi gratuit en espace disque | V2 | ✅ |

### Module 4 — Pull requests de VM

| Fonctionnalité | Description | Niveau | État |
|---|---|---|---|
| Ouverture d'une PR | Propose une branche à intégrer dans `main` | V3 | ❌ |
| Relecture | Diff des fichiers, captures d'écran avant / après, statut de la CI | V3 | ❌ |
| Validation | Approbation réservée aux rôles autorisés, puis la branche devient `main` | V3 | ❌ |

### Module 5 — CI pour VM

| Fonctionnalité | Description | Niveau | État |
|---|---|---|---|
| `.vmgit-ci.yml` | Tests lancés **dans la VM** à chaque commit (port ouvert, service actif, disque…) | V3 | ❌ |
| Statut sur le graphe | Commits affichés en vert / rouge | V3 | ❌ |
| Tests de chaos | Latence réseau, disque ralenti, CPU bridé injectés pendant la CI | V3 | ❌ |
| `bisect` | Trouve automatiquement le commit qui a cassé la CI | V3 | ❌ |
| Hooks `pre-commit` | Ex. : refuse un commit si la VM contient des clés privées ou des secrets | V3 | ❌ |

### Module 6 — Machine à remonter le temps et bac à sable

| Fonctionnalité | Description | Niveau | État |
|---|---|---|---|
| Rewind | Commits automatiques avec RAM + barre de temps pour revenir en arrière | V3 | ❌ |
| `run --ephemeral` | VM jetable lancée depuis n'importe quel commit, détruite à l'arrêt | V3 | ❌ |

### Interface web

| Fonctionnalité | Niveau | État |
|---|---|---|
| Tableau de bord des nœuds et des VM, supervision en direct | V2 | ✅ |
| Page de chaque VM : actions, onglet « Versions » (graphe, diff, chaîne qcow2, journal) | V2 | ✅ |
| Page de chaque VM : console (noVNC) | V2 | ✅ |
| Graphe des branches et commits, mis à jour **en direct** (SSE) quand n'importe quel utilisateur agit | V2 | ✅ |
| Stockage, réseaux, modèles de VM, administration (comptes, sessions, journal, nœuds) | V2 | ✅ |
| Vignette (capture d'écran) sur chaque commit, comparaison avant / après | V2 | ❌ |
| Chronomètre de chaque `checkout` | V2 | ✅ |
| Pages de pull requests et de résultats de CI | V3 | ❌ |

---

## 3. Architecture

### Vue de déploiement

```mermaid
flowchart TB
    USERS["Utilisateurs<br/>formateur · membres du groupe<br/>(navigateur)"]

    subgraph ORACLE["VM Oracle Cloud — Ubuntu ARM — IP publique — sans KVM"]
        direction TB
        CADDY["Caddy<br/>HTTPS :443"]
        SERVER["VMHub Server<br/>FastAPI · interface web"]
        SDB[("SQLite<br/>comptes · rôles · sessions<br/>nœuds enrôlés")]
        SLOG[("Journal d'audit<br/>JSON Lines")]
        WGS["WireGuard<br/>10.10.0.1 · :51820/udp"]
        CADDY --> SERVER
        SERVER --- SDB
        SERVER --- SLOG
    end

    subgraph PC["PC — Windows 11 Pro — Hyper-V — 32 Go RAM"]
        direction TB
        subgraph N1["node-01 · 10.10.0.11 — VM Hyper-V, KVM imbriqué"]
            direction TB
            A1["VMHub Agent"]
            LV1["libvirt + KVM/QEMU"]
            R1[("Dépôts .vmgit/<br/>disques qcow2")]
            A1 --> LV1
            A1 --- R1
            VMA["VM créées depuis un modèle<br/>Ubuntu · Debian"]
            LV1 --> VMA
        end
        subgraph N2["node-02 · 10.10.0.12 — VM Hyper-V sœur, KVM imbriqué"]
            direction TB
            A2["VMHub Agent"]
            LV2["libvirt + KVM/QEMU"]
            R2[("Dépôts .vmgit/<br/>disques qcow2")]
            A2 --> LV2
            A2 --- R2
            VMB["VM reçues par push<br/>ou créées sur place"]
            LV2 --> VMB
        end
    end

    USERS -- "HTTPS" --> CADDY
    SERVER == "ordres mTLS" ==> WGS
    WGS == "tunnel WireGuard<br/>ouvert depuis le PC" ==> A1
    WGS == "tunnel WireGuard" ==> A2
    A1 -. "push / pull<br/>couches qcow2" .- A2
```

**Points clés :**

- **Le serveur public ne fait tourner aucune VM.** Il n'a pas KVM (pas de virtualisation imbriquée chez Oracle), et il n'en a pas besoin : il ne fait que décider, afficher et journaliser.
- **Les disques restent sur les hyperviseurs.** Toutes les opérations lourdes (commit, diff, push) sont exécutées localement par l'Agent, au plus près des disques.
- **Le PC n'expose aucun port sur Internet.** C'est lui qui ouvre le tunnel WireGuard vers le serveur. Les Agents n'écoutent que sur l'interface WireGuard.
- **`node-01` et `node-02` sont deux VM Hyper-V sœurs** sur le PC (Windows 11 Pro), avec KVM imbriqué : un seul PC suffit pour une vraie démo multi-hyperviseur. Le détail et les pièges sont dans [docs/INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md).
- Ajouter un hyperviseur = installer un Agent et l'enrôler. Le modèle est celui de vCenter / ESXi ou d'oVirt.

### Vue logique

```mermaid
flowchart LR
    subgraph CLIENTS["Clients"]
        WEB["Interface web<br/>tableau de bord · versions<br/>stockage · réseaux · admin"]
        CLI["vmgit<br/>(CLI, sur un nœud)"]
    end

    subgraph SRV["VMHub Server (développé)"]
        API["API REST<br/>connexion + TOTP · rôles"]
        INV["Inventaire<br/>nœuds · VM"]
        ADM["Administration<br/>comptes · sessions · nœuds"]
        AUD["Audit<br/>JSON Lines"]
        PKI["CA interne<br/>enrôlement"]
        MON["Supervision"]
        NOVNC["Proxy console<br/>(noVNC)"]
        PR["Pull requests"]
        CIS["Orchestrateur CI<br/>bisect · chaos"]
    end

    subgraph AGT["VMHub Agent (développé) — sur chaque nœud"]
        AAPI["API Agent<br/>mTLS"]
        CORE["Bibliothèque vmhub<br/>moteur de versions · diff<br/>push / pull / fork<br/>VM · stockage · réseaux"]
    end

    subgraph REUSE["Réutilisé"]
        LV["libvirt"]
        QI["qemu-img"]
        GFS["libguestfs"]
        KVM["KVM / QEMU"]
    end

    WEB --> API
    CLI --> CORE
    WEB --> NOVNC
    API --> INV & ADM & AUD & PKI
    API --> MON
    MON --> AAPI
    API -.-> PR & CIS
    INV --> AAPI
    NOVNC --> AAPI
    AAPI --> CORE
    CORE --> LV & QI & GFS
    LV --> KVM

    classDef prevu fill:#f4f4f4,stroke:#999,stroke-dasharray:5 4,color:#777
    class PR,CIS prevu
```

Les **blocs en pointillés** ne sont pas réalisés au rendu : pull requests et CI de VM (V3, bonus). Tout le reste fonctionne sur `node-01` et `node-02`.

**Un seul cœur :** la bibliothèque Python `vmhub` contient toute la logique (versions, diff, remotes, gestion des VM). L'Agent l'expose au serveur, et `vmgit` peut l'appeler directement quand il tourne sur un nœud. La logique n'est codée qu'à un seul endroit.

### Où sont stockées les données

| Donnée | Stockage | Où |
|---|---|---|
| Commits, branches, tags, `HEAD`, remotes | Dépôt `.vmgit/` (fichiers, comme `.git/`) | Sur le nœud qui héberge la VM |
| Disques figés de chaque commit | `.vmgit/objects/` (fichiers qcow2) | Sur le nœud |
| Comptes, rôles, sessions, nœuds enrôlés, jetons d'enrôlement (sous forme d'empreinte) | SQLite (`/var/lib/vmhub/vmhub.sqlite`) | Sur le serveur |
| Journal d'audit du Server : connexions, administration, refus, actions sur les nœuds, alertes | `/var/lib/vmhub/audit.jsonl` (JSON Lines) | Sur le serveur |
| Journal d'audit de chaque VM : commits, checkouts, réceptions, créations… | `.vmgit/logs/audit.jsonl` | Sur le nœud, dans le dépôt de la VM |
| Modèles de VM, clés SSH installées dans les nouvelles VM | `/var/lib/vmhub-agent/templates/`, `/var/lib/vmhub-agent/authorized_keys` | Sur chaque nœud |
| Historique court de la supervision | En mémoire (10 minutes) | Sur le serveur |

---

## 4. Fonctionnement technique

### La commande `vmgit`

`vmgit` est **un vrai exécutable avec des sous-commandes, comme `git`**. Il est déclaré dans `pyproject.toml` et installé dans le `PATH` par `pip install` :

```toml
[project.scripts]
vmgit       = "vmhub.cli:app"
vmhub-agent = "vmhub.agent:main"
vmhub-server = "vmhub.server:main"
```

Les sous-commandes sont écrites avec Typer : une fonction par commande, et l'aide `--help` est générée automatiquement.

**Sous-commandes externes, comme Git :** si un exécutable `vmgit-<nom>` est présent dans le `PATH`, `vmgit <nom>` le lance automatiquement. Un module peut ainsi être développé et livré comme une commande séparée.

### Server et Agent

- L'Agent est un petit service (FastAPI) qui tourne sur chaque hyperviseur et **n'écoute que sur l'interface WireGuard**.
- **Enrôlement :** l'administrateur génère un jeton à usage unique dans l'interface. L'Agent l'utilise une seule fois pour s'enregistrer et recevoir un certificat client. Ensuite, Server et Agent communiquent en **TLS mutuel (mTLS)**.
- Le Server envoie des ordres (« commit de la VM X », « démarre la VM Y ») et l'Agent les exécute avec la bibliothèque `vmhub`, puis renvoie le résultat. Les opérations longues (push, création de VM) sont des appels directs, sans suivi de progression.
- Pour la supervision, le Server interroge chaque Agent au plus une fois toutes les 10 secondes (CPU, mémoire, disque, réseau du nœud et de ses VM).
- **Console** : le navigateur (noVNC) ouvre une WebSocket vers le Server, qui vérifie la session, le rôle et l'origine de la page, puis la relaie jusqu'à l'Agent en TLS mutuel ; l'Agent la relie au VNC de la VM, qui n'écoute que sur `127.0.0.1` du nœud. **Le VNC n'est jamais exposé.**

### Server et Agents (en place)

- `vmhub-server enroll-token node-01` crée un jeton à usage unique ; `vmhub-agent enroll` l'échange contre un certificat signé par la **CA interne** du Server. La clé privée de l'Agent est générée sur l'hyperviseur et n'en sort jamais.
- `vmhub-agent run` expose l'API interne de l'Agent (`/agent/v1/...`) en **TLS mutuel** : seul le Server, avec son certificat « client », est accepté.
- Côté Server, chaque nœud est un `LocalNode` (dépôts de la machine) ou un `AgentNode` (Agent distant) avec exactement les mêmes opérations : l'API et l'interface ne font pas la différence.
- Les rôles sont vérifiés par le Server ; l'Agent reçoit le nom de l'utilisateur pour son journal d'audit.
- Testé de bout en bout (`tests/test_agent.py`) : enrôlement, commit à travers l'Agent, refus d'un client sans certificat ou avec un certificat d'Agent, jeton réutilisé, nœud injoignable.

### Le dépôt `.vmgit/` : le modèle de données de Git

Chaque VM versionnée possède un dépôt `.vmgit/`, organisé comme `.git/` :

```
/var/lib/vmhub/debian-lab/.vmgit/
├── HEAD                    → ref: refs/heads/main
├── config                  → remotes, options
├── refs/
│   ├── heads/
│   │   ├── main            → a3f2c1…   (identifiant du commit)
│   │   └── test-nginx      → 9b7e04…
│   └── tags/
│       └── v1              → 5d81aa…
├── commits/
│   └── a3f2c1….json        → parent(s), auteur, date, message, objet disque
├── objects/
│   ├── a3f2c1….qcow2       → disque figé du commit (lecture seule)
│   └── 9b7e04….qcow2
└── worktree/
    └── main.qcow2          → disque actif de la branche courante
```

- **Chaque commit est identifié par un hash** (SHA-256 de ses métadonnées : parent, auteur, date, message, empreinte du disque).
- **Une branche n'est qu'un fichier qui contient un hash.** Créer une branche coûte presque rien.
- **`HEAD` indique la branche courante**, exactement comme dans Git.
- Les fichiers d'objets sont en lecture seule : un commit n'est jamais modifié après sa création.

### Commits et branches : les chaînes qcow2

Un disque qcow2 peut s'appuyer sur un **disque parent** (*backing file*) : il ne stocke que les différences. Une suite de disques chaînés correspond exactement à une suite de commits.

```
base.qcow2 ← c1.qcow2 ← c2.qcow2 ← [tête active de main]
                 ↖
                  c3.qcow2 ← [tête active de test-nginx]
```

| Commande | Action réelle |
|---|---|
| `commit` | Le disque actif est figé en lecture seule et devient un commit. Un nouveau disque actif vide est créé au-dessus (`qemu-img create -f qcow2 -b <parent> -F qcow2`). |
| `commit --live` | Snapshot externe à chaud via l'API libvirt (disque seul, atomique, système de fichiers figé si l'agent invité est présent) : la VM continue sur un nouveau disque, l'ancien devient le commit par un lien physique (sans copie). À l'arrêt de la VM, la chaîne est remise en forme (les parents pointent sur les objets figés). Validé sur une vraie VM dans la CI. |
| `branch` | Nouveau disque actif créé à partir du commit courant. |
| `checkout` | VM arrêtée : remplacement du disque dans la définition libvirt par le disque actif de la branche (environ 0,05 s). Refusé s'il y a des changements non commités, sauf avec `--force`. Sur la branche courante, `checkout --force <branche>` abandonne ses changements non commités (retour au dernier commit, comme `git checkout -f`). |
| `fork` | Nouvelle VM libvirt dont le disque s'appuie sur un commit existant. |
| `gc` | *(non réalisé, V3)* Fusion des couches intermédiaires (`qemu-img commit` / `rebase`). |

La logique de branches n'existe pas dans libvirt : **elle est entièrement implémentée par VMHub**.

### Diff du contenu des VM

`vmgit diff` compare deux commits (`vmgit diff A B`), un commit et la copie de travail (`vmgit diff A`), ou montre les changements non commités (`vmgit diff`). Il s'exécute sur le nœud qui héberge les disques (libguestfs, paquet `python3-guestfs`) ; l'interface l'affiche pour chaque commit par rapport à son parent. Testé sur un vrai système de fichiers ext4 dans la CI.

Le moteur de diff ouvre deux commits **en lecture seule** avec libguestfs, sans démarrer la VM. Il parcourt les deux systèmes de fichiers, compare taille, date et empreinte, puis produit un diff ligne à ligne pour les fichiers texte.

```
vmgit diff main test-nginx
 + /etc/nginx/nginx.conf
 + /usr/sbin/nginx
 ~ /etc/passwd            (+1 ligne : www-data)
 - /var/www/html/index.debian.html
```

### Push / pull entre nœuds et fork (en place)

- **`push` / `pull`** : comme Git, seuls les commits absents de la destination voyagent, chacun avec son disque figé (une couche qcow2). À l'arrivée, l'en-tête de chaque couche est rattaché aux objets du nœud de destination, le disque est vérifié (`qemu-img check`), puis la branche avance. Si la VM n'existe pas sur la destination, elle y est **créée** à partir de la définition d'origine, avec un nouvel UUID mais les **mêmes adresses MAC** : c'est une migration, et l'invité garde ainsi son réseau même si sa configuration est liée à la MAC (cas des images cloud). Un `fork`, lui, crée une seconde VM sur le même nœud : ses adresses MAC sont renouvelées, comme toute MAC déjà prise sur le nœud de destination. Les réseaux des nœuds attribuent l'adresse IP **selon la MAC** (option dnsmasq `dhcp-ignore-clid`, posée par `install.sh agent` sur le réseau `default` et à la création d'un réseau) : sans elle, une VM et son fork, qui ont le même `machine-id`, recevaient la même adresse.
- **Refus** : branche qui a divergé sur la destination (sauf `--force`, réservé aux admins dans l'API), VM en marche ou changements non commités sur la destination.
- Entre hyperviseurs, c'est le **Server qui relaie les couches** d'un Agent à l'autre à travers WireGuard (`POST …/push`) : les Agents n'ont pas besoin de se faire confiance entre eux. En ligne de commande, `vmgit remote add` / `push` / `pull` fonctionnent avec le dossier de dépôts d'un autre nœud. `clone` (`vmgit clone`, `POST …/clone`) copie d'un coup toutes les branches et les tags d'une VM vers un nœud où elle n'existe pas : chaque couche ne voyage qu'une fois, et la branche courante de la source devient celle de la copie.
- **`fork`** : copie instantanée d'une VM sur le même nœud. Les disques figés sont **partagés par liens physiques** (aucune copie) ; la nouvelle VM a son propre disque de travail et sa propre définition, puis évolue séparément. Limite : un fork dépend des disques figés de sa VM d'origine, comme un *linked clone*.
- Validé de bout en bout : deux Agents en TLS mutuel (push complet, push incrémental, fork) et fork sur une vraie VM libvirt dans la CI.

---

## 5. Composants réutilisés / développés

| Composant | Statut | Rôle |
|---|---|---|
| KVM / QEMU | Réutilisé | Hyperviseur |
| libvirt + `libvirt-python` | Réutilisé | Pilotage des VM, stockage, réseaux, snapshots à chaud, mesures des VM |
| `qemu-img` | Réutilisé | Création et manipulation des disques qcow2 |
| libguestfs | Réutilisé | Lecture des systèmes de fichiers (diff), écriture de la configuration cloud-init dans les disques |
| Images cloud Ubuntu et Debian, cloud-init | Réutilisé | Modèles de VM et leur configuration au premier démarrage |
| noVNC 1.5.0 | Réutilisé | Affichage de l'écran des VM dans le navigateur (copie dans `vmhub/server/static/novnc/`, licence MPL 2.0) |
| `websockets` | Réutilisé | Relais WebSocket du Server vers l'Agent (console) |
| FastAPI, Typer, SQLite | Réutilisé | Frameworks et stockage |
| WireGuard, Caddy | Réutilisé | Tunnel chiffré entre les machines, HTTPS |
| VMHub Server (API, inventaire, supervision et alertes, administration, MFA) | Développé | Plateforme centrale |
| VMHub Agent (API Agent, enrôlement, mTLS, remontée d'état) | Développé | Pilotage de chaque hyperviseur |
| Moteur de versions (commits à froid et à chaud, branches, tags, checkout, fsck) | Développé | Cœur du versioning |
| Format de dépôt `.vmgit/` (HEAD, refs, commits, objects) | Développé | Modèle de données inspiré de Git |
| Exécutable `vmgit` et sous-commandes externes `vmgit-*` | Développé | Interface en ligne de commande |
| Moteur de diff de systèmes de fichiers | Développé | Comparaison du contenu des VM |
| Gestion des VM, modèles, stockage, réseaux | Développé | Fonctions « à la Proxmox » |
| Remotes (push / pull / fork) | Développé | Multi-hyperviseur |
| Pull requests, CI, chaos, bisect, hooks | Non réalisé (V3) | Collaboration et qualité |
| Rewind, VM éphémères | Non réalisé (V3) | Fonctionnalités avancées |
| Interface web | Développé | Tableau de bord, supervision, versions et graphe, stockage, réseaux, modèles, administration |
| Rôles, verrous, journal d'audit | Développé | Sécurité et traçabilité |

---

## 6. Installation et lancement

> L'infrastructure du groupe (serveur Oracle Cloud, `node-01` et `node-02` en VM Hyper-V, WireGuard) et son installation pas à pas sont décrites dans **[docs/INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md)**.

### Installation en une commande (recommandé)

Sur Ubuntu / Debian, depuis une copie du dépôt (ou avec `--wheel` et le paquet construit par `pip wheel --no-deps -w dist .`) :

```bash
# hyperviseur : KVM, libvirt, libguestfs, VMHub, service vmhub-agent, et enrôlement si un jeton est fourni
sudo deploy/install.sh agent --server https://vmhub.example.org --token <jeton> --name node-01 --address 10.10.0.11:8443

# serveur : VMHub Server et son service (à publier ensuite en HTTPS, voir deploy/Caddyfile.example)
sudo deploy/install.sh server --url https://vmhub.example.org
```

Relancer la même commande **met VMHub à jour** sans toucher aux comptes, aux dépôts de VM, aux clés ni à la configuration. Les commandes `vmgit`, `vmhub-agent` et `vmhub-server` sont ensuite disponibles partout. Le script est testé à chaque pull request dans la CI : installation d'un hyperviseur, deuxième passage, puis une vraie VM versionnée et démarrée par l'utilisateur `vmhub`.

### Sur un hyperviseur (Agent + vmgit)

Prérequis :

- Une machine **Linux x86_64** avec virtualisation matérielle activée (KVM ne fonctionne pas sous macOS ni Windows)
- KVM, QEMU, libvirt (`libvirtd` actif), `qemu-img`, libguestfs
- Python 3.11+
- Un utilisateur membre des groupes `libvirt` et `kvm`

```bash
# Debian / Ubuntu
sudo apt install qemu-kvm libvirt-daemon-system libvirt-dev \
                 qemu-utils libguestfs-tools python3-guestfs python3-venv
sudo usermod -aG libvirt,kvm "$USER"

# Vérification
virsh -c qemu:///system list --all
```

```bash
git clone git@github.com:Zeykouille/VMHub.git
cd VMHub
python3 -m venv .venv --system-site-packages   # pour accéder à guestfs
source .venv/bin/activate
pip install -e ".[agent]"

vmgit --help                                    # la commande est disponible partout
vmhub-agent enroll --server https://<serveur> --token <jeton à usage unique> --name node-01 --address 10.10.0.11:8443
sudo -u vmhub vmhub-agent template-fetch ubuntu-24.04   # modèle de VM, empreinte vérifiée
```

### Pour développer (macOS ou Linux, sans KVM)

Le dépôt `.vmgit/`, la commande `vmgit` et les tests unitaires fonctionnent sans KVM ni libvirt :

```bash
git clone git@github.com:Zeykouille/VMHub.git && cd VMHub
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

vmgit --help
pytest             # tests unitaires
ruff check .       # linter (lancé aussi par la CI sur chaque pull request)
```

### Sur le serveur (Server)

Prérequis : Linux (x86_64 ou **ARM64**), Python 3.11+. KVM n'est **pas** nécessaire.

```bash
pip install -e ".[server]"
vmhub-server init          # crée la base et le compte administrateur
vmhub-server run
```

### Configuration

Le Server se configure avec `/etc/vmhub/server.env` (modèle : [deploy/server.env.example](deploy/server.env.example) ; aucun secret dedans). L'Agent garde sa configuration dans `/var/lib/vmhub-agent/agent.json`, écrit à l'enrôlement, avec sa clé et son certificat dans `/var/lib/vmhub-agent/pki/`. **Aucun mot de passe, jeton, certificat ou clé n'est versionné** : tout est généré sur chaque machine.

---

## 7. Utilisation

### Aide de la CLI

```
$ vmgit --help
usage: vmgit <commande> [options]

Commandes de base
   init        Met une VM sous contrôle de version
   status      Branche courante et changements non commités
   start/stop  Démarre ou arrête la VM (stop --force : coupure immédiate)
   commit      Enregistre l'état de la VM
   branch      Liste, crée ou supprime des branches
   checkout    Bascule la VM sur une branche ou un commit
   log         Affiche l'historique (--graph --all : arbre de toutes les branches)
   diff        Compare le contenu de deux commits
   tag         Pose un nom sur un commit
   fsck        Vérifie l'intégrité des disques et des branches

Collaboration
   remote      Gère les nœuds distants
   push        Envoie une branche vers un autre nœud
   pull        Récupère une branche depuis un autre nœud
   clone       Copie une VM versionnée (branches et tags)
   fork        Crée un clone instantané d'une VM

Qualité et temps
   ci          Lance les tests de la VM                          (non réalisé, V3)
   bisect      Trouve le commit qui a cassé la CI                (non réalisé, V3)
   rewind      Revient à un instant passé                        (non réalisé, V3)
   run         Lance une VM éphémère depuis un commit            (non réalisé, V3)
```

### Essayer sans KVM (macOS ou Linux)

L'hyperviseur **simulé** permet de manipuler de vrais disques qcow2 sans KVM : seul l'état de la VM (allumée, disque utilisé) est simulé. Il faut `qemu-img` et `qemu-io` (`brew install qemu` ou `apt install qemu-utils`).

```bash
mkdir /tmp/demo && cd /tmp/demo
qemu-img create -f qcow2 debian-lab.qcow2 1G            # un disque de VM
vmgit init debian-lab repo --hypervisor simulation --disk debian-lab.qcow2
cd repo

vmgit branch test-maj && vmgit checkout test-maj
qemu-io -c "write -P 0xab 0 1M" .vmgit/worktree/test-maj.qcow2   # la « VM » écrit sur son disque
vmgit status                                            # changements non commités
vmgit commit -m "Mise à jour risquée"

qemu-io -c "write 0 1M" .vmgit/worktree/test-maj.qcow2
vmgit checkout main                                     # refusé : changements non commités
vmgit checkout main --force                             # abandonne les changements
vmgit log --oneline
vmgit fsck                                              # vérifie disques et branches
cat .vmgit/logs/audit.jsonl                             # journal : réussites et refus
```

Sur un nœud KVM, la même chose fonctionne avec une vraie VM libvirt (`--hypervisor libvirt`, le défaut) : `init` récupère le disque de la VM, et `checkout` modifie sa définition libvirt. `checkout` demande une VM arrêtée ; `commit --live` enregistre une VM en marche.

### Interface web et API (en place)

Après connexion (mot de passe + MFA), l'onglet **Versions** d'une VM affiche le **vrai dépôt `.vmgit/`** : historique de toutes les branches avec le graphe, tags, chaîne de disques qcow2 réelle de chaque commit (avec la taille de chaque couche), et le journal d'audit de la VM. Les boutons **Commit**, **Checkout**, **Nouvelle branche** et **Poser un tag** appellent l'API ; avec l'hyperviseur simulé, **Simuler une écriture** écrit 1 Mo dans le disque, comme le ferait la VM.

**En direct** : la page s'abonne à `GET /api/events` (Server-Sent Events). Chaque changement réussi fait à travers le Server (commit, checkout, branche, tag, push, clone, fork, démarrage, création ou suppression de VM) est diffusé aux autres navigateurs ouverts : le graphe se met à jour seul et un message indique qui a fait quoi. Un changement fait directement sur un nœud avec `vmgit` n'est pas diffusé : il apparaît au prochain rechargement.

Routes d'une VM, sous `/api/nodes/{nœud}/vms/{vm}` (abrégé `…`) :

| Route | Rôle minimum | Effet |
|---|---|---|
| `GET /api/vms` | Lecteur | VM versionnées de tous les nœuds et leur état ; nœud injoignable signalé |
| `GET …` | Lecteur | Historique, branches, tags, changements non commités |
| `GET …/commits/{id}/layers` | Lecteur | Chaîne qcow2 du commit et taille de chaque couche |
| `GET …/diff?rev_from=…&rev_to=…` | Lecteur | Fichiers ajoutés / modifiés / supprimés dans la VM (libguestfs, sur le nœud) |
| `GET …/audit` | Lecteur | Journal d'audit de la VM |
| `POST …/start` · `POST …/stop` | Développeur | Démarrer · arrêter (propre, ou `force`) |
| `POST …/commit` | Développeur | Commit (à chaud avec `live`) |
| `POST …/checkout` | Développeur (Admin avec `force`) | Checkout ; refusé (409) s'il y a des changements non commités |
| `POST …/branches` · `DELETE …/branches/{nom}` | Développeur · Admin | Créer · supprimer une branche |
| `POST …/tags` | Développeur | Poser un tag |
| `POST …/fork` | Développeur | Copie instantanée sur le même nœud |
| `POST …/push` | Développeur (Admin avec `force`) | Envoie une branche vers un autre nœud (seules les couches manquantes) |
| `POST …/clone` | Développeur | Copie toute la VM (branches, tags) sur un autre nœud où elle n'existe pas |
| `POST …/simulate-write` | Développeur | Hyperviseur simulé uniquement |

Chaque refus de droits est journalisé dans l'audit du Server ; chaque opération sur une VM, réussie ou refusée, dans l'audit de la VM.

**Stockage et réseaux (en place)** : les onglets **Stockage** et **Réseaux** affichent les vrais pools et réseaux libvirt de chaque nœud, à travers son Agent.

| Route | Rôle minimum | Effet |
|---|---|---|
| `GET /api/storage` | Lecteur | Pools de tous les nœuds : type, chemin, occupation, nombre de volumes |
| `GET /api/nodes/{nœud}/pools/{pool}/volumes` | Lecteur | Volumes d'un pool : format, taille, espace occupé |
| `POST /api/nodes/{nœud}/pools` | Admin | Crée un pool de type dossier (`/var/lib/libvirt/pools/<nom>`), démarré automatiquement |
| `GET /api/networks` | Lecteur | Réseaux de tous les nœuds : mode (NAT / isolé), sous-réseau, pont, état |
| `POST /api/nodes/{nœud}/networks` | Admin | Crée un réseau NAT ou isolé (sous-réseau privé /16 à /28, DHCP), démarré automatiquement |
| `POST /api/nodes/{nœud}/networks/{nom}/start` · `…/stop` | Admin | Démarre · arrête un réseau ; l'arrêt est refusé si une VM en marche l'utilise |

Chaque création, démarrage ou arrêt est journalisé dans l'audit du Server, réussi ou en erreur. Les erreurs de libvirt sont traduites en messages clairs (nom invalide, sous-réseau public ou qui chevauche un réseau existant, réseau utilisé…). Un nœud injoignable est signalé sans bloquer les autres.

**Créer une VM depuis un modèle (en place)** : chaque nœud a son catalogue de modèles, des images cloud officielles téléchargées une fois et **vérifiées avec l'empreinte publiée par l'éditeur** (`sudo -u vmhub vmhub-agent template-fetch ubuntu-24.04`, `debian-12` ou `debian-13`). Depuis l'interface (bouton **Nouvelle VM** ou **Modèles de VM**), on choisit le nœud, le modèle, les vCPU, la mémoire, la taille du disque, le réseau le **mot de passe du compte (obligatoire)** et, si on veut, une clé SSH. Le compte de connexion du modèle (`ubuntu` ou `debian`) est affiché dans le formulaire, puis dans les onglets Résumé et Console de la VM. En une dizaine de secondes sur `node-01` :

1. le modèle est copié en disque autonome et agrandi ;
2. la configuration cloud-init (nom, clés SSH, réseau en DHCP reconnu par le **nom** de l'interface et non par son adresse MAC) est écrite **dans le disque** avec libguestfs : aucun disque de configuration à garder branché, et la VM garde son réseau après un `push` ou un `fork` ;
3. la VM est définie dans libvirt (virtio, VNC local uniquement) ;
4. **`vmgit init` automatique** : le disque devient le commit initial, la VM est versionnée dès sa création.

Les clés SSH installées dans chaque VM sont celles du fichier `/var/lib/vmhub-agent/authorized_keys` du nœud, plus celle donnée à la création.

| Route | Rôle minimum | Effet |
|---|---|---|
| `GET /api/templates` | Lecteur | Modèles de tous les nœuds (nom, taille, empreinte vérifiée) |
| `POST /api/nodes/{nœud}/vms` | Admin | Crée une VM depuis un modèle, versionnée, éventuellement démarrée |
| `DELETE /api/nodes/{nœud}/vms/{vm}` | Admin | Supprime la VM et tout son historique (disques de chaque commit) ; refusé si elle tourne, sauf avec `force` |

Les erreurs sont claires et rien n'est laissé à moitié : nom déjà pris, modèle absent du nœud, réseau inconnu ou arrêté, ressources hors limites, clé SSH invalide. En cas d'échec, la définition libvirt et le disque temporaire sont retirés. Chaque création et suppression est journalisée dans l'audit du Server, et la création aussi dans l'audit de la VM.

**Supervision (en place)** : chaque Agent remonte les mesures de son nœud (CPU, mémoire, disque, débit réseau, charge, durée de fonctionnement, lus dans `/proc`) et de ses VM (état, vCPU, mémoire, CPU, adresse IP, trafic réseau, lus dans libvirt). Le tableau de bord et la page de chaque nœud se mettent à jour **toutes les 10 secondes**, avec un graphique du CPU et de la mémoire. Le Server garde un **historique court en mémoire** (60 relevés, soit 10 minutes) et écrit une **alerte dans son journal d'audit** quand un nœud devient injoignable puis revient (`alerte.noeud`), ou quand le disque d'un nœud dépasse 90 % puis repasse sous 85 % (`alerte.disque`), une seule fois par changement d'état.

| Route | Rôle minimum | Effet |
|---|---|---|
| `GET /api/events` | Lecteur | Flux SSE des changements faits sur les VM à travers le Server (graphe en direct) |
| `GET /api/stats` | Lecteur | Mesures en direct de tous les nœuds et de leurs VM, état (en ligne / injoignable) et historique court |

**Console (en place)** : onglet **Console** d'une VM en marche. Le navigateur affiche l'écran avec noVNC ; le flux suit le chemin navigateur → Server (WebSocket, session complète, rôle Développeur, origine vérifiée) → Agent (WebSocket en TLS mutuel, à travers WireGuard) → VNC de la VM sur `127.0.0.1` du nœud. Chaque ouverture est journalisée (`console`, ou `refusé` avec la raison). Boutons « Ctrl+Alt+Suppr » et « Reconnecter ».

**Mot de passe des VM (console)** : les images cloud n'ont pas de mot de passe (connexion par clé SSH seulement), on ne peut donc pas se connecter depuis la console sans en définir un. Deux façons : à la création (champ obligatoire, posé par cloud-init sur le compte du modèle, `ubuntu` ou `debian`), ou sur une VM existante **arrêtée**, onglet Console → **Définir le mot de passe** (rôle Développeur). Le mot de passe est haché par le Server (SHA-512, le format de `/etc/shadow`) ; seul le haché voyage jusqu'au nœud, où il est écrit dans `/etc/shadow` du disque actif avec libguestfs : la VM a alors des changements non commités. SSH reste réservé aux clés (`ssh_pwauth: false`). Chaque changement est journalisé (`vm.mot-de-passe`, avec le compte), jamais le mot de passe. **Pour se connecter**, la VM étant en clavier américain, un mot de passe tapé sur un clavier AZERTY arrive faux (a et q, z et w, m, chiffres) : le taper dans le champ « Texte à taper dans la VM » de la console, qui envoie chaque caractère tel quel (Maj comprise), puis Entrée.

| Route | Rôle minimum | Effet |
|---|---|---|
| `WebSocket /api/nodes/{nœud}/vms/{vm}/console` | Développeur | Flux VNC de la VM (protocole RFB) ; fermé avec un code et une raison si la VM est arrêtée, le rôle insuffisant, l'origine étrangère ou le nœud injoignable |

---

## 8. Sécurité et traçabilité

### Rôles

| Rôle | Droits |
|---|---|
| **Lecteur** | Consultation : tableau de bord, supervision, versions, `diff`, journaux des VM, stockage, réseaux, modèles |
| **Développeur** | + démarrer / arrêter les VM, console, mot de passe des VM, `commit`, `branch`, `tag`, `checkout`, `fork`, `push` |
| **Admin** | + créer / supprimer des VM, créer des pools et des réseaux, démarrer / arrêter un réseau, supprimer une branche, `checkout --force`, `push --force`, comptes, sessions, enrôlement et retrait des nœuds |

Les rôles sont vérifiés par le Server à chaque appel ; chaque refus est journalisé avec le compte et l'adresse IP.

### Connexion et double authentification (en place)

- Comptes créés par un administrateur, avec un **lien d'activation à usage unique** (30 minutes) : personne ne choisit le mot de passe d'un autre.
- Mot de passe de 12 caractères minimum, stocké avec **scrypt** (sel aléatoire).
- **Double authentification obligatoire (TOTP)** : QR code à scanner avec une application d'authentification, code à 6 chiffres à chaque connexion, refus de la réutilisation d'un code.
- **8 codes de secours** à usage unique, affichés une seule fois, stockés sous forme d'empreinte.
- **Blocage 15 minutes** après 5 échecs pour un compte (20 pour une adresse IP).
- Sessions dans des cookies `HttpOnly`, `Secure`, `SameSite=Strict`, d'une durée de 8 heures ; jetons stockés sous forme d'empreinte.
- Vérification de l'origine des formulaires (protection CSRF), en-têtes de sécurité (CSP, HSTS, `X-Frame-Options`).
- Chaque connexion, refus, blocage et action d'administration est écrit dans le journal d'audit, avec l'adresse IP réelle du client.
- Prévu : clés d'accès (passkeys / WebAuthn) en plus du TOTP.

### Page d'administration (en place, rôle Admin)

| Onglet | Contenu | Actions |
|---|---|---|
| **Comptes** | Rôle, état, double authentification, codes de secours restants, création, **dernière connexion** (date et IP), échecs récents, blocage | Créer un compte (lien d'activation affiché une seule fois), changer le rôle, réinitialiser (téléphone perdu), désactiver / réactiver, débloquer |
| **Sessions actives** | Compte, état (connecté ou en attente du code), IP, ouverture, expiration, session en cours | Fermer une session, fermer toutes les sessions d'un compte |
| **Journal d'audit** | Connexions, refus, blocages, actions d'administration | Filtres par compte, résultat et action |
| **Nœuds** | Hyperviseurs, état, adresse, empreinte du certificat | Créer un jeton d'enrôlement, retirer un nœud |

Garde-fous : un admin ne peut ni se désactiver, ni se retirer le rôle admin, ni réinitialiser son propre compte ; le **dernier admin actif** ne peut jamais être retiré ; changer le rôle de quelqu'un ferme ses sessions ; les liens d'activation et jetons ne sont jamais journalisés. Chaque action est vérifiée côté Server et écrite dans le journal d'audit.

### Opérations sensibles

- **Confirmation explicite** pour les opérations destructrices : suppression d'une VM (il faut taper son nom), `checkout --force` (réservé aux admins).
- **Refus du `checkout`** si la VM contient des changements non commités, comme Git (`--force` requis).
- **Verrou par VM** : deux opérations ne peuvent pas modifier la même VM en même temps.
- **Vérification de l'intégrité** des disques qcow2 (`qemu-img check`) à chaque import ou réception de disque, et à la demande avec `vmgit fsck`.
- Ouverture des disques **en lecture seule** pour le diff.
- **Modèles de VM vérifiés** : une image n'est acceptée que si son empreinte correspond à celle publiée par l'éditeur.
- **Rien à moitié** : si la création d'une VM échoue, sa définition libvirt et son disque temporaire sont retirés.
- **Diff sans secret** : les fichiers sensibles de la VM (`/etc/shadow`, `/etc/gshadow`, clés privées SSH et TLS, configuration cloud-init qui contient le mot de passe haché) apparaissent comme ajoutés, modifiés ou supprimés, mais leur contenu n'est jamais lu ni affiché.

### Sécurité réseau

- Seul le serveur est exposé sur Internet, en HTTPS uniquement.
- Server ↔ Agents : tunnel WireGuard **et** TLS mutuel. Un Agent n'accepte que les ordres signés par le serveur qui l'a enrôlé.
- libvirt, VNC et les API des Agents ne sont **jamais** exposés directement.
- Le détail est dans [docs/INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md).

### Absence de secrets dans le dépôt (vérifiée le 12 décembre 2026)

Aucun secret n'est versionné : la configuration du Server (`deploy/server.env.example`) n'en contient pas, les comptes et les sessions sont dans la base SQLite du serveur, et les clés WireGuard, la CA interne et les clés des Agents sont générées sur chaque machine et n'en sortent jamais. Le `.gitignore` exclut `.env`, `*.key`, `*.pem`, `id_*`, `config/wireguard/*.conf` et les bases SQLite.

La vérification porte sur **tout l'historique Git** (toutes les branches), pas seulement sur la dernière version :

| Contrôle | Résultat |
|---|---|
| Fichiers sensibles ajoutés un jour (`.env`, `.key`, `.pem`, `.conf`, `id_rsa`, `.sqlite`…) | aucun |
| Clés privées (`BEGIN … PRIVATE KEY`), clés WireGuard (`PrivateKey =`) | aucune |
| Jetons GitHub, AWS, Anthropic, OpenAI, Slack, JWT | aucun |
| Mots de passe ou jetons écrits en clair dans le code | aucun (les tests génèrent leurs secrets TOTP à l'exécution) |
| Adresses IP publiques | uniquement `203.0.113.0/24`, une plage réservée à la documentation (RFC 5737), dans les journaux d'exemple anonymisés |
| Secrets GitHub Actions | aucun (la CI n'en a pas besoin) |

Commandes utilisées (reproductibles) :

```bash
git log --all --diff-filter=A --name-only --format= | sort -u | grep -Ei '\.(env|key|pem|conf|p12|sqlite|db)$|id_rsa|id_ed25519'
git log --all -p | grep -nE 'BEGIN [A-Z ]*PRIVATE KEY|PrivateKey *= *[A-Za-z0-9+/]{40,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|sk-(ant-)?[A-Za-z0-9_-]{20,}|xox[baprs]-|eyJ[A-Za-z0-9_-]{20,}\.'
```

### Journal d'audit

Chaque action est enregistrée au format JSON Lines : qui, quoi, quand, sur quel nœud et quelle VM, avec quel résultat.

Des **extraits réels** du journal du Server et du journal d'une VM sont dans [docs/examples/](docs/examples/README.md) (adresses IP anonymisées). Lignes réelles du 12 décembre (format exact, IP anonymisées) :

```json
{"ts":"2026-12-12T14:54:54Z","user":"bastien","action":"vm.suppression","result":"ok","ip":"203.0.113.10","node":"srv-oracle","target":"vmhub-demo"}
{"ts":"2026-12-12T12:14:32Z","user":"admin-cli","action":"agent.jeton","result":"ok","target":"node-01"}
{"ts":"2026-12-12T12:14:33Z","user":null,"action":"agent.enrolement","result":"ok","ip":"203.0.113.20","node":"node-01","address":"10.10.0.11:8443"}
```

Les refus ont la même forme, avec `"result":"refusé"` et la raison (`"reason":"rôle dev insuffisant (minimum : admin)"`) ; les alertes de supervision sont écrites sous les actions `alerte.noeud` et `alerte.disque`.

---

## 9. Tests

**238 tests** (`pytest`), lancés par la CI GitHub Actions à chaque pull request :

| Job CI | Contenu |
|---|---|
| Lint (`ruff`) | Style et erreurs courantes |
| Tests (Python 3.11, 3.12, 3.13) | Tous les tests sans KVM (232 réussis, 6 ignorés faute de KVM) : dépôt `.vmgit/`, chaînes qcow2 réelles avec l'hyperviseur simulé, CLI, Server (connexion, MFA, rôles, administration), API, Agent en **TLS mutuel réel** (enrôlement, refus), push / pull / fork entre deux Agents, stockage, réseaux, création de VM, supervision et alertes, console (relais WebSocket de bout en bout à travers un vrai Agent) |
| Intégration libvirt (vraie VM KVM) | 9 tests avec un vrai libvirt et libguestfs sur le runner (ignorés ailleurs) : VM démarrée, commit à chaud, fork, diff sur un vrai système de fichiers ext4, réseau et pool réels |
| Installation d'un nœud | `deploy/install.sh agent` sur une machine neuve, deuxième passage (mise à jour), puis une vraie VM versionnée et démarrée par l'utilisateur `vmhub` |

| Fichier | Ce qu'il vérifie |
|---|---|
| `test_repository.py`, `test_versioned_vm.py`, `test_graph.py`, `test_cli.py` | Cœur du versioning : commits, branches, tags, checkout, refus, références corrompues, `fsck`, graphe, CLI |
| `test_server.py`, `test_admin.py`, `test_api.py` | Connexion, TOTP, codes de secours, blocages, CSRF, comptes et sessions, rôles de l'API, journal |
| `test_agent.py`, `test_transfer.py` | Enrôlement, TLS mutuel, jeton à usage unique, nœud injoignable, push complet et incrémental, fork |
| `test_resources.py`, `test_provision.py`, `test_monitoring.py` | Stockage, réseaux, modèles (empreinte refusée), création et suppression de VM, supervision et alertes |
| `test_console.py` | Console : relais navigateur → Server → Agent (TLS mutuel réel) → VNC, refus (sans session, rôle Lecteur, autre origine), VNC injoignable |
| `test_diff_sensible.py` | Fichiers sensibles (`/etc/shadow`, clés privées) : le diff signale le changement sans jamais montrer le contenu |
| `test_passwords.py` | Mot de passe des VM : hachage SHA-512 crypt, `/etc/shadow`, cloud-init, API |
| `test_events.py` | Mises à jour en direct (SSE) : quels changements sont diffusés, et à qui |
| `test_libvirt.py`, `test_diff.py`, `test_resources_libvirt.py` | Vrai libvirt et vrai système de fichiers (job dédié) |

**Tests d'erreurs** : référence corrompue dans `.vmgit/`, chaîne qcow2 invalide, checkout refusé avec changements non commités, droits insuffisants (journalisés), Agent injoignable, jeton d'enrôlement réutilisé, client sans certificat, modèle dont l'empreinte ne correspond pas, sous-réseau qui chevauche un réseau existant, création de VM qui échoue sans rien laisser.

En plus de la CI, chaque fonctionnalité a été essayée sur `node-01` et `node-02` avant d'être déployée (voir les pull requests).

**Tests de bout en bout du 13 décembre** (version rendue, Server → Agents en TLS mutuel, vrais hyperviseurs) :

| Scénario | Résultat |
|---|---|
| Création d'une VM Debian 13 avec mot de passe | Prête en ~10 s, adresse IP en 11 s |
| Connexion par la console avec un mot de passe contenant `a`, `z`, des chiffres et `!` (touches envoyées comme le champ « Texte à taper dans la VM ») | Connexion réussie, commande exécutée (capture de l'écran de la VM) |
| `push` de `node-01` vers `node-02`, puis démarrage | IP obtenue en 11 s, même MAC (#63) |
| `clone` de `node-01` vers `node-02` | IP obtenue en 11 s |
| `checkout --force` sur la branche courante | Refusé sans `--force`, changements abandonnés avec |
| Deux commits à chaud, arrêt, remise en forme, redémarrage | `fsck` vide ; fichiers écrits avant chaque commit présents dans la VM |
| `fork`, VM d'origine et fork allumés ensemble | Deux adresses IP distinctes |
| Suppression de VM | VM et dépôt retirés du nœud |

Ces essais ont trouvé trois défauts invisibles pour la CI (qui tourne en root), corrigés avant le rendu : commit à chaud et `fork` refusés par les droits des disques libvirt (#87), même adresse IP pour une VM et son fork (#88).

---

## 10. Limites connues

- **Pas de `merge` de branches** : fusionner deux systèmes de fichiers de façon fiable est un problème quasi insoluble (`cherry-pick` de fichiers était prévu à la place, en V3).
- Les **longues chaînes de commits** dégradent les performances disque ; `gc`, qui les fusionnerait, n'est pas réalisé.
- **Non réalisés** : vignettes de commit, et tout le niveau V3 (pull requests, CI de VM, tests de chaos, `bisect`, hooks, `--with-ram`, rewind, `stash`, `cherry-pick`, `gc`, VM éphémères).
- **Commit à chaud sans agent invité** : les modèles n'installent pas `qemu-guest-agent`, donc le système de fichiers n'est pas figé pendant le commit à chaud. Ce que la VM n'a pas encore écrit sur son disque (cache) n'est pas dans le commit : lancer `sync` dans la VM juste avant, ou commiter VM arrêtée.
- **Pas de suivi de progression** des opérations longues (push d'une grosse VM, création) : l'interface attend la fin de l'appel.
- Première version limitée à **un disque par VM**, au format qcow2.
- Le diff ne prend en charge que les systèmes de fichiers lisibles par libguestfs.
- **`node-01` et `node-02` sont deux VM Hyper-V du même PC**, avec KVM imbriqué : les performances sont inférieures à du KVM natif, et les deux nœuds tombent si le PC est éteint. C'est suffisant pour démontrer le multi-hyperviseur, pas pour de la haute disponibilité.
- **Stockage et réseaux en version simple** : pas de suppression de pool ou de réseau depuis l'interface, pools de type dossier uniquement.
- **Création de VM** : copie complète du modèle (pas de clone lié : `vmgit init` exige un disque autonome ; les copies instantanées se font ensuite avec `fork`), un seul disque par VM, modèles Ubuntu 24.04, Debian 12 et Debian 13 (pas d'Alpine : ses interfaces s'appellent eth0 et non en*, la configuration réseau commune ne s'y applique pas).
- **Console** : la VM est en clavier américain ; avec un autre clavier (AZERTY), le champ « Texte à taper dans la VM » envoie le texte tel quel (mot de passe, commande, copier-coller). Pas de redimensionnement de l'écran de la VM depuis le navigateur ; le VNC des VM est sans mot de passe (il n'est joignable que par le relais authentifié de l'Agent).
- **Supervision** : l'historique est relevé quand un écran de l'interface est ouvert, et gardé en mémoire (perdu au redémarrage du Server) ; pas d'alerte par e-mail, seulement dans le journal d'audit et à l'écran.
- Si le PC est éteint, l'interface reste en ligne mais n'a plus de nœud à piloter.

---

## 11. Feuille de route

Planning détaillé : **[docs/ROADMAP.md](docs/ROADMAP.md)**. Suivi des tâches : [tableau GitHub Projects](https://github.com/users/Zeykouille/projects/1) et jalons des issues. Règles de travail : **[CONTRIBUTING.md](CONTRIBUTING.md)**.

| Jalon | Dates | Contenu |
|---|---|---|
| **M0 — Mise en place** | 30 nov. → 1er déc. | `node-01` (VM Hyper-V + KVM imbriqué, en place le 12 déc.), serveur Oracle, WireGuard, squelette du projet, CI |
| **V1 — Socle** | 2 → 6 déc. | `init`, `commit`, `branch`, `checkout`, `log`, `diff`, `tag`, rôles, audit, CLI |
| **V2 — Plateforme** | 7 → 10 déc. | Server + Agent, enrôlement, tableau de bord, cycle de vie des VM, modèles, console, stockage, réseaux, supervision, `node-02`, graphe des versions, `push` / `pull` / `clone` / `fork` |
| **Gel des fonctionnalités** | 11 déc. | Corrections, documentation et vidéo uniquement |
| **Rendu final** | 11 → 13 déc. | README, bilan IA, vidéo |
| **V3 — Bonus** | si avance | Pull requests, CI de VM, `bisect`, `--with-ram` et rewind, hooks, chaos, `stash`, `cherry-pick`, `gc`, VM éphémères |

**Bilan au rendu :** M0, V1 et V2 sont réalisés, sauf les vignettes de commit. V3 n'a pas été commencé. `node-01` a pris du retard (le PC est resté sous Windows) : il a été monté le 12 décembre en VM Hyper-V, avec `node-02` à côté.

### Scénario de démonstration

Le déroulé minuté de la vidéo est dans **[docs/VIDEO.md](docs/VIDEO.md)** :

1. Tableau de bord : deux nœuds en ligne, supervision en direct.
2. Création d'une VM depuis un modèle Ubuntu, versionnée dès sa création, en une dizaine de secondes.
3. On la casse sur une branche, et `diff` montre les dégâts fichier par fichier.
4. `checkout main` : la VM est réparée en une fraction de seconde, le graphe et le chrono le montrent.
5. **Erreur volontaire** : un `checkout` avec des changements non commités est refusé et journalisé ; un compte Lecteur qui tente une action d'admin est refusé, avec une ligne dans le journal.
6. **Push** de la branche de `node-01` vers `node-02` (seules les couches manquantes partent), et la VM démarre sur `node-02`.

---

## 12. Équipe et contributions

Le projet a été réalisé par les quatre membres ensemble, en travaillant sur le même poste : cœur `vmgit`, VMHub Server et interface, VMHub Agent, remotes, console, supervision, création de VM, infrastructure, déploiements, documentation et tests. Les commits et les pull requests ont été poussés depuis le compte de Bastien ; chaque commit nomme les autres membres en co-auteurs (lignes `Co-authored-by`), et GitHub les compte dans les contributions de chacun.

| Membre | Compte GitHub | Parties réalisées |
|---|---|---|
| **Bastien** | `Zeykouille` | Cœur `vmgit` : dépôt `.vmgit/` et chaînes qcow2, `init`, `commit` (à froid et à chaud), `branch` / `checkout`, `log --graph`, `tag`, `diff`, `fsck` ; tests unitaires et d'API ; feuille de route et tableau GitHub Projects. Compte qui pousse les commits et fusionne les pull requests. |
| **Yanis** | `Yns-09` | Connexion et double authentification (MFA, codes de secours) ; rôles et page d'administration ; tableau de bord et pages des VM ; onglet « Versions » (graphe en direct, diff, chaîne qcow2, chronomètre du `checkout`) ; console noVNC ; maquette de l'interface ; déploiements et tests de bout en bout du 13 décembre ; modèles d'issues et de PR, `CONTRIBUTING.md` ; README, script de la vidéo, bilan IA. |
| **Alexis** | `AlexisPro91` | VMHub Agent ; enrôlement des nœuds (jeton à usage unique, certificats mTLS) ; cycle de vie des VM ; modèles de VM et mot de passe des VM ; stockage ; réseaux (IP attribuée selon la MAC) ; supervision ; infrastructure : serveur Oracle, WireGuard, Caddy, `node-01` et `node-02`, script d'installation et services systemd. |
| **Eliott** | `Kenyadu92` | Remotes : `remote add`, `push` / `pull`, `clone`, `fork` ; API du Server et client vers les Agents ; journal d'audit ; CI GitHub Actions (dont le job avec un vrai libvirt). |

Chaque membre prend la parole dans la vidéo (voir [docs/VIDEO.md](docs/VIDEO.md)).

---

## 13. Bilan des IA utilisées

### Par membre

| Membre | Outils et modèles utilisés | Nombre | Rôle de chaque outil | Agents et sous-agents : missions | Nombre d'exécutions | Dépenses réelles | Dépenses estimées |
|---|---|---|---|---|---|---|---|
| **Bastien** | Claude Code, modèle Claude Opus 5.5 (abonnement Claude Pro) | 1 outil, 1 modèle | Développement (code et tests), administration des serveurs et des nœuds, déploiement, documentation | Aucun sous-agent lancé (travail direct dans chaque session) | 16 sessions (détail : [docs/journal-ia.md](docs/journal-ia.md)) | 24 € (Claude Pro, 1 mois) | — |
| **Yanis** | Claude, modèle Claude Opus 5.5 (abonnement Claude Pro) | 1 | Connexion et double authentification, rôles et administration, interface web et console, déploiements et tests de bout en bout, documentation (README, script de la vidéo, bilan IA) | non disponible | une dizaine de sessions | 24 € (Claude Pro, 1 mois) | — |
| **Alexis** | Claude, modèle Claude Opus 5.5 (abonnement Claude Pro) | 1 | VMHub Agent et enrôlement des nœuds, gestion des VM (cycle de vie, modèles, stockage, réseaux, supervision), infrastructure (serveur Oracle, WireGuard, Caddy, nœuds, installation) | non disponible | une dizaine de sessions | 24 € (Claude Pro, 1 mois) | — |
| **Eliott** | Claude, modèle Claude Opus 5.5 (abonnement Claude Pro) | 1 | Remotes (`push`, `pull`, `clone`, `fork`), API du Server et client vers les Agents, journal d'audit, CI GitHub Actions | non disponible | une dizaine de sessions | 24 € (Claude Pro, 1 mois) | — |

### Total du groupe *(sans double comptage)*

| | Réel | Estimé |
|---|---|---|
| Abonnements | 96 € (4 × Claude Pro à 24 €) | — |
| Crédits et API | 0 € | — |
| Agents | 0 € (inclus dans les abonnements) | — |
| **Total** | **96 €** | — |

> Quatre abonnements individuels, un par membre : aucun n'est partagé, il n'y a donc pas de double comptage. Montants mensuels payés pendant le projet (30 novembre → 13 décembre). Détail des sessions de Bastien : [docs/journal-ia.md](docs/journal-ia.md).

Si une information n'est pas accessible, elle est indiquée « non disponible ».
