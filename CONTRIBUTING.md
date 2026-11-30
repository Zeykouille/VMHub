# Méthode de travail

Ce document fixe les règles de travail du groupe. **Tout le monde les suit, sans exception** : c'est ce qui permet de savoir à tout moment qui fait quoi, et de prouver la contribution de chacun.

---

## 1. Où suivre l'avancement

| Outil | Rôle |
|---|---|
| **[Tableau GitHub Projects « VMHub »](https://github.com/users/Zeykouille/projects/1)** | Vue d'ensemble : qui fait quoi, ce qui bloque |
| **Issues** | Une issue = une tâche. Aucun travail sans issue. |
| **Jalons (milestones)** | `M0 — Mise en place`, `V1 — Socle`, `V2 — Plateforme`, `V3 — Bonus`, `Rendu final` |
| **[docs/ROADMAP.md](docs/ROADMAP.md)** | Planning semaine par semaine |
| **[docs/journal-ia.md](docs/journal-ia.md)** | Utilisation de l'IA, notée au fil de l'eau |

### Colonnes du tableau

```
À faire  →  En cours  →  En relecture  →  Terminé
Bloqué (à signaler tout de suite)
```

- On **s'assigne** une issue avant de commencer, puis on la passe dans « En cours ».
- **Maximum 2 issues « En cours » par personne.**
- Une issue bloquée passe dans « Bloqué » avec un commentaire qui explique pourquoi.

### Étiquettes

- **Module** : `cœur`, `remotes`, `ci`, `web`, `sécurité`, `infra`, `docs`
- **Type** : `fonctionnalité`, `bug`, `test`
- **Priorité** : `prio: haute`

---

## 2. Branches

**Personne ne pousse directement sur `main`.** `main` doit toujours fonctionner.

Une branche par issue, nommée `<type>/<numéro-issue>-<description-courte>` :

| Préfixe | Usage | Exemple |
|---|---|---|
| `feat/` | Nouvelle fonctionnalité | `feat/12-checkout` |
| `fix/` | Correction de bug | `fix/41-chaine-corrompue` |
| `test/` | Ajout de tests | `test/19-integration-v1` |
| `docs/` | Documentation | `docs/36-readme-installation` |
| `infra/` | Infrastructure, CI | `infra/2-wireguard` |

```bash
git switch main && git pull
git switch -c feat/12-checkout
```

---

## 3. Commits

Format **Conventional Commits** : `<type>(<module>): <description>`

```
feat(cœur): ajoute la commande vmgit checkout
fix(diff): ignore les fichiers spéciaux de /proc
test(cœur): couvre le refus de checkout avec changements non commités
docs: complète la section installation
```

Types : `feat`, `fix`, `test`, `docs`, `refactor`, `chore`, `ci`.

Des petits commits fréquents, chacun avec un message clair.

---

## 4. Pull requests

1. On pousse sa branche et on ouvre une PR vers `main`.
2. **La description contient `Closes #<numéro>`** : l'issue se ferme automatiquement à la fusion.
3. On remplit la checklist du modèle de PR.
4. **Au moins un autre membre relit et approuve.**
5. La CI doit être verte.
6. Fusion en **squash merge**, puis suppression de la branche.

### Relecture

- Relecture demandée → réponse **dans la demi-journée** (au moins un commentaire). Le projet ne dure que deux semaines.
- On relit le code, mais on **teste aussi la branche** si elle touche aux VM.
- Les remarques sont constructives et précises : « ce cas n'est pas géré quand… », pas « c'est faux ».

---

## 5. Définition de « terminé »

Une issue n'est terminée que si :

- [ ] le code fonctionne sur une vraie VM (node-01) ;
- [ ] les erreurs sont gérées avec un message clair ;
- [ ] l'action est écrite dans le journal d'audit (si elle modifie une VM) ;
- [ ] les permissions sont vérifiées (si l'action est sensible) ;
- [ ] des tests existent et passent ;
- [ ] la documentation est à jour (README ou `--help`) ;
- [ ] la PR est relue et fusionnée.

---

## 6. Rituels

| Quand | Quoi | Durée |
|---|---|---|
| **Chaque jour** (heure fixe) | Point d'équipe : fait / à faire / bloqué, mise à jour du tableau | 10 min |
| **Fin de chaque jalon** | Démo interne : on vérifie que tout marche ensemble sur node-01 avant de passer au jalon suivant | 30 min |
| **En continu** | Une question ou un blocage → on le signale tout de suite dans l'issue | — |

**Règle d'or :** on ne commence pas la V2 tant que la V1 ne fonctionne pas de bout en bout.

**Calendrier :** rendu le **dimanche 13 décembre 2026**, gel des fonctionnalités le **vendredi 11 décembre**. Voir [docs/ROADMAP.md](docs/ROADMAP.md).

---

## 7. Secrets et sécurité

- **Aucun mot de passe, jeton, clé privée ou adresse IP privée dans le dépôt.**
- Les configurations locales (`config/vmhub.toml`, `.env`, fichiers WireGuard) sont dans `.gitignore`. On versionne uniquement les fichiers `*.example`.
- Un secret poussé par erreur → **on prévient le groupe immédiatement** et on révoque le secret. Le supprimer du dépôt ne suffit pas.

---

## 8. Utilisation de l'IA

Le sujet demande un bilan précis par membre. **Chacun note son utilisation au fil de l'eau** dans [docs/journal-ia.md](docs/journal-ia.md) : outils, modèles, agents, tokens et dépenses. Reconstituer tout ça à la fin est presque impossible.

Le code produit avec l'aide d'une IA doit être **compris et relu** par la personne qui le pousse.
