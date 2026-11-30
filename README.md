# 🐙 VMHub — le GitHub des machines virtuelles

> **TP final — Développement d'une solution basée sur KVM · Parcours B (composant alternatif)**
>
> VMHub apporte le modèle de Git aux machines virtuelles KVM : `commit`, `branch`, `checkout`, `diff`, mais aussi `push`/`pull` entre hyperviseurs, `fork`, pull requests, CI et retour dans le temps.

> 🚧 **Statut : projet en cours de développement.** Ce README décrit la cible du projet. Les sections marquées *(à venir)* seront complétées au fil de l'avancement.

📌 **Documents du projet :**
[Méthode de travail](CONTRIBUTING.md) ·
[Roadmap](docs/ROADMAP.md) ·
[Infrastructure](docs/INFRASTRUCTURE.md) ·
[Journal IA](docs/journal-ia.md)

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

libvirt sait faire des snapshots, mais ils sont **linéaires**, sans branches, sans diff de contenu, sans collaboration et sans relecture.

VMHub remplace et étend la gestion des snapshots de `virsh` / libvirt avec un vrai modèle de gestion de versions :

```bash
vmgit init debian-lab                  # met la VM sous contrôle de version
vmgit commit -m "Installation propre"
vmgit branch test-nginx
vmgit checkout test-nginx              # la VM bascule sur la branche
# ... on installe nginx, on casse des choses ...
vmgit commit -m "nginx configuré"
vmgit diff main test-nginx             # fichiers ajoutés / modifiés / supprimés DANS la VM
vmgit checkout main                    # retour à l'état propre en ~1 seconde
vmgit push serveur2 main               # envoi de la branche vers un autre hyperviseur
```

**Cas d'usage phare — salle de TP :** l'enseignant prépare une VM et la publie. Chaque étudiant la *forke* en une seconde, travaille sur sa branche, puis ouvre une *pull request*. L'enseignant voit le diff, les captures d'écran et le résultat des tests avant de valider.

---

## 2. Fonctionnalités

Les fonctionnalités sont organisées en **trois niveaux**. Un niveau n'est commencé que lorsque le précédent fonctionne de bout en bout.

| Niveau | Objectif |
|---|---|
| 🟢 **V1 — Socle** | Indispensable, doit fonctionner parfaitement |
| 🔵 **V2 — Plateforme** | La valeur ajoutée « GitHub pour VM » |
| 🟣 **V3 — Bonus** | Fonctionnalités avancées si le temps le permet |

### Module 1 — 🌳 vmgit (cœur du versioning)

| Fonctionnalité | Description | Niveau |
|---|---|---|
| `init` | Place une VM libvirt existante sous contrôle de version | 🟢 V1 |
| `commit` | Fige l'état du disque (à froid ou à chaud) | 🟢 V1 |
| `branch` / `checkout` | Crée une branche, fait basculer la VM dessus | 🟢 V1 |
| `log --graph` | Historique des commits sous forme d'arbre | 🟢 V1 |
| `diff` | Fichiers ajoutés / modifiés / supprimés entre deux commits, diff texte des fichiers de configuration | 🟢 V1 |
| `tag` | Nom fixe sur un commit (`v1`, `avant-maj`…) | 🟢 V1 |
| `commit --with-ram` | Sauvegarde aussi la mémoire : la VM reprend exactement où elle en était | 🔵 V2 |
| `stash` | Met de côté les changements non commités | 🟣 V3 |
| `cherry-pick <fichier>` | Récupère un fichier précis depuis un autre commit | 🟣 V3 |
| `gc` / `squash` | Fusionne les chaînes de disques trop longues | 🟣 V3 |

### Module 2 — ☁️ Remotes et multi-hyperviseur

| Fonctionnalité | Description | Niveau |
|---|---|---|
| `remote add` | Déclare un autre hyperviseur KVM | 🔵 V2 |
| `push` / `pull` | Envoie / récupère une branche (uniquement les couches manquantes) | 🔵 V2 |
| `clone` | Copie complète d'une VM versionnée depuis un remote | 🔵 V2 |
| `fork` | Clone instantané (*linked clone* qcow2) quasi gratuit en espace disque | 🔵 V2 |

### Module 3 — 🔀 Pull requests de VM

| Fonctionnalité | Description | Niveau |
|---|---|---|
| Ouverture d'une PR | Propose une branche à intégrer dans `main` | 🔵 V2 |
| Relecture | Diff des fichiers, captures d'écran avant / après, statut de la CI | 🔵 V2 |
| Validation | Approbation réservée aux rôles autorisés, puis la branche devient `main` | 🔵 V2 |

### Module 4 — ✅ CI pour VM

| Fonctionnalité | Description | Niveau |
|---|---|---|
| `.vmgit-ci.yml` | Tests lancés **dans la VM** à chaque commit (port ouvert, service actif, disque…) | 🔵 V2 |
| Statut sur le graphe | Commits affichés en vert / rouge | 🔵 V2 |
| Tests de chaos | Latence réseau, disque ralenti, CPU bridé injectés pendant la CI | 🟣 V3 |
| `bisect` | Trouve automatiquement le commit qui a cassé la CI | 🟣 V3 |
| Hooks `pre-commit` | Ex. : refuse un commit si la VM contient des clés privées ou des secrets | 🟣 V3 |

### Module 5 — ⏪ Machine à remonter le temps et bac à sable

| Fonctionnalité | Description | Niveau |
|---|---|---|
| Rewind | Commits automatiques avec RAM + barre de temps pour revenir en arrière | 🟣 V3 |
| `run --ephemeral` | VM jetable lancée depuis n'importe quel commit, détruite à l'arrêt | 🟣 V3 |

### Interface web

| Fonctionnalité | Niveau |
|---|---|
| Graphe des branches et commits mis à jour en direct | 🔵 V2 |
| Écran de la VM en direct dans le navigateur (noVNC) | 🔵 V2 |
| Vignette (capture d'écran) sur chaque commit, comparaison avant / après | 🔵 V2 |
| Chronomètre de chaque `checkout` | 🔵 V2 |
| Pages de pull requests et de résultats de CI | 🔵 V2 |

---

## 3. Architecture

```mermaid
flowchart TB
    subgraph Clients
        CLI["CLI vmgit<br/>(Typer)"]
        WEB["Interface web<br/>graphe · écran VM · PR · CI"]
    end

    API["API REST<br/>(FastAPI)<br/>authentification · rôles · audit"]

    subgraph Cœur["Cœur VMHub (développé)"]
        VCS["Moteur de versions<br/>commit · branch · checkout · gc"]
        DIFF["Moteur de diff<br/>inspection des disques"]
        REM["Remotes<br/>push · pull · fork"]
        CI["CI / chaos / bisect"]
        PR["Pull requests"]
    end

    subgraph Réutilisé["Composants réutilisés"]
        LV["libvirt"]
        QI["qemu-img"]
        GFS["libguestfs"]
        VNC["noVNC + websockify"]
    end

    REPO[("Dépôt .vmgit/<br/>HEAD · refs · objects")]
    DB[("SQLite<br/>utilisateurs · rôles · PR")]
    LOG[("Journal d'audit<br/>JSON Lines")]
    KVM["KVM / QEMU"]
    H2["Hyperviseur distant"]

    CLI --> API
    WEB --> API
    WEB -.-> VNC
    API --> VCS & DIFF & REM & CI & PR
    API --> LOG
    API --> DB
    PR --> DB
    VCS --> REPO
    VCS --> LV & QI
    DIFF --> GFS
    CI --> LV
    REM -- SSH --> H2
    LV --> KVM
    VNC --> KVM
```

**Un seul cœur, deux interfaces :** la CLI `vmgit` et l'API web appellent la même bibliothèque Python `vmhub`. La logique n'est codée qu'à un seul endroit.

```
vmgit (CLI)  ─┐
              ├──> bibliothèque vmhub (cœur)  ──> libvirt / qemu-img / libguestfs
API web  ─────┘
```

### Où sont stockées les données

| Donnée | Stockage | Pourquoi |
|---|---|---|
| Commits, branches, tags, `HEAD`, remotes | Dépôt `.vmgit/` (fichiers, comme `.git/`) | Simple, lisible avec `cat`, facile à copier vers un remote |
| Disques figés de chaque commit | `.vmgit/objects/` (fichiers qcow2) | Ce sont les « objets » du dépôt |
| Utilisateurs, rôles, pull requests, résultats de CI | SQLite | Données relationnelles de la plateforme |
| Journal d'audit | `logs/audit.jsonl` (JSON Lines) | Ajout seul, facile à lire et à filtrer |

---

## 4. Fonctionnement technique

### La commande `vmgit`

`vmgit` est **un vrai exécutable avec des sous-commandes, comme `git`**. Il est déclaré dans `pyproject.toml` et installé dans le `PATH` par `pip install` :

```toml
[project.scripts]
vmgit = "vmhub.cli:app"
```

Les sous-commandes sont écrites avec Typer : une fonction par commande, et l'aide `--help` est générée automatiquement.

**Sous-commandes externes, comme Git :** si un exécutable `vmgit-<nom>` est présent dans le `PATH`, `vmgit <nom>` le lance automatiquement. Un module peut ainsi être développé et livré comme une commande séparée.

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
| `commit --live` | Snapshot externe à chaud via l'API libvirt (`snapshot-create --disk-only --atomic`). |
| `branch` | Nouveau disque actif créé à partir du commit courant. |
| `checkout` | Arrêt (ou sauvegarde de la RAM) de la VM, remplacement du disque dans le XML libvirt, redémarrage. |
| `fork` | Nouvelle VM libvirt dont le disque s'appuie sur un commit existant. |
| `gc` | Fusion des couches intermédiaires (`qemu-img commit` / `rebase`). |

La logique de branches n'existe pas dans libvirt : **elle est entièrement implémentée par VMHub**. L'arbre des commits, les branches et les tags sont stockés dans le dépôt `.vmgit/` décrit plus haut.

### Diff du contenu des VM

Le moteur de diff ouvre deux commits **en lecture seule** avec libguestfs, sans démarrer la VM. Il parcourt les deux systèmes de fichiers, compare taille, date et empreinte, puis produit un diff ligne à ligne pour les fichiers texte.

```
vmgit diff main test-nginx
 + /etc/nginx/nginx.conf
 + /usr/sbin/nginx
 ~ /etc/passwd            (+1 ligne : www-data)
 - /var/www/html/index.debian.html
```

### Push / pull

Comme Git, `push` n'envoie que les couches (commits) que le remote ne possède pas encore, via SSH. Le remote reconstruit la chaîne et déclare la VM dans son libvirt.

---

## 5. Composants réutilisés / développés

| Composant | Statut | Rôle |
|---|---|---|
| KVM / QEMU | ♻️ Réutilisé | Hyperviseur |
| libvirt + `libvirt-python` | ♻️ Réutilisé | Pilotage des VM, snapshots à chaud, captures d'écran |
| `qemu-img` | ♻️ Réutilisé | Création et manipulation des disques qcow2 |
| libguestfs | ♻️ Réutilisé | Lecture des systèmes de fichiers des disques |
| noVNC + websockify | ♻️ Réutilisé | Affichage de l'écran des VM dans le navigateur |
| FastAPI, Typer, SQLite | ♻️ Réutilisé | Frameworks et stockage |
| Proxmox VE, WireGuard, Caddy | ♻️ Réutilisé | Infrastructure du labo uniquement (voir [INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md)) |
| Moteur de versions (commits, branches, checkout, gc) | 🛠️ Développé | Cœur du projet |
| Format de dépôt `.vmgit/` (HEAD, refs, commits, objects) | 🛠️ Développé | Modèle de données inspiré de Git |
| Exécutable `vmgit` et sous-commandes externes `vmgit-*` | 🛠️ Développé | Interface en ligne de commande |
| Moteur de diff de systèmes de fichiers | 🛠️ Développé | Comparaison du contenu des VM |
| Remotes (push / pull / clone / fork) | 🛠️ Développé | Multi-hyperviseur |
| Pull requests, CI, chaos, bisect, hooks | 🛠️ Développé | Collaboration et qualité |
| Rewind, VM éphémères | 🛠️ Développé | Fonctionnalités avancées |
| CLI, API, interface web | 🛠️ Développé | Interfaces |
| Rôles, verrous, journal d'audit | 🛠️ Développé | Sécurité et traçabilité |

---

## 6. Installation et lancement

> *(à venir — les commandes exactes seront fixées avec la première version)*

### Prérequis

> L'infrastructure du groupe (Proxmox, hyperviseurs `hv1` / `hv2` avec KVM imbriqué, VM publique, WireGuard) est décrite dans **[docs/INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md)**.

- Une machine **Linux** avec virtualisation matérielle activée (KVM ne fonctionne pas sous macOS ni Windows)
- KVM, QEMU, libvirt (`libvirtd` actif)
- `qemu-img`, libguestfs (`python3-guestfs`)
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

### Installation de VMHub *(à venir)*

```bash
git clone git@github.com:Zeykouille/VMHub.git
cd VMHub
python3 -m venv .venv --system-site-packages   # pour accéder à guestfs
source .venv/bin/activate
pip install -e .

vmgit --help                                    # la commande est disponible partout
```

### Configuration

La configuration se trouve dans `config/vmhub.example.toml`, à copier en `config/vmhub.toml` (ignoré par Git). **Aucun mot de passe, jeton ou secret n'est versionné** : les secrets sont lus depuis des variables d'environnement.

---

## 7. Utilisation

### Aide de la CLI *(cible)*

```
$ vmgit --help
usage: vmgit <commande> [options]

Commandes de base
   init        Met une VM sous contrôle de version
   commit      Enregistre l'état de la VM
   branch      Liste, crée ou supprime des branches
   checkout    Bascule la VM sur une branche ou un commit
   log         Affiche l'historique
   diff        Compare le contenu de deux commits
   tag         Pose un nom sur un commit

Collaboration
   remote      Gère les hyperviseurs distants
   push        Envoie une branche vers un remote
   pull        Récupère une branche depuis un remote
   clone       Copie une VM versionnée depuis un remote
   fork        Crée un clone instantané d'une VM

Qualité et temps
   ci          Lance les tests de la VM
   bisect      Trouve le commit qui a cassé la CI
   rewind      Revient à un instant passé
   run         Lance une VM éphémère depuis un commit
```

> *(à venir — exemples détaillés de l'API et de l'interface web)*

---

## 8. Sécurité et traçabilité

### Rôles

| Rôle | Droits |
|---|---|
| **Lecteur** | `log`, `diff`, consultation de l'interface |
| **Développeur** | + `commit`, `branch`, `checkout`, `fork`, ouverture de PR |
| **Admin** | + validation de PR sur `main`, suppression, `gc`, `push --force`, gestion des remotes |

### Opérations sensibles

- **Confirmation explicite** pour les opérations destructrices (suppression de branche, `gc`, `checkout --force`).
- **Refus du `checkout`** si la VM contient des changements non commités, comme Git (`--force` requis).
- **Verrou par VM** : deux opérations ne peuvent pas modifier la même VM en même temps.
- **Vérification de l'intégrité** des chaînes qcow2 (`qemu-img check`) avant chaque opération.
- Ouverture des disques **en lecture seule** pour le diff.

### Journal d'audit

Chaque action est enregistrée au format JSON Lines : qui, quoi, quand, sur quelle VM, avec quel résultat.

Exemple de journal *(illustratif)* :

```json
{"ts":"2026-12-01T10:42:13Z","user":"alice","role":"developer","action":"checkout","vm":"debian-lab","from":"main","to":"test-nginx","result":"success","duration_ms":1420}
{"ts":"2026-12-01T10:44:02Z","user":"alice","role":"developer","action":"checkout","vm":"debian-lab","from":"test-nginx","to":"main","result":"refused","reason":"uncommitted_changes"}
{"ts":"2026-12-01T10:45:30Z","user":"bob","role":"reader","action":"branch_delete","vm":"debian-lab","branch":"test-nginx","result":"denied","reason":"insufficient_role"}
```

---

## 9. Tests

> *(à venir)*

- **Tests unitaires** (`pytest`) : logique de commits / branches avec libvirt simulé.
- **Tests d'intégration** : scénarios complets sur une vraie petite VM (Alpine, 1 Go).
- **Tests d'erreurs** : chaîne qcow2 corrompue, checkout refusé, droits insuffisants, remote injoignable.

---

## 10. Limites connues

- **Pas de `merge` de branches** : fusionner deux systèmes de fichiers de façon fiable est un problème quasi insoluble. `cherry-pick` de fichiers est proposé à la place.
- Les **longues chaînes de commits** dégradent les performances disque (d'où `gc`).
- La **sauvegarde de la RAM** occupe autant d'espace que la mémoire de la VM.
- Première version limitée à **un disque par VM**, au format qcow2.
- Le diff ne prend en charge que les systèmes de fichiers lisibles par libguestfs.

---

## 11. Feuille de route

Planning détaillé : **[docs/ROADMAP.md](docs/ROADMAP.md)**. Suivi des tâches : tableau GitHub Projects et jalons des issues. Règles de travail : **[CONTRIBUTING.md](CONTRIBUTING.md)**.

- [ ] **M0 — Mise en place** : labo Proxmox (`hv1`, `hv2`), WireGuard, squelette du projet, CI
- [ ] **V1 — Socle** : `init`, `commit`, `branch`, `checkout`, `log`, `diff`, `tag`, rôles, audit, CLI
- [ ] **V2 — Plateforme** : API + interface web (graphe, écran en direct, vignettes), `commit --with-ram`, remotes, `fork`, pull requests, CI
- [ ] **V3 — Bonus** : rewind, `bisect`, tests de chaos, hooks, `stash`, `cherry-pick`, `gc`, VM éphémères

### Scénario de démonstration prévu

1. L'enseignant prépare une VM de TP et la publie.
2. Un étudiant la **forke**, la casse, puis revient en arrière en une seconde.
3. Il corrige, **commite** : la **CI** passe au vert.
4. Il ouvre une **pull request** : diff et captures d'écran, validation par l'enseignant.
5. **Erreur volontaire** : un `checkout` avec des changements non commités est refusé et journalisé.
6. Un commit casse le site : **bisect** trouve le coupable, puis **rewind**.
7. **Push** de la branche vers un second hyperviseur.

---

## 12. Équipe et contributions

| Membre | Responsabilité principale |
|---|---|
| *(à compléter)* | Module 1 — Cœur vmgit (chaînes qcow2, commit, checkout, gc) |
| *(à compléter)* | Module 2 — Remotes et multi-hyperviseur (push, pull, fork) |
| *(à compléter)* | Module 4 — CI, tests de chaos, bisect, hooks |
| *(à compléter)* | Interface web, pull requests, rôles et journal d'audit |

Chaque membre écrit les tests et la documentation de son module.

---

## 13. Bilan des IA utilisées

> *(à compléter par chaque membre en fin de projet)*

| Membre | Outils et modèles | Agents / sous-agents (missions, exécutions) | Tokens consommés | Dépenses réelles | Dépenses estimées |
|---|---|---|---|---|---|
| *(membre 1)* | | | | | |
| *(membre 2)* | | | | | |
| *(membre 3)* | | | | | |
| *(membre 4)* | | | | | |
| **Total groupe** *(sans double comptage)* | | | | | |

Si une information n'est pas accessible, elle est indiquée « non disponible ».
