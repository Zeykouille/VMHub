# Journal d'utilisation de l'IA

> Chaque membre ajoute une ligne **à chaque session de travail avec une IA**. Ce journal sert à remplir le bilan IA du README à la fin du projet.
>
> - **Tokens** : à relever dans l'outil quand c'est possible (console API, `/cost` ou `/usage` dans Claude Code…), sinon « non disponible ».
> - **Dépense** : indiquer « réelle » (facture, débit) ou « estimée » (part d'un abonnement, calcul).
> - Un abonnement n'est compté **qu'une seule fois** par membre, dans la section « Abonnements ».

## Abonnements et crédits

| Membre | Service | Période | Montant | Réel / estimé |
|---|---|---|---|---|
| Bastien | Claude Pro | 1 mois (projet du 30 nov. au 13 déc.) | 24 € | réel |
| Yanis | Claude Pro | 1 mois | 24 € | réel |
| Alexis | Claude Pro | 1 mois | 24 € | réel |
| Eliott | Claude Pro (Claude Opus 5.5) | 1 mois | 24 € | réel |

## Sessions

| Date | Membre | Outil / modèle | Rôle de l'outil | Agents ou sous-agents (mission) | Exécutions | Tâche / issue | Tokens | Coût | Réel / estimé |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-30 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de cadrage et de documentation | — | 1 session | Choix du sujet, cadrage, README, méthode de travail, roadmap, création des issues | non disponible | inclus dans l'abonnement | estimé |
| 2026-11-30 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement et d'administration | — | 1 session | Sécurisation du serveur Oracle, squelette vmgit, dépôt .vmgit/, CI (#3, #4, #5, #7) | non disponible | inclus dans l'abonnement | estimé |
| 2026-11-30 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de conception d'interface | — | 1 session | Maquette de l'interface (style GitHub sombre + identité VMHub), déploiement sur le serveur Oracle | non disponible | inclus dans l'abonnement | estimé |
| 2026-11-30 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement et de déploiement | — | 1 session | Authentification avec MFA (TOTP, codes de secours), déploiement de VMHub Server sur le serveur Oracle (#20) | non disponible | inclus dans l'abonnement | estimé |
| 2026-11-30 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement | — | 1 session | Couche disques qcow2 : init, commit, branch, checkout, fsck, hyperviseur simulé et libvirt (#8, #9, #11, #12, #18) | non disponible | inclus dans l'abonnement | estimé |
| 2026-11-30 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement et de déploiement | — | 1 session | API des versions avec contrôle des rôles, onglet Versions branché sur le vrai dépôt, VM de démonstration sur le serveur (#21) | non disponible | inclus dans l'abonnement | estimé |
| 2026-11-30 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement et de déploiement | — | 1 session | VMHub Agent, CA interne, enrôlement par jeton et TLS mutuel, API multi-nœuds (#41, #42) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-01 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement | — | 1 session | Démarrer / arrêter les VM, test d'intégration libvirt réel dans la CI (#44, #8, #9, #12) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-01 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement et de déploiement | — | 1 session | Page d'administration : comptes, MFA, dernières connexions, sessions actives, journal, nœuds (#17) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-01 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement | — | 1 session | Exemples de journaux réels, vmgit log --graph, commit à chaud (#16, #13, #10) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-01 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement | — | 1 session | vmgit diff avec libguestfs, API, interface, test sur un vrai système de fichiers dans la CI (#15) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-01 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement | — | 1 session | push / pull entre nœuds, fork instantané, remotes, API et interface (#25, #26) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-01 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de déploiement | — | 1 session | Script d'installation en une commande (agent et server), testé dans la CI | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-12 | Bastien | Claude Code (Claude Opus 5.5) | Assistant d'administration système | — | 1 session | node-01 et node-02 en VM Hyper-V avec KVM imbriqué, WireGuard, enrôlement des Agents, push multi-hyperviseur ; stockage et réseaux, création de VM depuis un modèle, supervision et alertes, correctifs du diff et de l'Agent, déploiements, mise à jour de la documentation (#1, #2, #41, #42, #43, #44, #45, #46, #47, #48, #63, #64, #65, #71) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-12 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement et de déploiement | — | 1 session | Console en grand dans un nouvel onglet (#75), mot de passe des comptes des VM pour la console (SHA-512 crypt, cloud-init, /etc/shadow avec libguestfs) | non disponible | inclus dans l'abonnement | estimé |
| 2026-12-13 | Bastien | Claude Code (Claude Opus 5.5) | Assistant de développement, de test et de déploiement | — (aucun sous-agent) | 1 session | Tri des issues, saisie console indépendante du clavier (#84), modèle Debian 13, dialogues défilants (#85), résumé de VM réel (#86), tests de bout en bout sur node-01 / node-02, corrections commit à chaud et fork (#87) et IP des forks (#88), compte par modèle et mot de passe obligatoire (#89), déploiements | non disponible | inclus dans l'abonnement | estimé |
