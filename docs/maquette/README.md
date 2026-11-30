# Maquette de l'interface web

Maquette cliquable de l'interface de VMHub Server, réalisée avant le développement pour valider la disposition et le style. **Tout est simulé dans le navigateur** : aucune VM réelle n'est touchée, et la page se remet à zéro quand on la recharge.

- **En ligne :** https://vmhub.145-241-168-34.sslip.io
- **En local :** ouvrir `docs/maquette/index.html` dans un navigateur (un seul fichier, aucune dépendance).

## Ce qu'elle montre

| Zone | Contenu |
|---|---|
| Arborescence | Datacenter, `node-01` et ses VM (dont `node-02`), `node-02` et ses VM, Stockage, Réseaux, Modèles de VM |
| Page d'un nœud | Résumé (CPU, RAM, disque), Machines virtuelles, Stockage, Réseaux |
| Page d'une VM | Actions (démarrer, arrêter, fork, push, commit, supprimer) et onglets Résumé, Console, **Versions**, **Branches**, Matériel, Journal |
| Versions | Liste des commits avec graphe des branches, vignettes, statut de CI ; diff des fichiers de la VM ; **chaîne de disques qcow2** du commit |
| Journal d'audit | Chaque action, réussie ou refusée, avec l'utilisateur, la cible et la durée |

## Scénario de l'erreur volontaire

1. Se connecter avec le rôle **Développeur**.
2. VM `debian-lab`, onglet Versions : la VM a des changements non commités.
3. Faire un checkout de `test-maj` : **refusé**, avec le choix « Commiter d'abord » ou « Forcer ».
4. « Forcer » est **refusé** au rôle Développeur, puis accepté avec le rôle **Admin**.
5. Supprimer une VM avec le rôle **Lecteur** : **refusé**.

Chaque refus apparaît dans le journal d'audit.

## Style

Thème sombre uniquement, inspiré de GitHub (structure, composants, page des commits, diff), avec l'identité de VMHub : couleurs sarcelle et violet, logo « couches de disque + branche », liseré en dégradé, et la vue de la chaîne qcow2.

## Déploiement sur le serveur Oracle

Le serveur héberge d'autres sites : la maquette est servie par **un bloc Caddy séparé**, sans toucher aux autres.

```caddyfile
vmhub.145-241-168-34.sslip.io {
	root * /var/www/vmhub-maquette
	file_server
	header X-Robots-Tag "noindex, nofollow"
}
```

Procédure suivie :

1. sauvegarde de `/etc/caddy/Caddyfile` (`Caddyfile.avant-vmhub.<date>`) ;
2. ajout du bloc dans une copie, puis `caddy validate` sur la copie ;
3. remplacement du fichier et `systemctl reload caddy` (rechargement à chaud, sans coupure) uniquement si la validation passe ;
4. vérification que les autres sites répondent comme avant.

Mettre à jour la maquette revient à remplacer `/var/www/vmhub-maquette/index.html` : la configuration de Caddy n'a pas à être modifiée.
