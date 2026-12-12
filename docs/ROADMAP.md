# Roadmap

**Rendu : dimanche 13 décembre 2026.** Le projet dure **deux semaines** (du lundi 30 novembre au dimanche 13 décembre).

Le suivi détaillé se fait dans le [tableau GitHub Projects](https://github.com/users/Zeykouille/projects/1) et dans les **jalons** des issues, qui portent les mêmes dates. Ce document donne la vue d'ensemble.

```mermaid
gantt
    title Planning VMHub — rendu le dimanche 13 décembre
    dateFormat YYYY-MM-DD
    axisFormat %a %d
    todayMarker off
    section Jalons
    M0 — Mise en place        :m0, 2026-11-30, 2d
    V1 — Socle                :v1, 2026-12-02, 5d
    V2 — Plateforme           :v2, 2026-12-07, 4d
    Gel des fonctionnalités   :milestone, gel, 2026-12-11, 0d
    Rendu final               :rf, 2026-12-11, 3d
    section Bonus
    V3 — Bonus (si avance)    :crit, v3, 2026-12-09, 2d
```

| Jalon | Dates | Durée |
|---|---|---|
| **M0 — Mise en place** | lundi 30 nov. → mardi 1er déc. | 2 jours |
| **V1 — Socle** | mercredi 2 → dimanche 6 déc. | 5 jours |
| **V2 — Plateforme** | lundi 7 → jeudi 10 déc. | 4 jours |
| **Gel des fonctionnalités** | **vendredi 11 déc.** | — |
| **Rendu final** | vendredi 11 → dimanche 13 déc. | 3 jours |
| **V3 — Bonus** | uniquement si V2 est terminée avant le jeudi 10 | — |

> **Le temps est court : la priorité absolue est que V1 marche parfaitement.** Le fonctionnement réel vaut 7 points sur 20. Une V1 solide avec une V2 partielle vaut mieux que tout à moitié.

---

## M0 — Mise en place *(lundi 30 nov. → mardi 1er déc.)*

**Objectif :** tout le monde peut coder, tester et accéder à l'infrastructure.

| Tâche | Qui |
|---|---|
| `node-01` : Ubuntu + KVM + libvirt sur le PC, virtualisation imbriquée | Membre infra (propriétaire du PC) |
| Serveur Oracle Cloud sécurisé, Caddy | Membre infra |
| WireGuard entre le serveur, `node-01` et les membres | Membre infra |
| Squelette Python, commande `vmgit --help` | Membre cœur |
| CI GitHub Actions (lint + tests unitaires) | Membre Server |
| Image de VM de test (finalement : modèles Ubuntu 24.04 et Debian 12, images cloud officielles) | Membre Agent |

**Démo de fin de jalon (mardi soir) :** chaque membre se connecte à `node-01` via WireGuard et lance `vmgit --help`.

---

## V1 — Socle *(mercredi 2 → dimanche 6 déc.)*

**Objectif :** le versioning de VM fonctionne de bout en bout en ligne de commande, sur `node-01`.

- Format du dépôt `.vmgit/`
- `init`, `commit` (à froid et à chaud), `branch`, `checkout`, `log --graph`, `tag`, `diff`
- Journal d'audit, rôles, verrou par VM, vérification d'intégrité qcow2
- Tests d'intégration sur VM Alpine

**En parallèle pendant V1**, les autres membres démarrent sans attendre :
- le Server (API, authentification) et l'interface web, avec des données simulées ;
- l'Agent, qui appelle la bibliothèque `vmhub` au fur et à mesure qu'elle avance.

**Démo de fin de jalon (dimanche 6) :** on casse une VM sur une branche, `diff` montre les dégâts, `checkout main` la répare. Le `checkout` avec changements non commités est refusé et journalisé.

---

## V2 — Plateforme *(lundi 7 → jeudi 10 déc.)*

**Objectif :** VMHub devient une plateforme multi-hyperviseurs, avec le versioning dans l'interface.

> Stockage et réseaux sont **obligatoires** : ils font partie des fonctions attendues d'une plateforme de gestion (parcours A), que VMHub couvre aussi. Une version simple suffit : lister, et créer un pool ou un réseau NAT.

Dans cet ordre :

1. **Server + Agent** : API Agent, enrôlement par jeton, mTLS, API REST du Server, authentification
2. **Gestion** : tableau de bord des nœuds, cycle de vie des VM, modèles de VM, console (noVNC), stockage et réseaux (version simple), supervision
3. **`node-02`** créé par VMHub sur `node-01`, puis enrôlé *(finalement : seconde VM Hyper-V à côté de `node-01`, voir INFRASTRUCTURE.md)*
4. **Versioning dans l'interface** : graphe en direct, vignettes, chrono
5. **Multi-hyperviseur** : `remote`, `push`, `pull`, `clone`, `fork` entre `node-01` et `node-02`

**Démo de fin de jalon (jeudi 10 au soir) :** tableau de bord avec deux nœuds, VM créée depuis un modèle, fork, commit, graphe dans l'interface, push vers `node-02` et démarrage de la VM sur `node-02`.

---

## Bilan au rendu (12 décembre)

| Jalon | Réalisé | Non réalisé |
|---|---|---|
| **M0** | Serveur Oracle sécurisé, Caddy, WireGuard, squelette, CI ; `node-01` et `node-02` en VM Hyper-V (le 12 déc., le PC étant resté sous Windows) | Accès des membres par WireGuard (pairs `10.10.0.21` à `.24`) |
| **V1** | `init`, `commit` (à froid et à chaud), `branch`, `checkout`, `log --graph`, `tag`, `diff`, `fsck`, rôles, audit, verrou par VM, CLI | — |
| **V2** | Server + Agents (enrôlement, mTLS), API, authentification MFA, administration, tableau de bord et supervision, cycle de vie des VM, modèles, stockage, réseaux, graphe et chrono dans l'interface, `remote`, `push`, `pull`, `fork` | Console noVNC, `clone`, vignettes de commit |
| **V3** | — | Tout (pas commencé) |

## V3 — Bonus *(seulement si V2 est terminée avant le jeudi 10)*

Ces fonctionnalités ont été **sorties du périmètre obligatoire** pour tenir le délai. Elles sont prises **dans cet ordre de priorité** :

1. Pull requests de VM
2. CI de VM (`.vmgit-ci.yml`)
3. `bisect`
4. `commit --with-ram`, puis `rewind`
5. Hooks `pre-commit`, tests de chaos, `stash`, `cherry-pick`, `gc`, `run --ephemeral`

Ce qui n'est pas fait est listé honnêtement dans les **limites connues** du README.

---

## Rendu final *(vendredi 11 → dimanche 13 déc.)*

> **Gel des fonctionnalités le vendredi 11 au matin** : plus de nouvelles fonctionnalités, uniquement des corrections, la documentation et la vidéo.

| Jour | À faire |
|---|---|
| **Vendredi 11** | Corrections, README complet (installation testée, utilisation, tests, exemple de journal réel, limites), schéma d'architecture final, scan des secrets |
| **Samedi 12** | Script de la vidéo, répétition, **tournage** (tag `demo-propre` posé avant), bilan IA de chaque membre |
| **Dimanche 13** | Montage, dernière relecture du README et du bilan IA, **rendu** |

La vidéo (15 minutes maximum, chaque membre parle) montre : l'architecture et la répartition des tâches, une démo réelle, **une erreur volontaire et sa prise en charge**, les tests, les difficultés et les limites, et l'utilisation de l'IA avec les dépenses.
