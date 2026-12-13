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

**Actions :**
1. Ouvrir l'adresse de l'interface → page de connexion.
2. Se connecter avec `bastien` + mot de passe → page **MFA** → saisir le code TOTP du téléphone.
3. Arriver sur **Datacenter** : les deux nœuds **en ligne**, leurs VM, CPU / RAM / disque.
4. Cliquer sur **node-01** → onglet **Résumé** : graphiques de supervision **en direct** (mis à jour toutes les 10 s).
5. Cliquer sur **Administration** → onglet **Nœuds** : l'empreinte du certificat de chaque Agent.

**À dire (Yanis) :** « Mot de passe puis code à usage unique : le MFA est obligatoire pour tous les comptes. Les mesures viennent des Agents, à travers le tunnel. »

### Scène 5 — Démo 2 : créer une VM et s'y connecter · Alexis, puis Yanis pour la console · 1:20

**Actions :**
1. Cliquer **Nouvelle VM**.
2. Nom : `demo-web` · Nœud : `node-01` · Modèle : **Ubuntu Server 24.04**.
3. Montrer la ligne **« Compte de connexion : ubuntu »** sous le modèle.
4. Ressources `1 vCPU · 1 Go`, disque `10`, réseau `default`.
5. **Mot de passe** (obligatoire) + confirmation. *Mot de passe à préparer, ex. `Demo-2026!`.* Laisser « Démarrer la VM après la création » coché.
6. **Créer la VM** → message « créée et versionnée (commit …), démarrée » en une dizaine de secondes.
7. Onglet **Résumé** : état « en marche », **Compte : ubuntu**, l'**adresse IP** apparaît en quelques secondes.
8. *(Yanis)* Onglet **Console** : attendre l'invite `login:`, cliquer dans l'écran, taper `ubuntu` + Entrée.
9. Dans le champ **« Texte à taper dans la VM »**, coller le mot de passe, « Entrée à la fin » coché → **Taper** → on est connecté.

**À dire :**
- *(Alexis)* « La VM est créée depuis une image cloud officielle dont on vérifie l'empreinte ; cloud-init règle le nom, le réseau et le mot de passe. Elle est **versionnée dès sa création** : son premier commit existe déjà. »
- *(Yanis)* « La VM est en clavier américain : ce champ envoie les caractères tels quels, quel que soit notre clavier AZERTY. »

### Scène 6 — Démo 3 : versioning · Bastien · 2:00

**Actions :**
1. Dans la console : `echo site=ok | sudo tee /etc/demo.conf` + Entrée.
2. Bouton **Commit** → message `Configuration du site` → **Commiter** (commit **à chaud** : la VM ne s'arrête pas).
3. **Arrêter** la VM (bouton en haut).
4. Onglet **Branches** → **Nouvelle branche** → nom `test-casse` → **Créer la branche** → bouton **Checkout** sur `test-casse`.
5. **Démarrer** → **Console** : se reconnecter (`ubuntu`, mot de passe par le champ) puis taper  
   `sudo rm /etc/demo.conf; echo pirate | sudo tee /etc/casse.txt` + Entrée.
6. **Commit** → message `On casse tout` → **Commiter**.
7. Onglet **Versions** : le **graphe** montre `main` et `test-casse`. Cliquer sur le commit **« On casse tout »** → à droite, la chaîne qcow2 puis le **diff** calculé par libguestfs : `/etc/demo.conf` **supprimé**, `/etc/casse.txt` **ajouté**.
8. Cliquer sur le commit **« Configuration du site »** → dans le diff, `/etc/shadow` apparaît **« contenu masqué »**.
9. **Arrêter** → menu des branches (en haut de l'onglet Versions) → **main** → le checkout prend une fraction de seconde (chrono « Dernier checkout »).
10. **Démarrer** → Console → `cat /etc/demo.conf` → `site=ok` : la VM est réparée.

**À dire :**
- « Un commit fige le disque en lecture seule et pose un disque de travail par-dessus : rien n'est copié. »
- « Le diff lit les fichiers **dans** les disques, sans démarrer la VM. Les fichiers sensibles — mots de passe hachés, clés privées — sont signalés mais leur contenu n'est jamais affiché. »
- « Revenir sur `main` répare la VM en une fraction de seconde. »

### Scène 7 — Erreurs volontaires · Bastien, Yanis, puis Eliott · 1:20

**Erreur 1 — checkout avec des changements non commités (Bastien) :**
1. VM `demo-web` en marche sur `main` : dans la console, `echo test | sudo tee /etc/essai.txt`.
2. **Arrêter** → le bandeau orange « **Changements non commités** » apparaît.
3. Onglet **Branches** → **Checkout** sur `test-casse` → fenêtre **« Checkout refusé »** avec le message du serveur (« la VM a des changements non commités… »).
4. **Annuler**. Onglet **Journal** de la VM : la ligne **`checkout` · `refusé`** avec la raison.

**À dire :** « Comme Git, on refuse de perdre du travail. Forcer est possible mais réservé, et c'est journalisé. »

**Erreur 2 — droits insuffisants (Yanis) :**
1. Fenêtre privée : se connecter avec `yanis` (**lecteur**) + TOTP.
2. Ouvrir `demo-web` → **Supprimer** → taper le nom → **Supprimer définitivement** → refus : « Le rôle Lecteur ne permet pas cette action (… requis) ».
3. Retour dans la fenêtre admin : **Administration** → **Journal d'audit** → la ligne **`vm.suppression` · `refusé` · `yanis`**, avec l'heure et l'adresse IP.

**À dire (Yanis) :** « Trois rôles : lecteur, développeur, admin. Le serveur vérifie le rôle à chaque action, l'interface ne fait qu'afficher. »

**À dire (Eliott, sur le journal d'audit) :** « Chaque action et chaque refus sont tracés : qui, quoi, quand, depuis quelle adresse, et le résultat. »

### Scène 8 — Démo 4 : multi-hyperviseur, stockage, réseaux · Eliott, puis Alexis · 1:30

**Actions :**
1. Sur `demo-web` (arrêtée) : si le bandeau orange est là, **Commit** (`Essai`).
2. Bouton **Push** → Destination `node-02`, branche `main` → **Envoyer** → message : nombre de **couches envoyées** et taille.
3. Dans l'arborescence, **node-02** → `demo-web` → **Démarrer** → onglet **Résumé** : l'IP apparaît (même adresse MAC : la VM garde son réseau).
4. Retour sur `demo-web` de **node-01** → **Fork** → `demo-web-copie` → **Créer le fork** → créée **instantanément**, sans copie de disque.
5. *(Alexis)* **node-01** → onglet **Réseaux** → **Nouveau réseau** → Nom `demo-net`, Mode NAT, Sous-réseau `10.50.0.0/24` → **Créer le réseau** ; onglet **Stockage** : les pools.

**À dire :**
- *(Eliott)* « Comme `git push` : seules les couches absentes de la destination partent, relayées par le Server entre les deux Agents. Un second push après un petit commit n'envoie qu'une couche de quelques Mo. »
- *(Eliott)* « Le fork partage les disques figés : c'est un *linked clone*, quasi gratuit. Il reçoit une nouvelle adresse MAC, donc sa propre IP. »

*(Le push du premier envoi prend ~1 min : l'accélérer au montage, en l'indiquant à l'écran.)*

### Scène 9 — Tests · Bastien, puis Eliott pour la CI · 1:00

**Actions :**
1. Terminal : `pytest -q` (≈ 1 min 30 : accélérer au montage) → **231 réussis, 10 ignorés** (les 10 demandent KVM et libguestfs).
2. *(Eliott)* GitHub → onglet **Actions** : la CI verte, avec le job **« Intégration libvirt (vraie VM KVM) »**.
3. Ouvrir un test d'erreur, par ex. `tests/test_diff_sensible.py` ou un test de jeton d'enrôlement à usage unique dans `tests/test_agent.py`.

**À dire :**
- *(Eliott)* « Lint, tests sur trois versions de Python, une vraie VM KVM dans la CI, et l'installation d'un nœud neuf. »
- *(Bastien)* « 231 tests : le cœur `vmgit`, l'API, les refus et les erreurs. »
- *(Yanis)* « Le jour du rendu, on a rejoué tout le scénario sur les vrais nœuds : ça a trouvé trois défauts invisibles pour la CI, qui tourne en root — on les a corrigés (#87, #88), plus une fuite du mot de passe haché dans le diff (#91). »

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

**Chacun dit :** son outil et son modèle, à quoi il lui a servi, s'il a utilisé des agents ou sous-agents, les tokens (« non disponible » si l'outil ne les affiche pas), ce qu'il a dépensé.

- **Bastien** : Claude Code, modèle Claude Opus 5.5 (Claude Pro, 24 €) — développement, tests, administration, déploiement, documentation ; pas de sous-agent ; tokens non disponibles ; sessions détaillées dans le journal.
- **Yanis** : Claude Pro, 24 €. · **Alexis** : Claude Pro, 24 €. · **Eliott** : ChatGPT, 24 €. *(Chacun précise à quoi il l'a utilisé.)*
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
| Push trop long | Couper au montage (« ×4 » à l'écran) |
| Une prise ratée | Recommencer **seulement cette scène** (les scènes s'enregistrent séparément) |

## 6. Conseils de tournage

- Enregistrer **scène par scène**, puis monter.
- Ne jamais montrer : un mot de passe en clair, le fichier `server.env`, une clé WireGuard, un lien d'activation ou un jeton d'enrôlement, l'adresse IP publique du PC. Flouter si besoin.
- Après le montage : **moins de 15 minutes**, **chaque membre parle**, l'**erreur volontaire** est bien visible.
