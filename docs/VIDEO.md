# Vidéo de rendu — script de tournage

**Durée : 15 minutes maximum. Chaque membre parle.** Le sujet demande : le projet, son architecture et la répartition des tâches ; une **démonstration réelle** ; **une erreur volontaire et sa prise en charge** ; les tests, les difficultés et les limites ; un résumé de l'utilisation de l'IA et des dépenses.

**Qui parle :** **Bastien** (B), **Yanis** (Y), **Alexis** (A), **Eliott** (E). Chacun présente et démontre **les parties qu'il a réalisées** (README, section 12) : Bastien le cœur `vmgit` et les tests, Alexis l'Agent, la gestion des VM et l'infrastructure, Eliott les remotes, l'audit et la CI, Yanis la connexion, les rôles, l'interface et la console. Chacun dit **avec ses propres mots ce qu'il a réellement fait** (scène 3) : le formateur peut comparer avec le dépôt.

> **Règle d'or : on ne montre que ce qui marche vraiment.** Vignettes de commit, pull requests et CI de VM ne sont pas réalisées : on les cite dans les limites, on ne les montre pas.

---

## 1. Préparation (avant d'enregistrer)

| ✓ | Quoi | Comment |
|---|---|---|
| ☐ | PC allumé, `node-01` et `node-02` démarrés | Hyper-V, ou `Start-VM node-01, node-02` (PowerShell) ; attendre ~1 min |
| ☐ | Les deux nœuds **en ligne** | Interface → Administration → onglet **Nœuds** : deux nœuds « en ligne » |
| ☐ | Modèle Ubuntu présent sur `node-01` | Interface → **Modèles de VM** : « Ubuntu Server 24.04 » sur node-01 et node-02 |
| ☐ | **Rien** qui s'appelle `demo-web` sur les deux nœuds | Sinon le supprimer (voir « Remise à zéro ») |
| ☐ | Deux comptes prêts : `bastien` (**admin**) et `yanis` (**lecteur**), TOTP sur un téléphone | `eliott` n'est pas activé : pas nécessaire pour la vidéo |
| ☐ | Deux navigateurs : un normal (admin), une **fenêtre privée** (lecteur, pour l'erreur 2) | Plein écran, zoom 125 %, notifications coupées |
| ☐ | Un terminal agrandi (police ≥ 16 pt) sur un nœud, avec le dépôt | Pour `pytest` (scène 9) |
| ☐ | README à jour : sections 12 (contributions) et 13 (bilan IA) remplies | Les scènes 3 et 11 les affichent |
| ☐ | Tag **`demo-propre`** posé juste avant le tournage | `git tag demo-propre && git push origin demo-propre` |

Adresse de l'interface : **https://vmhub.145-241-168-34.sslip.io** (serveur public, sans KVM ; les VM tournent sur node-01 et node-02).

---

## 2. Vue d'ensemble (≈ 14 min 30)

| # | Temps | Qui | Partie | À l'écran |
|---|---|---|---|---|
| 1 | 0:00 – 0:50 | B | Présentation du projet | README (titre, section 1) |
| 2 | 0:50 – 2:20 | A | Architecture | README section 3 (schémas) |
| 3 | 2:20 – 3:20 | Tous | Composants réutilisés / développés, qui a fait quoi | README sections 5 et 12, GitHub (PR, tableau) |
| 4 | 3:20 – 4:20 | Y | Démo 1 : connexion, tableau de bord, supervision | Navigateur |
| 5 | 4:20 – 5:40 | A + Y | Démo 2 : créer une VM, s'y connecter par la console | Navigateur |
| 6 | 5:40 – 7:40 | B | Démo 3 : versioning (commit, branche, casse, diff, retour) | Navigateur |
| 7 | 7:40 – 9:00 | B + Y + E | **Erreurs volontaires** et leur prise en charge | Navigateur (admin + fenêtre privée) |
| 8 | 9:00 – 10:30 | E + A | Démo 4 : multi-hyperviseur (push, fork), stockage, réseaux | Navigateur |
| 9 | 10:30 – 11:30 | B + E | Tests | Terminal + GitHub Actions |
| 10 | 11:30 – 12:50 | Y puis tous | Difficultés et limites | README section 10 |
| 11 | 12:50 – 14:10 | Chacun | IA et dépenses | README section 13, `docs/journal-ia.md` |
| 12 | 14:10 – 14:30 | B | Conclusion | Tableau de bord |

---

## 3. Déroulé détaillé

### Scène 1 — Présentation du projet · Bastien · 0:50

**À l'écran :** README, titre et section 1.

**À dire :**
- « VMHub, c'est **Git pour les machines virtuelles**, sur KVM : on fait des commits de l'état complet d'une VM, des branches, des retours en arrière, des diff de fichiers, et on pousse une VM vers un autre hyperviseur. »
- « C'est le **parcours A** : une plateforme de gestion avec authentification, inventaire, création, démarrage, arrêt, suppression, stockage, réseaux et snapshots — nos snapshots, ce sont les commits. »
- Cas d'usage : un TP d'étudiants qu'on remet à zéro en une seconde ; tester une mise à jour risquée sur une branche.

### Scène 2 — Architecture · Alexis · 1:30

**À l'écran :** README section 3, schéma de déploiement puis schéma logique.

**À dire :**
- Le **serveur Oracle** public n'a pas KVM : il héberge Caddy (HTTPS) et **VMHub Server** (interface, API, comptes, MFA, journal).
- Les **hyperviseurs** `node-01` et `node-02` sont deux VM Hyper-V avec KVM imbriqué, chacune avec un **VMHub Agent**.
- Un tunnel **WireGuard** relie les nœuds au serveur ; le Server et les Agents se parlent en **TLS mutuel** (certificats signés par notre autorité interne). Rien n'est exposé côté PC.
- Une seule bibliothèque, `vmhub`, contient le cœur : l'Agent l'expose au Server, la commande `vmgit` l'utilise en local.
- Un commit = une couche qcow2 figée ; une branche = un disque de travail posé sur cette chaîne.

### Scène 3 — Réutilisé / développé, répartition · tous · 1:00

**À l'écran :** README section 5 (tableau « Réutilisé / Développé »), puis section 12, puis la liste des pull requests fusionnées sur GitHub.

**À dire :**
- **Réutilisé** : KVM/QEMU, libvirt, qemu-img, libguestfs, images cloud Ubuntu/Debian et cloud-init, noVNC, FastAPI.
- **Développé** : le format de dépôt `.vmgit/` et `vmgit`, le Server, l'Agent, l'enrôlement et le TLS mutuel, les remotes (push, pull, clone, fork), l'interface, la supervision, la création de VM.
- **Chacun (≈ 10 s)** : « Moi, j'ai … » — ce qu'il a **réellement** fait (comme écrit dans la section 12).

### Scène 4 — Démo 1 : connexion, tableau de bord, supervision · Yanis · 1:00

> **Comment lire les démos :** chaque scène commence par une phrase d'introduction, puis chaque action est précédée de ce qu'on dit (🗣️). On parle **pendant** qu'on clique : la phrase annonce ce qui va se passer, l'action le montre.

**Introduction (Yanis) :** « On passe à la démonstration. Tout ce que vous allez voir tourne en vrai : l'interface est sur notre serveur public, et les machines virtuelles tournent sur nos deux hyperviseurs, node-01 et node-02. On commence par se connecter. »

1. 🗣️ « Voici l'adresse de VMHub. Le site est en HTTPS, et la première chose qu'on voit, c'est la page de connexion. »  
   → Ouvrir l'adresse de l'interface → page de connexion.
2. 🗣️ « Je me connecte avec le compte administrateur. Après le mot de passe, VMHub demande un code à six chiffres, généré par une application sur mon téléphone : c'est la double authentification, obligatoire pour tous les comptes. »  
   → Se connecter avec `bastien` + mot de passe → page **MFA** → saisir le code TOTP du téléphone.
3. 🗣️ « On arrive sur la vue Datacenter : elle montre d'un coup d'œil nos deux hyperviseurs, s'ils sont en ligne, leurs machines virtuelles, et leur charge processeur, mémoire et disque. »  
   → Arriver sur **Datacenter** : les deux nœuds **en ligne**, leurs VM, CPU / RAM / disque.
4. 🗣️ « Si j'ouvre node-01, je vois sa supervision en direct. Ces courbes sont mises à jour toutes les dix secondes : les mesures sont envoyées par l'Agent installé sur le nœud, à travers notre tunnel chiffré. »  
   → Cliquer sur **node-01** → onglet **Résumé** : graphiques de supervision **en direct**.
5. 🗣️ « Enfin, dans l'administration, on retrouve les nœuds enrôlés. Chaque Agent a son propre certificat : le serveur ne parle qu'aux nœuds qu'il a lui-même acceptés. »  
   → Cliquer sur **Administration** → onglet **Nœuds** : l'empreinte du certificat de chaque Agent.

### Scène 5 — Démo 2 : créer une VM et s'y connecter · Alexis, puis Yanis pour la console · 1:20

**Introduction (Alexis) :** « Maintenant, on va créer une machine virtuelle à partir de zéro, comme on le ferait sur Proxmox, puis s'y connecter. Ce sera notre VM de démonstration pour toute la suite : un petit serveur web qu'on appelle demo-web. »

1. 🗣️ « Je clique sur Nouvelle VM. »  
   → Cliquer **Nouvelle VM**.
2. 🗣️ « Je lui donne un nom, je choisis sur quel hyperviseur elle va tourner, ici node-01, et à partir de quel modèle : Ubuntu Server 24.04. »  
   → Nom : `demo-web` · Nœud : `node-01` · Modèle : **Ubuntu Server 24.04**.
3. 🗣️ « Sous le modèle, VMHub indique le compte avec lequel on se connectera à la VM : ici, ubuntu. »  
   → Montrer la ligne **« Compte de connexion : ubuntu »** sous le modèle.
4. 🗣️ « Je choisis les ressources : un processeur, un gigaoctet de mémoire, un disque de dix gigaoctets, et le réseau par défaut. »  
   → Ressources `1 vCPU · 1 Go`, disque `10`, réseau `default`.
5. 🗣️ « Le mot de passe de ce compte est obligatoire, et il faut le confirmer. Je laisse la case pour démarrer la VM juste après sa création. »  
   → **Mot de passe** + confirmation. *Mot de passe à préparer, ex. `Demo-2026!`.* Laisser « Démarrer la VM après la création » coché.
6. 🗣️ « Je crée la VM. En une dizaine de secondes, elle est créée, démarrée, et surtout déjà versionnée : le message affiche son premier commit. La VM part d'une image cloud officielle dont on vérifie l'empreinte, et cloud-init lui donne son nom, son réseau et son mot de passe. »  
   → **Créer la VM** → message « créée et versionnée (commit …), démarrée ».
7. 🗣️ « Dans le résumé, on voit qu'elle est en marche, le compte de connexion, et son adresse IP, qui apparaît au bout de quelques secondes. »  
   → Onglet **Résumé** : état « en marche », **Compte : ubuntu**, l'**adresse IP**.
8. *(Yanis)* 🗣️ « Pour s'y connecter, pas besoin de logiciel : la console de la VM s'affiche directement dans le navigateur. J'attends l'invite de connexion et je tape le nom du compte. »  
   → Onglet **Console** : attendre l'invite `login:`, cliquer dans l'écran, taper `ubuntu` + Entrée.
9. *(Yanis)* 🗣️ « Pour le mot de passe, j'utilise ce champ : la VM est en clavier américain, et le champ envoie les caractères tels quels, même avec notre clavier AZERTY. Et voilà, on est connecté. »  
   → Dans le champ **« Texte à taper dans la VM »**, coller le mot de passe, « Entrée à la fin » coché → **Taper**.

### Scène 6 — Démo 3 : versioning · Bastien · 2:00

**Introduction (Bastien) :** « Voici le cœur du projet : le versioning. On va faire exactement ce qu'on ferait avec Git sur du code, mais sur une machine virtuelle entière. On configure la VM, on enregistre cet état dans un commit, on crée une branche pour faire un essai, on casse tout volontairement… et on revient en arrière. »

1. 🗣️ « D'abord, je configure notre serveur : je crée un fichier de configuration du site. »  
   → Dans la console : `echo site=ok | sudo tee /etc/demo.conf; sync` + Entrée. **Ne pas oublier `sync`** : il écrit le fichier sur le disque tout de suite, sinon le commit à chaud ne le contient pas (voir Plan B).
2. 🗣️ « Cette VM fonctionne : je l'enregistre dans un commit. Le commit se fait à chaud, la VM ne s'arrête pas. Techniquement, son disque est figé en lecture seule, et un nouveau disque de travail est posé par-dessus : rien n'est copié. »  
   → Bouton **Commit** → message `Configuration du site` → **Commiter**.
3. 🗣️ « Je veux maintenant tester quelque chose de risqué, sans abîmer cette version. J'arrête la VM… »  
   → **Arrêter** la VM (bouton en haut).
4. 🗣️ « … et je crée une branche, test-casse, sur laquelle je bascule. Comme avec Git, la branche main reste intacte. »  
   → Onglet **Branches** → **Nouvelle branche** → nom `test-casse` → **Créer la branche** → bouton **Checkout** sur `test-casse`.
5. 🗣️ « Je redémarre la VM sur cette branche, et je fais une grosse erreur : je supprime le fichier de configuration et je dépose un fichier pirate. »  
   → **Démarrer** → **Console** : se reconnecter (`ubuntu`, mot de passe par le champ) puis taper  
   `sudo rm /etc/demo.conf; echo pirate | sudo tee /etc/casse.txt; sync` + Entrée.
6. 🗣️ « J'enregistre ces dégâts dans un commit, pour pouvoir les examiner. »  
   → **Commit** → message `On casse tout` → **Commiter**.
7. 🗣️ « Dans l'onglet Versions, le graphe montre les deux branches, main et test-casse, exactement comme un historique Git. Si je clique sur le commit « On casse tout », VMHub me montre ce qui a changé dans la VM, fichier par fichier : le fichier de configuration a été supprimé, le fichier pirate a été ajouté. Ce diff est calculé en lisant directement les disques, sans démarrer la VM. »  
   → Onglet **Versions** : le **graphe** montre `main` et `test-casse`. Cliquer sur le commit **« On casse tout »** → la chaîne qcow2 puis le **diff** : `/etc/demo.conf` **supprimé**, `/etc/casse.txt` **ajouté**.
8. 🗣️ « Sur le commit précédent, on voit que le fichier des mots de passe, /etc/shadow, a changé : VMHub le signale, mais n'affiche jamais son contenu. C'est pareil pour les clés privées. »  
   → Cliquer sur le commit **« Configuration du site »** → `/etc/shadow` apparaît **« contenu masqué »**.
9. 🗣️ « Maintenant, je répare tout. J'arrête la VM et je reviens sur la branche main. Regardez le chronomètre : le retour en arrière prend une fraction de seconde. »  
   → **Arrêter** → menu des branches (en haut de l'onglet Versions) → **main** → chrono « Dernier checkout ».
10. 🗣️ « Je redémarre et je vérifie : le fichier de configuration est revenu. La VM est réparée, comme si l'erreur n'avait jamais eu lieu. »  
    → **Démarrer** → Console → `cat /etc/demo.conf` → `site=ok`.

### Scène 7 — Erreurs volontaires · Bastien, Yanis, puis Eliott · 1:20

**Introduction (Bastien) :** « Le sujet demande de montrer une erreur et la façon dont elle est prise en charge. On va en provoquer deux, volontairement : une erreur de manipulation, puis un utilisateur qui essaie de faire quelque chose qu'il n'a pas le droit de faire. »

**Erreur 1 — checkout avec des changements non commités (Bastien) :**

1. 🗣️ « Première erreur : je modifie la VM, mais j'oublie de faire un commit. »  
   → VM `demo-web` en marche sur `main` : dans la console, `echo test | sudo tee /etc/essai.txt`.
2. 🗣️ « Dès que je l'arrête, VMHub détecte le travail non enregistré et l'affiche dans ce bandeau orange. »  
   → **Arrêter** → le bandeau orange « **Changements non commités** » apparaît.
3. 🗣️ « Si j'essaie quand même de changer de branche, VMHub refuse, exactement comme Git : sinon, mon travail serait perdu. Le message explique pourquoi. »  
   → Onglet **Branches** → **Checkout** sur `test-casse` → fenêtre **« Checkout refusé »**.
4. 🗣️ « Ce refus est enregistré dans le journal de la VM, avec sa raison. Forcer le changement est possible, mais c'est une action réservée, et elle est journalisée elle aussi. »  
   → **Annuler**. Onglet **Journal** de la VM : la ligne **`checkout` · `refusé`**.

**Erreur 2 — droits insuffisants (Yanis) :**

1. 🗣️ « Deuxième erreur : je me connecte avec mon compte, qui n'a que le rôle Lecteur. Il existe trois rôles : lecteur, développeur et administrateur. »  
   → Fenêtre privée : se connecter avec `yanis` (**lecteur**) + TOTP.
2. 🗣️ « En tant que lecteur, j'essaie de supprimer la VM… Refusé. Ce n'est pas l'interface qui bloque, c'est le serveur : il vérifie le rôle à chaque action, donc même en contournant l'interface, on ne pourrait pas. »  
   → Ouvrir `demo-web` → **Supprimer** → taper le nom → **Supprimer définitivement** → refus : « Le rôle Lecteur ne permet pas cette action (… requis) ».
3. *(Eliott)* 🗣️ « Côté administrateur, on retrouve cette tentative dans le journal d'audit. Chaque action et chaque refus sont tracés : qui, quoi, quand, depuis quelle adresse, et le résultat. »  
   → Fenêtre admin : **Administration** → **Journal d'audit** → la ligne **`vm.suppression` · `refusé` · `yanis`**.

### Scène 8 — Démo 4 : multi-hyperviseur, stockage, réseaux · Eliott, puis Alexis · 1:30

**Introduction (Eliott) :** « Jusqu'ici, tout se passait sur un seul hyperviseur. Mais comme Git a ses dépôts distants, VMHub peut envoyer une VM d'un hyperviseur à un autre. On va pousser demo-web de node-01 vers node-02, puis en faire une copie instantanée. »

1. 🗣️ « Avant d'envoyer la VM, j'enregistre les derniers changements dans un commit. »  
   → Sur `demo-web` (arrêtée) : si le bandeau orange est là, **Commit** (`Essai`).
2. 🗣️ « Je fais un push vers node-02. Comme git push, seules les couches de disque qui manquent sur la destination sont envoyées, et c'est le serveur qui les relaie d'un Agent à l'autre. Le message indique combien de couches sont parties et leur taille. »  
   → Bouton **Push** → Destination `node-02`, branche `main` → **Envoyer**.
3. 🗣️ « La VM est maintenant sur node-02. Je la démarre : elle a gardé son adresse MAC, donc elle retrouve son réseau. »  
   → Dans l'arborescence, **node-02** → `demo-web` → **Démarrer** → onglet **Résumé** : l'IP apparaît.
4. 🗣️ « De retour sur node-01, je fais un fork : une copie de la VM. Elle est créée instantanément, parce qu'elle partage les disques figés au lieu de les copier. Elle reçoit sa propre adresse MAC, donc sa propre IP. »  
   → `demo-web` de **node-01** → **Fork** → `demo-web-copie` → **Créer le fork**.
5. *(Alexis)* 🗣️ « Pour finir, la gestion de la plateforme : je crée un nouveau réseau virtuel, en NAT, avec son propre sous-réseau. Et dans l'onglet Stockage, on voit les espaces de stockage du nœud et leur occupation. »  
   → **node-01** → onglet **Réseaux** → **Nouveau réseau** → Nom `demo-net`, Mode NAT, Sous-réseau `10.50.0.0/24` → **Créer le réseau** ; onglet **Stockage** : les pools.

*(Le push du premier envoi prend ~1 min : l'accélérer au montage, en l'indiquant à l'écran.)*

### Scène 9 — Tests · Bastien, puis Eliott pour la CI · 1:00

**Introduction (Bastien) :** « Une démonstration, c'est bien, mais il faut aussi prouver que le code est fiable. Voici comment on l'a testé. »

1. 🗣️ « Je lance la suite de tests : 238 tests, qui couvrent le cœur vmgit, l'API, les droits, et surtout les cas d'erreur. 232 passent ici ; les 6 autres demandent un vrai KVM et tournent dans la CI. »  
   → Terminal : `pytest -q` (≈ 1 min 30 : accélérer au montage) → **232 réussis, 6 ignorés**.
2. *(Eliott)* 🗣️ « Ces tests sont relancés automatiquement à chaque pull request par GitHub Actions : vérification du style, tests sur trois versions de Python, une vraie VM KVM, et l'installation d'un nœud neuf. On ne fusionne rien tant que tout n'est pas vert. »  
   → GitHub → onglet **Actions** : la CI verte, avec le job **« Intégration libvirt (vraie VM KVM) »**.
3. 🗣️ « Voici un exemple de test d'erreur : on vérifie que le diff ne montre jamais le contenu d'un fichier sensible. »  
   → Ouvrir `tests/test_diff_sensible.py` (ou le test du jeton d'enrôlement à usage unique dans `tests/test_agent.py`).

**Pour conclure (Yanis) :** « Le jour du rendu, on a aussi rejoué tout le scénario sur les vrais nœuds. Ça a révélé des défauts invisibles pour la CI, qui tourne en root : des droits sur les disques et des adresses IP en double. On les a corrigés, ainsi qu'une fuite du mot de passe haché dans le diff. »

### Scène 10 — Difficultés et limites · Yanis, puis chacun une phrase · 1:20

**À l'écran :** README section 10.

**Difficultés (Yanis) :**
- Pas de KVM chez Oracle → architecture Server / Agents.
- KVM imbriqué dans Hyper-V : il faut couper la PMU de la VM.
- Une VM poussée perdait son réseau (MAC changée, #63) ; un fork recevait la même IP que sa VM d'origine (#88).
- Les droits des disques : libvirt les donne à `libvirt-qemu` pendant que la VM tourne (#87).

**Limites (une par personne) :**
- Pas de `merge` de branches ; vignettes de commit, pull requests et CI de VM non réalisées.
- Un seul disque par VM ; copie complète du modèle à la création.
- Les deux nœuds sont sur le même PC : on démontre le multi-hyperviseur, pas la haute disponibilité.
- La console n'a pas de redimensionnement ; un fork garde le nom de machine de sa VM d'origine.

### Scène 11 — IA et dépenses · chacun ≈ 20 s · 1:20

**À l'écran :** README section 13, puis `docs/journal-ia.md`.

**Chacun dit :** son outil et son modèle, à quoi il lui a servi, s'il a utilisé des agents ou sous-agents, ce qu'il a dépensé.

- **Bastien** : Claude Code, modèle Claude Opus 5.5 (Claude Pro, 24 €) — développement, tests, administration, déploiement, documentation ; pas de sous-agent ; sessions détaillées dans le journal.
- **Yanis** : Claude Opus 5.5 (Claude Pro, 24 €). · **Alexis** : Claude Opus 5.5 (Claude Pro, 24 €). · **Eliott** : Claude Opus 5.5 (Claude Pro, 24 €). *(Chacun précise à quoi il l'a utilisé.)*
- **Total du groupe : 96 € réels**, sans double comptage (quatre abonnements individuels).
- **Un exemple où l'IA s'est trompée** (Bastien) : les tests écrits avec l'IA passaient dans la CI, mais celle-ci tourne en root ; c'est en testant sur les vrais nœuds qu'on a vu que le commit à chaud échouait sous le compte de service. On ne se fie pas aux tests seuls.

### Scène 12 — Conclusion · Bastien · 0:20

**À l'écran :** tableau de bord.

**À dire :** « VMHub versionne de vraies VM KVM sur deux hyperviseurs, avec une interface sécurisée et tout tracé. Le code, les tests, la documentation et ce bilan sont dans le dépôt. Merci. »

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
| L'IP n'apparaît pas dans Résumé | Attendre 10–20 s (premier démarrage, cloud-init), elle est relevée toutes les 10 s |
| `login incorrect` dans la console | Taper le mot de passe dans le champ « Texte à taper dans la VM », pas au clavier |
| `rm: cannot remove '/etc/demo.conf'` (scène 6) ou diff vide | Le `sync` a été oublié avant le commit à chaud : la VM n'avait pas encore écrit le fichier sur son disque. Remettre à zéro et refaire la scène 6 avec `; sync` à la fin des commandes |
| Push trop long | Couper au montage (« ×4 » à l'écran) |
| Une prise ratée | Recommencer **seulement cette scène** (les scènes s'enregistrent séparément) |

## 6. Conseils de tournage

- Enregistrer **scène par scène**, puis monter.
- Ne jamais montrer : un mot de passe en clair, le fichier `server.env`, une clé WireGuard, un lien d'activation ou un jeton d'enrôlement, l'adresse IP publique du PC. Flouter si besoin.
- Après le montage : **moins de 15 minutes**, **chaque membre parle**, l'**erreur volontaire** est bien visible.
