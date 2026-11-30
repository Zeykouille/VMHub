# Roadmap

> **Dates à fixer** dès que la date de rendu est connue. Le planning ci-dessous est exprimé en semaines à partir du lancement (S1 = première semaine).

Le suivi détaillé se fait dans le **tableau GitHub Projects** et dans les **jalons** des issues. Ce document donne la vue d'ensemble.

```mermaid
gantt
    title Planning VMHub (en semaines)
    dateFormat  X
    axisFormat  S%s
    section Jalons
    M0 — Mise en place     :m0, 1, 2
    V1 — Socle             :v1, 2, 4
    V2 — Plateforme        :v2, 4, 6
    V3 — Bonus             :v3, 6, 7
    Rendu final            :rf, 6, 7
```

---

## M0 — Mise en place *(semaine 1)*

**Objectif :** tout le monde peut coder, tester et accéder à l'infrastructure.

- `node-01` : Ubuntu + KVM + libvirt installés directement sur le PC (32 Go), virtualisation imbriquée activée
- Serveur Oracle Cloud (ARM64) sécurisé, Caddy en place
- Tunnel WireGuard entre le serveur, `node-01` et les postes des membres
- Squelette Python : `pip install -e .` puis `vmgit --help` fonctionne
- CI GitHub Actions (lint + tests unitaires)
- Image de VM de test Alpine

**Démo de fin de jalon :** chaque membre se connecte à `node-01` via WireGuard et lance `vmgit --help`.

---

## V1 — Socle *(semaines 2 à 3)*

**Objectif :** le versioning de VM fonctionne de bout en bout en ligne de commande.

- Format du dépôt `.vmgit/`
- `init`, `commit` (à froid et à chaud), `branch`, `checkout`, `log --graph`, `tag`, `diff`
- Journal d'audit, rôles, verrou par VM, vérification d'intégrité qcow2
- Tests d'intégration sur VM Alpine

**Démo de fin de jalon :** on casse une VM sur une branche, `diff` montre les dégâts, `checkout main` la répare. Le `checkout` avec changements non commités est refusé et journalisé.

---

## V2 — Plateforme *(semaines 4 à 5)*

**Objectif :** VMHub devient une plateforme multi-hyperviseurs « à la Proxmox », avec le versioning en plus.

Dans cet ordre :

1. **Server + Agent** : API Agent, enrôlement par jeton, mTLS, API REST du Server, authentification
2. **Gestion de la plateforme** : tableau de bord des nœuds, cycle de vie des VM, modèles, console (noVNC), stockage, réseaux, supervision
3. **`node-02`** créé par VMHub sur `node-01`, puis enrôlé
4. **Versioning dans l'interface** : graphe en direct, vignettes, chrono, `commit --with-ram`
5. **Multi-hyperviseur** : `remote`, `push`, `pull`, `clone`, `fork` entre `node-01` et `node-02`
6. **Collaboration** : pull requests de VM, CI de VM (`.vmgit-ci.yml`)

**Démo de fin de jalon :** tableau de bord avec deux nœuds, puis scénario complet « enseignant / étudiant » : VM créée depuis un modèle, fork, commit, CI verte, pull request validée, push vers `node-02`.

---

## V3 — Bonus *(semaine 6, si la V2 est terminée)*

À choisir selon le temps restant, **dans cet ordre de priorité** :

1. `rewind` (barre de temps)
2. `bisect`
3. Hooks `pre-commit` (détection de secrets)
4. Tests de chaos
5. `stash`, `cherry-pick`, `gc`, `run --ephemeral`

---

## Rendu final *(semaine 6)*

- README complet : installation, utilisation, tests, exemple de journal réel, limites
- Schéma d'architecture final
- Contributions de chaque membre
- Bilan IA de chaque membre + total du groupe
- Vérification qu'aucun secret n'est dans le dépôt
- **Vidéo ≤ 15 minutes**, chaque membre parle, avec une erreur volontaire

> **Gel des fonctionnalités** 3 jours avant le rendu : plus de nouvelles fonctionnalités, uniquement des corrections, la documentation et la vidéo.
