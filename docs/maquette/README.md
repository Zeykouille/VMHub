# Interface web

L'interface de VMHub Server est née comme une **maquette cliquable**, réalisée avant le développement pour valider la disposition et le style. Elle est devenue la vraie interface : **une fois connecté au Server, elle affiche et pilote les vrais nœuds** (versions, push, fork, stockage, réseaux, modèles, création et suppression de VM, supervision, administration). Seuls les écrans des fonctionnalités non réalisées (vignettes, pull requests, CI) gardent des données simulées. La console d'une VM en marche est un vrai écran, affiché avec noVNC.

Ouverte **seule**, sans Server (fichier local), elle fonctionne entièrement en mode maquette : données simulées dans le navigateur, remises à zéro au rechargement.

- **En ligne :** https://vmhub.145-241-168-34.sslip.io — derrière la **vraie connexion de VMHub Server** (mot de passe + double authentification).
- **Fichier :** `vmhub/server/static/maquette.html` (un seul fichier, aucune dépendance). Ouvert directement dans un navigateur, un faux écran de connexion permet de choisir le rôle simulé.

## Ce qu'elle montre

| Zone | Contenu |
|---|---|
| Arborescence | Datacenter, chaque nœud et ses VM, Stockage, Réseaux, Modèles de VM, Administration |
| Page d'un nœud | Résumé (CPU, RAM, disque, graphiques en direct, machine, réseau), Machines virtuelles, Stockage, Réseaux |
| Page d'une VM | Actions (démarrer, arrêter, fork, push, commit, supprimer) et onglets Résumé, Console, **Versions**, **Branches**, Matériel, Journal |
| Versions | Liste des commits avec graphe des branches, vignettes, statut de CI ; diff des fichiers de la VM ; **chaîne de disques qcow2** du commit |
| Journal d'audit | Chaque action, réussie ou refusée, avec l'utilisateur, la cible et la durée |

## Scénario de l'erreur volontaire (mode maquette)

Sur le vrai Server, le même scénario se joue avec une vraie VM (voir [docs/VIDEO.md](../VIDEO.md)).

1. Se connecter avec le rôle **Développeur**.
2. VM `debian-lab`, onglet Versions : la VM a des changements non commités.
3. Faire un checkout de `test-maj` : **refusé**, avec le choix « Commiter d'abord » ou « Forcer ».
4. « Forcer » est **refusé** au rôle Développeur, puis accepté avec le rôle **Admin**.
5. Supprimer une VM avec le rôle **Lecteur** : **refusé**.

Chaque refus apparaît dans le journal d'audit.

## Style

Thème sombre uniquement, inspiré de GitHub (structure, composants, page des commits, diff), avec l'identité de VMHub : couleurs sarcelle et violet, logo « couches de disque + branche », liseré en dégradé, et la vue de la chaîne qcow2.

## Déploiement

L'interface est servie par VMHub Server, après connexion. Le déploiement est décrit dans [docs/INFRASTRUCTURE.md](../INFRASTRUCTURE.md), section « Déploiement de VMHub Server ».
