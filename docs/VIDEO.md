# Vidéo de rendu — script de tournage

**Durée : 15 minutes maximum. Chaque membre parle.** Le sujet demande : le projet, son architecture et la répartition des tâches ; une **démonstration réelle** ; **une erreur volontaire et sa prise en charge** ; les tests, les difficultés et les limites ; un résumé de l'utilisation de l'IA et des dépenses.

**Qui fait quoi :** **Bastien fait tous les clics.** Chaque scène n'a **qu'une seule personne qui parle**, et chacun présente les parties qu'il a réalisées (README, section 12) : Bastien le cœur `vmgit` et les tests, Alexis l'Agent, la gestion des VM et l'infrastructure, Eliott les remotes, l'audit et la CI, Yanis la connexion, les rôles, l'interface et la console.

**Comment lire les scènes :** 🗣️ est ce que dit la personne de la scène, → est le clic que fait Bastien juste après. On parle **pendant** qu'on clique : la phrase annonce ce qui va se passer, l'écran le montre. Chacun peut reformuler avec ses propres mots, tant que c'est vrai.

> **Règle d'or : on ne montre que ce qui marche vraiment.** Vignettes de commit, pull requests et CI de VM ne sont pas réalisées : on les cite dans les limites, on ne les montre pas.

Un texte par personne (format Word) est généré à partir de ce script : le script complet pour Bastien, les répliques seules pour les autres.

---

## 1. Préparation (avant d'enregistrer)

| ✓ | Quoi | Comment |
|---|---|---|
| ☐ | PC allumé, node-01 et node-02 démarrés | Hyper-V, ou Start-VM node-01, node-02 (PowerShell) ; attendre environ 1 min |
| ☐ | Les deux nœuds en ligne | Interface : Administration, onglet Nœuds : deux nœuds « en ligne » |
| ☐ | Modèle Ubuntu présent | Interface : Modèles de VM : « Ubuntu Server 24.04 » sur node-01 et node-02 |
| ☐ | Rien qui s'appelle demo-web sur les deux nœuds | Sinon le supprimer (voir « Remise à zéro ») |
| ☐ | Comptes bastien (admin) et yanis (lecteur) prêts | Codes TOTP sur les téléphones |
| ☐ | Deux navigateurs | Un normal (admin) et une fenêtre privée (lecteur, pour l'erreur 2) ; plein écran, zoom 125 %, notifications coupées |
| ☐ | Un terminal PowerShell agrandi (Ctrl + molette), connecté à node-01 en SSH, pour la scène 12 | Coller dans PowerShell (retrouve l'IP de node-01 et s'y connecte, sans mot de passe) : $ip = (Get-VMNetworkAdapter -VMName node-01).IPAddresses \| Where-Object { $_ -match '^\d+\.' } \| Select-Object -First 1; ssh bastien@$ip  Puis : cd ~/vmhub-tests. Le faire avant d'enregistrer : la commande affiche l'IP. |
| ☐ | Mot de passe de démonstration prêt | Ex. Demo-2026! : il est visible à l'écran dans la console |
| ☐ | Tag demo-propre posé juste avant le tournage | git fetch origin && git tag demo-propre origin/main && git push origin demo-propre |

Connexion SSH à node-01 depuis PowerShell (pour la scène 12) : la commande retrouve l'IP de node-01, qui change à chaque démarrage.

```powershell
$ip = (Get-VMNetworkAdapter -VMName node-01).IPAddresses | Where-Object { $_ -match '^\d+\.' } | Select-Object -First 1; ssh bastien@$ip
```

```bash
cd ~/vmhub-tests
```

Adresse de l'interface : **https://vmhub.145-241-168-34.sslip.io** (serveur public, sans KVM ; les VM tournent sur node-01 et node-02).

---

## 2. Vue d'ensemble (≈ 14 min 30)

| # | Temps | Qui parle | Partie | À l'écran |
|---|---|---|---|---|
| 1 | 0:00 – 0:50 | Bastien | Présentation du projet | README : titre et section 1 |
| 2 | 0:50 – 2:20 | Alexis | Architecture | README : section 3 (schémas) |
| 3 | 2:20 – 3:20 | Bastien | Réutilisé, développé, qui a fait quoi | README sections 5 et 12, puis les pull requests sur GitHub |
| 4 | 3:20 – 4:20 | Yanis | Démo : connexion, tableau de bord, supervision | Navigateur (compte admin) |
| 5 | 4:20 – 5:20 | Alexis | Démo : créer une VM | Navigateur (compte admin) |
| 6 | 5:20 – 5:50 | Yanis | Démo : se connecter à la VM par la console | Navigateur : onglet Console |
| 7 | 5:50 – 7:50 | Bastien | Démo : versioning | Navigateur : console et onglets de la VM |
| 8 | 7:50 – 8:30 | Bastien | Erreur volontaire 1 : changements non commités | Navigateur (compte admin) |
| 9 | 8:30 – 9:10 | Yanis | Erreur volontaire 2 : droits insuffisants | Fenêtre privée (lecteur), puis fenêtre admin |
| 10 | 9:10 – 10:20 | Eliott | Démo : push vers node-02 et fork | Navigateur (compte admin) |
| 11 | 10:20 – 10:40 | Alexis | Démo : réseaux et stockage | Navigateur : node-01 |
| 12 | 10:40 – 11:20 | Bastien | Tests | Terminal, puis un fichier de test |
| 13 | 11:20 – 11:40 | Eliott | CI GitHub Actions | GitHub : onglet Actions |
| 14 | 11:40 – 13:00 | Yanis | Difficultés et limites | README : section 10 |
| 15 | 13:00 – 14:10 | Eliott | IA et dépenses | README section 13, puis docs/journal-ia.md |
| 16 | 14:10 – 14:30 | Bastien | Conclusion | Tableau de bord |

Scènes par personne : Bastien 6, Alexis 3, Yanis 4, Eliott 3.

---

## 3. Déroulé détaillé

### Scène 1 — Présentation du projet · Bastien · 0:50

**À l'écran :** README : titre et section 1.

→ Afficher le README sur GitHub, en haut de la page.

🗣️ « VMHub, c'est Git pour les machines virtuelles, sur KVM. On fait des commits de l'état complet d'une VM, des branches, des retours en arrière, des diff de fichiers, et on peut pousser une VM vers un autre hyperviseur. »

🗣️ « C'est le parcours A : une plateforme de gestion avec authentification, inventaire, création, démarrage, arrêt, suppression, stockage, réseaux et snapshots. Nos snapshots, ce sont les commits. »

🗣️ « Deux exemples d'utilisation : un TP d'étudiants qu'on remet à zéro en une seconde, ou une mise à jour risquée qu'on teste sur une branche avant de la garder. »

### Scène 2 — Architecture · Alexis · 1:30

**À l'écran :** README : section 3 (schémas).

→ Descendre à la section 3 du README : schéma de déploiement.

🗣️ « Voici l'architecture. Notre serveur public, chez Oracle, n'a pas KVM. Il héberge Caddy, pour le HTTPS, et VMHub Server, qui gère l'interface, l'API, les comptes, la double authentification et le journal. »

🗣️ « Les machines virtuelles tournent sur nos deux hyperviseurs, node-01 et node-02. Ce sont deux VM Hyper-V avec KVM imbriqué, et chacune a un VMHub Agent. »

🗣️ « Un tunnel WireGuard relie les nœuds au serveur. Le Server et les Agents se parlent en TLS mutuel, avec des certificats signés par notre propre autorité. Rien n'est exposé côté PC. »

→ Descendre au schéma logique.

🗣️ « Tout le cœur est dans une seule bibliothèque, vmhub : l'Agent l'expose au Server, et la commande vmgit l'utilise en local. »

🗣️ « Côté disque, un commit, c'est une couche qcow2 figée, et une branche, c'est un disque de travail posé sur cette chaîne de couches. »

### Scène 3 — Réutilisé, développé, qui a fait quoi · Bastien · 1:00

**À l'écran :** README sections 5 et 12, puis les pull requests sur GitHub.

→ Afficher la section 5 du README (tableau « Réutilisé / Développé »).

🗣️ « Ce qu'on a réutilisé : KVM et QEMU, libvirt, qemu-img, libguestfs pour lire les disques, les images cloud Ubuntu et Debian avec cloud-init, noVNC pour la console, et FastAPI pour le serveur. »

🗣️ « Ce qu'on a développé nous-mêmes : le format de dépôt .vmgit et la commande vmgit, le Server, l'Agent, l'enrôlement en TLS mutuel, les remotes, l'interface, la supervision et la création de VM. »

→ Afficher la section 12 du README (parties réalisées par chacun).

🗣️ « Pour la répartition : j'ai fait le cœur vmgit, les tests et la feuille de route. Alexis a fait l'Agent, la gestion des VM et l'infrastructure. Eliott a fait les remotes, l'API du Server, le journal d'audit et la CI. Et Yanis a fait la connexion, les rôles, l'interface et la console, les déploiements et la documentation. Chacun va vous présenter ses parties dans la suite de la vidéo. »

→ Afficher la liste des pull requests fusionnées sur GitHub.

### Scène 4 — Démo : connexion, tableau de bord, supervision · Yanis · 1:00

**À l'écran :** Navigateur (compte admin).

🗣️ « On passe à la démonstration. Tout ce que vous allez voir tourne en vrai : l'interface est sur notre serveur public, et les machines virtuelles tournent sur nos deux hyperviseurs, node-01 et node-02. On commence par se connecter. »

🗣️ « Voici l'adresse de VMHub. Le site est en HTTPS, et la première chose qu'on voit, c'est la page de connexion. »

→ Ouvrir l'adresse de l'interface : page de connexion.

🗣️ « On se connecte avec le compte administrateur. Après le mot de passe, VMHub demande un code à six chiffres, généré par une application sur le téléphone : c'est la double authentification, obligatoire pour tous les comptes. »

→ Se connecter avec « bastien » et le mot de passe, puis saisir le code TOTP du téléphone.

🗣️ « On arrive sur la vue Datacenter. Elle montre d'un coup d'œil nos deux hyperviseurs, s'ils sont en ligne, leurs machines virtuelles, et leur charge processeur, mémoire et disque. »

→ Montrer la vue Datacenter : les deux nœuds en ligne, leurs VM, CPU, RAM et disque.

🗣️ « Si on ouvre node-01, on voit sa supervision en direct. Ces courbes sont mises à jour toutes les dix secondes : les mesures sont envoyées par l'Agent installé sur le nœud, à travers notre tunnel chiffré. »

→ Cliquer sur node-01, onglet Résumé : les graphiques de supervision en direct.

🗣️ « Enfin, dans l'administration, on retrouve les nœuds enrôlés. Chaque Agent a son propre certificat : le serveur ne parle qu'aux nœuds qu'il a lui-même acceptés. »

→ Administration, onglet Nœuds : l'empreinte du certificat de chaque Agent.

### Scène 5 — Démo : créer une VM · Alexis · 1:00

**À l'écran :** Navigateur (compte admin).

🗣️ « Maintenant, on va créer une machine virtuelle à partir de zéro, comme on le ferait sur Proxmox, puis s'y connecter. Ce sera notre VM de démonstration pour toute la suite : un petit serveur web qu'on appelle demo-web. »

🗣️ « On clique sur Nouvelle VM. »

→ Cliquer sur « Nouvelle VM ».

🗣️ « On lui donne un nom, on choisit sur quel hyperviseur elle va tourner, ici node-01, et à partir de quel modèle : Ubuntu Server 24.04. »

→ Nom : demo-web · Nœud : node-01 · Modèle : Ubuntu Server 24.04.

🗣️ « Sous le modèle, VMHub indique le compte avec lequel on se connectera à la VM : ici, ubuntu. »

→ Montrer la ligne « Compte de connexion : ubuntu » sous le modèle.

🗣️ « On choisit les ressources : un processeur, un gigaoctet de mémoire, un disque de dix gigaoctets, et le réseau par défaut. »

→ Ressources : 1 vCPU, 1 Go · disque 10 · réseau default.

🗣️ « Le mot de passe de ce compte est obligatoire, et il faut le confirmer. On laisse la case pour démarrer la VM juste après sa création. »

→ Saisir le mot de passe de démonstration (ex. Demo-2026!) et sa confirmation. Laisser « Démarrer la VM après la création » coché.

🗣️ « On crée la VM. En une dizaine de secondes, elle est créée, démarrée, et surtout déjà versionnée : le message affiche son premier commit. La VM part d'une image cloud officielle dont on vérifie l'empreinte, et cloud-init lui donne son nom, son réseau et son mot de passe. »

→ Cliquer sur « Créer la VM » : message « créée et versionnée (commit …), démarrée ».

🗣️ « Dans le résumé, on voit qu'elle est en marche, le compte de connexion, et son adresse IP, qui apparaît au bout de quelques secondes. »

→ Onglet Résumé : état « en marche », Compte : ubuntu, l'adresse IP apparaît.

### Scène 6 — Démo : se connecter à la VM par la console · Yanis · 0:30

**À l'écran :** Navigateur : onglet Console.

🗣️ « Pour s'y connecter, pas besoin de logiciel : la console de la VM s'affiche directement dans le navigateur. On attend l'invite de connexion et on tape le nom du compte. »

→ Onglet Console : attendre « login: », cliquer dans l'écran, taper ubuntu puis Entrée.

🗣️ « Pour le mot de passe, on utilise ce champ : la VM est en clavier américain, et le champ envoie les caractères tels quels, même avec notre clavier AZERTY. Et voilà, on est connecté. »

→ Dans le champ « Texte à taper dans la VM », coller le mot de passe, « Entrée » coché, cliquer sur « Taper ».

### Scène 7 — Démo : versioning · Bastien · 2:00

**À l'écran :** Navigateur : console et onglets de la VM.

🗣️ « Voici le cœur du projet : le versioning. On va faire exactement ce qu'on ferait avec Git sur du code, mais sur une machine virtuelle entière. On configure la VM, on enregistre cet état dans un commit, on crée une branche pour faire un essai, on casse tout volontairement… et on revient en arrière. »

🗣️ « D'abord, je configure notre serveur : je crée un fichier de configuration du site. »

→ Dans la console, taper : echo site=ok | sudo tee /etc/demo.conf  puis Entrée.

🗣️ « Cette version fonctionne : je vais l'enregistrer dans un commit. J'arrête d'abord la VM, pour que tout ce qu'elle a en mémoire soit bien écrit sur son disque. »

→ Cliquer sur « Arrêter » (en haut) et attendre que l'état passe à « arrêtée ».

🗣️ « Je fais le commit. Techniquement, le disque est figé en lecture seule, et un nouveau disque de travail est posé par-dessus : rien n'est copié, c'est instantané. »

→ Bouton Commit, message « Configuration du site », cliquer sur « Commiter ».

🗣️ « Je veux maintenant tester quelque chose de risqué, sans abîmer cette version. Je crée une branche, test-casse, et je bascule dessus. Comme avec Git, la branche main reste intacte. »

→ Onglet Branches (dans les onglets de la VM) : « Nouvelle branche », nom test-casse, « Créer la branche ». Puis, sur la ligne test-casse de la liste, bouton « Checkout ».

🗣️ « Je redémarre la VM sur cette branche, et je fais une grosse erreur : je supprime le fichier de configuration et je dépose un fichier pirate. »

→ « Démarrer », onglet Console : se reconnecter (ubuntu, mot de passe par le champ), puis taper : sudo rm /etc/demo.conf; echo pirate | sudo tee /etc/casse.txt  puis Entrée.

🗣️ « J'arrête la VM et j'enregistre ces dégâts dans un commit, pour pouvoir les examiner. »

→ « Arrêter », attendre « arrêtée », puis Commit, message « On casse tout », « Commiter ».

🗣️ « Dans l'onglet Versions, le graphe montre les deux branches, main et test-casse, exactement comme un historique Git. Si je clique sur le commit « On casse tout », VMHub me montre ce qui a changé dans la VM, fichier par fichier : le fichier de configuration a été supprimé, le fichier pirate a été ajouté. Ce diff est calculé en lisant directement les disques, sans démarrer la VM. »

→ Onglet Versions : le graphe montre main et test-casse. Cliquer sur le commit « On casse tout » : chaîne qcow2 puis diff (/etc/demo.conf supprimé, /etc/casse.txt ajouté).

🗣️ « Sur le commit précédent, on voit que le fichier des mots de passe, /etc/shadow, a changé : VMHub le signale, mais n'affiche jamais son contenu. C'est pareil pour les clés privées. »

→ Cliquer sur le commit « Configuration du site » : /etc/shadow apparaît « contenu masqué ».

🗣️ « Maintenant, je répare tout : je reviens sur la branche main. Regardez la durée affichée en bas : le retour en arrière prend une fraction de seconde. »

→ La VM est déjà arrêtée. Cliquer sur le menu « test-casse ▾ » (en haut à gauche de l'historique, sous « Démarrer »), puis choisir main. Montrer la notification en bas à gauche : « demo-web est maintenant sur main (0,0x s) ».

🗣️ « Je redémarre et je vérifie : le fichier de configuration est revenu. La VM est réparée, comme si l'erreur n'avait jamais eu lieu. »

→ « Démarrer », Console : se reconnecter, puis cat /etc/demo.conf  affiche site=ok.

### Scène 8 — Erreur volontaire 1 : changements non commités · Bastien · 0:40

**À l'écran :** Navigateur (compte admin).

🗣️ « Le sujet demande de montrer une erreur et la façon dont elle est prise en charge. On va en provoquer deux, volontairement. Première erreur, une erreur de manipulation : je modifie la VM, mais j'oublie de faire un commit. »

→ VM demo-web en marche sur main. Dans la console : echo test | sudo tee /etc/essai.txt

🗣️ « Dès que je l'arrête, VMHub détecte le travail non enregistré et l'affiche dans ce bandeau orange. »

→ « Arrêter » : le bandeau orange « Changements non commités » apparaît.

🗣️ « Si j'essaie quand même de changer de branche, VMHub refuse, exactement comme Git : sinon, mon travail serait perdu. Le message explique pourquoi. »

→ Onglet Branches, « Checkout » sur test-casse : fenêtre « Checkout refusé ».

🗣️ « Ce refus est enregistré dans le journal de la VM, avec sa raison. Forcer le changement est possible, mais c'est une action réservée, et elle est journalisée elle aussi. »

→ « Annuler ». Onglet Journal de la VM : la ligne « checkout · refusé ».

### Scène 9 — Erreur volontaire 2 : droits insuffisants · Yanis · 0:40

**À l'écran :** Fenêtre privée (lecteur), puis fenêtre admin.

🗣️ « Deuxième erreur volontaire : un utilisateur qui essaie de faire ce qu'il n'a pas le droit de faire. On se connecte avec mon compte, qui n'a que le rôle Lecteur. Il existe trois rôles : lecteur, développeur et administrateur. »

→ Fenêtre privée : se connecter avec « yanis » (lecteur) et son code TOTP.

🗣️ « Avec ce compte, on essaie de supprimer la VM… Refusé. Ce n'est pas l'interface qui bloque, c'est le serveur : il vérifie le rôle à chaque action, donc même en contournant l'interface, on ne pourrait pas. »

→ Ouvrir demo-web, « Supprimer », taper le nom, « Supprimer définitivement » : refus « Le rôle Lecteur ne permet pas cette action ».

🗣️ « Côté administrateur, on retrouve cette tentative dans le journal d'audit. Chaque action et chaque refus sont tracés : qui, quoi, quand, depuis quelle adresse, et le résultat. »

→ Fenêtre admin : Administration, Journal d'audit : la ligne « vm.suppression · refusé · yanis ».

### Scène 10 — Démo : push vers node-02 et fork · Eliott · 1:10

**À l'écran :** Navigateur (compte admin).

🗣️ « Jusqu'ici, tout se passait sur un seul hyperviseur. Comme Git a ses dépôts distants, VMHub a ses remotes : on peut pousser une VM versionnée vers un autre hyperviseur. Attention, comme avec git push, on ne déplace pas la VM : on copie son historique. Après le push, elle existera sur node-01 et sur node-02. »

🗣️ « Avant d'envoyer la VM, on enregistre dans un commit le changement laissé par l'erreur précédente : seul ce qui est commité part. »

→ Sur demo-web de node-01 (arrêtée, avec le bandeau orange laissé par l'erreur 1) : Commit, message « Essai », « Commiter ».

🗣️ « On fait un push vers node-02. Comme git push, seules les couches de disque qui manquent sur la destination sont envoyées, et c'est le serveur qui les relaie d'un Agent à l'autre. Le message indique combien de couches sont parties et leur taille. »

→ Bouton Push, destination node-02, branche main, « Envoyer ». (Premier envoi ≈ 1 min : accélérer au montage.)

🗣️ « Dans l'arborescence, demo-web apparaît maintenant sous node-01 et sous node-02. C'est le même dépôt sur deux nœuds, comme un dépôt Git sur deux machines : même nom, même historique, et un prochain push n'enverra que les nouveaux commits. Pour déplacer une VM, il suffit de supprimer l'original après le push. On démarre celle de node-02 : elle a gardé son adresse MAC, donc elle retrouve son réseau. »

→ Montrer l'arborescence : demo-web sous node-01 et sous node-02. Puis node-02, demo-web, « Démarrer », onglet Résumé : l'IP apparaît.

🗣️ « Le fork, c'est différent : on crée une nouvelle VM, indépendante, avec un autre nom, sur le même nœud. De retour sur node-01, on fait un fork de demo-web. Il est créé instantanément, parce qu'il partage les disques figés au lieu de les copier. Il reçoit sa propre adresse MAC, donc sa propre IP. »

→ demo-web de node-01, « Fork », nom demo-web-copie, « Créer le fork ».

### Scène 11 — Démo : réseaux et stockage · Alexis · 0:20

**À l'écran :** Navigateur : node-01.

🗣️ « Pour finir, la gestion de la plateforme : on crée un nouveau réseau virtuel, en NAT, avec son propre sous-réseau. Et dans l'onglet Stockage, on voit les espaces de stockage du nœud et leur occupation. »

→ node-01, onglet Réseaux, « Nouveau réseau » : nom demo-net, mode NAT, sous-réseau 10.50.0.0/24, « Créer le réseau ». Puis onglet Stockage : les pools.

### Scène 12 — Tests · Bastien · 0:40

**À l'écran :** Terminal, puis un fichier de test.

🗣️ « Une démonstration, c'est bien, mais il faut aussi prouver que le code est fiable. Voici comment on l'a testé. »

🗣️ « Je lance la suite de tests : 240 tests, qui couvrent le cœur vmgit, l'API, les droits, et surtout les cas d'erreur. 234 passent ici ; les 6 autres demandent un vrai libvirt et tournent dans un job dédié de la CI. »

→ Terminal PowerShell déjà connecté à node-01 (voir la préparation), dans ~/vmhub-tests : taper .venv/bin/pytest -q  (≈ 1 min 30, accélérer au montage) : 234 réussis, 6 ignorés. Si la connexion a été perdue, recoller la commande SSH de la préparation, puis cd ~/vmhub-tests.

🗣️ « Voici un exemple de test d'erreur : on vérifie que le diff ne montre jamais le contenu d'un fichier sensible. »

→ Ouvrir tests/test_diff_sensible.py.

### Scène 13 — CI GitHub Actions · Eliott · 0:20

**À l'écran :** GitHub : onglet Actions.

🗣️ « Ces tests ne sont pas lancés qu'à la main : ils sont relancés automatiquement à chaque pull request par GitHub Actions. Vérification du style, tests sur trois versions de Python, une vraie VM KVM, et l'installation d'un nœud neuf. On ne fusionne rien tant que tout n'est pas vert. »

→ GitHub, onglet Actions : la CI verte, avec le job « Intégration libvirt (vraie VM KVM) ».

### Scène 14 — Difficultés et limites · Yanis · 1:20

**À l'écran :** README : section 10.

→ Afficher la section 10 du README (limites connues).

🗣️ « Parlons maintenant des difficultés. La première : notre serveur Oracle n'a pas KVM. C'est ce qui nous a amenés à séparer le Server, sur le serveur public, et les Agents, sur les hyperviseurs. »

🗣️ « Nos hyperviseurs sont des VM Hyper-V avec KVM imbriqué : pour que ça marche, il a fallu désactiver la PMU dans ces VM. »

🗣️ « Une VM poussée vers un autre nœud perdait son réseau, parce que son adresse MAC changeait. Et un fork recevait la même adresse IP que sa VM d'origine. Les deux sont corrigés. »

🗣️ « Enfin, les droits des disques : pendant qu'une VM tourne, libvirt donne ses disques à un autre utilisateur, et l'Agent ne pouvait plus faire de commit à chaud. On l'a découvert en testant sur les vrais nœuds, et on l'a corrigé. »

🗣️ « Ces défauts-là, la CI ne pouvait pas les voir, parce qu'elle tourne en root. C'est en rejouant tout le scénario sur les vrais nœuds, le jour du rendu, qu'on les a trouvés et corrigés, avec une fuite du mot de passe haché dans le diff. »

**Les limites**

🗣️ « Passons aux limites. Il n'y a pas de merge de branches, et les vignettes de commit, les pull requests et la CI de VM n'ont pas été réalisées. »

🗣️ « Le commit à chaud ne fige pas le système de fichiers de la VM : pour un commit fiable, on arrête la VM avant. Une VM n'a qu'un seul disque, et sa création copie entièrement le modèle. »

🗣️ « Nos deux nœuds sont sur le même PC : on démontre le multi-hyperviseur, pas la haute disponibilité. Enfin, la console ne se redimensionne pas, et un fork garde le nom de machine de sa VM d'origine. »

### Scène 15 — IA et dépenses · Eliott · 1:10

**À l'écran :** README section 13, puis docs/journal-ia.md.

→ Afficher la section 13 du README (bilan des IA).

🗣️ « Pour finir, l'utilisation de l'IA. Nous avons tous les quatre utilisé Claude, avec le modèle Claude Opus 5.5, chacun dans son propre abonnement Claude Pro à 24 euros. »

🗣️ « Bastien a utilisé Claude Code sur seize sessions, pour le développement, les tests, l'administration des serveurs, le déploiement et la documentation, sans sous-agent. Ses sessions sont détaillées dans le journal. »

🗣️ « Yanis, Alexis et moi l'avons utilisé sur une dizaine de sessions chacun, chacun pour ses parties : la connexion, l'interface et la documentation pour Yanis ; l'Agent, la gestion des VM et l'infrastructure pour Alexis ; et pour moi, les remotes, l'API du Server, le journal d'audit et la CI. »

→ Afficher le total du groupe, puis docs/journal-ia.md.

🗣️ « Au total, le groupe a dépensé 96 euros réels : quatre abonnements individuels, sans double comptage. »

🗣️ « Un exemple où l'IA s'est trompée : les tests écrits avec l'IA passaient dans la CI, mais la CI tourne en root. C'est en testant sur les vrais nœuds qu'on a vu que le commit à chaud échouait sous le compte de service. Conclusion : on ne se fie pas aux tests seuls. »

### Scène 16 — Conclusion · Bastien · 0:20

**À l'écran :** Tableau de bord.

→ Revenir sur le tableau de bord (vue Datacenter).

🗣️ « VMHub versionne de vraies VM KVM sur deux hyperviseurs, avec une interface sécurisée et tout tracé. Le code, les tests, la documentation et ce bilan sont dans le dépôt. Merci. »

---

## 4. Remise à zéro entre deux prises

Dans l'interface (admin) :
1. Supprimer `demo-web` sur **node-01** et sur **node-02**, et `demo-web-copie` (bouton **Supprimer**, taper le nom).

Sur `node-01` (le réseau ne se supprime pas depuis l'interface) :

```bash
sudo virsh net-destroy demo-net
```

```bash
sudo virsh net-undefine demo-net
```

---

## 5. Plan B

| Problème | Que faire |
|---|---|
| Un nœud « injoignable » | Vérifier qu'il est démarré dans Hyper-V, attendre 1 min, recharger la page |
| L'IP n'apparaît pas dans Résumé | Attendre 10 à 20 s (premier démarrage, cloud-init) : elle est relevée toutes les 10 s |
| « login incorrect » dans la console | Taper le mot de passe dans le champ « Texte à taper dans la VM », pas au clavier |
| « Checkout refusé » juste après un commit (scène 7) | Le commit a été fait VM allumée, ou pendant qu'elle s'arrêtait : l'arrêt a écrit sur le disque après le commit. Cliquer « Annuler », attendre « arrêtée », refaire un commit, puis le checkout. Pour une vidéo propre : remise à zéro et refaire la scène 7 |
| Push trop long | Couper au montage (« ×4 » à l'écran) |
| Une prise ratée | Recommencer seulement cette scène : les scènes s'enregistrent séparément |

## 6. Conseils de tournage

- Enregistrer scène par scène, puis monter.
- Ne jamais montrer : le fichier server.env, une clé WireGuard, un lien d'activation ou un jeton d'enrôlement, l'adresse IP publique du PC. Flouter si besoin.
- Après le montage : moins de 15 minutes, chaque membre parle, l'erreur volontaire est bien visible.
