# Vidéo de rendu — script et checklist

**Durée : 15 minutes maximum.** Chaque membre parle. La vidéo montre l'architecture et la répartition des tâches, une démo réelle, **une erreur volontaire et sa prise en charge**, les tests, les difficultés et les limites, et l'utilisation de l'IA avec les dépenses.

Les rôles ci-dessous reprennent la répartition du README (section 12) : **M1** cœur vmgit, **M2** Agent et gestion, **M3** infrastructure et CI, **M4** Server et interface web. Remplacer par les prénoms.

> **Règle d'or : on ne montre que ce qui marche vraiment.** Vignettes de commit, pull requests et CI de VM ne sont pas réalisés : on les cite dans les limites, on ne les montre pas. La console, la supervision, les modèles de VM, le stockage et les réseaux sont réels : on peut les montrer.

---

## Avant le tournage

| Fait | Vérification |
|---|---|
| ☐ | Le PC est allumé, `node-01` et `node-02` sont démarrés dans Hyper-V |
| ☐ | Tunnel WireGuard actif : `wg show` sur le serveur montre les deux nœuds avec un *handshake* récent |
| ☐ | Interface en ligne en HTTPS, les deux nœuds sont **en ligne** dans Administration → Nœuds |
| ☐ | Une VM de démo propre sur `node-01`, créée depuis le modèle **Ubuntu 24.04** (bouton « Nouvelle VM »), avec un `main` contenant au moins 2 commits, **éteinte** |
| ☐ | Mémoire libre sur le PC : `node-01` (6 Go) et `node-02` (4 Go) démarrés, VM de démo à 1 Go |
| ☐ | Rien de la VM de démo sur `node-02` (pour montrer le push) |
| ☐ | Tag **`demo-propre`** posé sur le dépôt Git (`git tag demo-propre && git push origin demo-propre`) |
| ☐ | Trois comptes prêts : un **admin**, un **développeur**, un **lecteur**, avec le TOTP sur un téléphone à l'écran |
| ☐ | Terminal SSH ouvert sur `node-01`, police agrandie (≥ 16 pt), historique vidé |
| ☐ | Navigateur en plein écran, zoom 125 %, onglets inutiles fermés, notifications coupées |
| ☐ | `pytest` lancé une fois avant, pour connaître le nombre de tests et la durée |
| ☐ | Bilan IA rempli (README, section 13) : les chiffres à dire sont prêts |

Remise à zéro entre deux prises : `vmgit checkout main --force` sur la VM de démo, et suppression de la VM et de son dépôt sur `node-02`.

---

## Déroulé (15 min)

| # | Temps | Qui | Écran | Ce qu'on dit / ce qu'on fait |
|---|---|---|---|---|
| 1 | 0:00 – 1:00 | M1 | README, titre | **Le concept** : « Git pour les machines virtuelles ». On versionne l'état complet d'une VM : commit, branche, checkout, diff, push vers un autre hyperviseur. Cas d'usage : TP d'étudiants, tests de mises à jour risquées. |
| 2 | 1:00 – 2:30 | M3 | Schéma de déploiement (README, section 3) | **Architecture** : serveur Oracle public (Caddy + VMHub Server, sans KVM) ; PC sous Hyper-V avec `node-01` et `node-02` en KVM imbriqué ; tunnel WireGuard ouvert depuis le PC ; Server ↔ Agents en TLS mutuel. Rien n'est exposé côté PC. |
| 3 | 2:30 – 3:15 | M4 | Schéma logique | Un seul cœur, la bibliothèque `vmhub` : l'Agent l'expose, `vmgit` l'appelle en local. Ce qui est réutilisé (libvirt, qemu-img, libguestfs) et ce qui est développé. Montrer la légende « pointillés = non réalisé ». |
| 4 | 3:15 – 4:00 | Chacun, 10 s | Tableau « Équipe » | **Répartition des tâches** : chacun dit son module en une phrase. Montrer le tableau GitHub Projects et quelques PR fusionnées. |
| 5 | 4:00 – 5:00 | M4 | Navigateur | **Connexion** du compte admin : mot de passe puis code TOTP. Tableau de bord : deux nœuds en ligne, **supervision en direct** (CPU, RAM, disque, graphique sur la page d'un nœud). **Nouvelle VM** depuis le modèle Ubuntu : prête et versionnée en une dizaine de secondes. Administration → Nœuds : empreinte du certificat de chaque Agent. |
| 6 | 5:00 – 6:30 | M1 | Onglet Versions + terminal `node-01` | **Versioning** : `vmgit log --graph`, créer la branche `test-casse`, faire basculer la VM dessus, la démarrer et la « casser » depuis l'onglet **Console** du navigateur (suppression d'un fichier de configuration), l'arrêter, commit. Le graphe se met à jour dans l'interface. |
| 7 | 6:30 – 7:30 | M1 | Onglet Versions | **Diff** entre `main` et `test-casse` : fichiers ajoutés / modifiés / supprimés lus dans le disque avec libguestfs, diff texte du fichier de configuration. Puis `checkout main` : la VM est réparée, le **chrono** affiche la durée. |
| 8 | 7:30 – 9:00 | M2 + M4 | Navigateur + terminal | **Erreur volontaire 1** : modifier la VM sans commit, puis `checkout main` → **refusé** (« la VM a des changements non commités »). Montrer la ligne `refusé` dans le journal d'audit de la VM. **Erreur volontaire 2** : se connecter en **lecteur** et tenter de supprimer une branche → **refusé** (« rôle insuffisant »), ligne visible dans Administration → Journal d'audit avec l'IP et le compte. Conclure : l'erreur est détectée, expliquée à l'utilisateur et tracée. |
| 9 | 9:00 – 10:30 | M2 | Navigateur + `node-02` | **Multi-hyperviseur** : **push** de `main` de `node-01` vers `node-02` (seules les couches qcow2 manquantes partent), démarrage de la VM sur `node-02`. **Fork** instantané d'une VM (*linked clone*). Stockage et réseaux : liste des pools et réseaux des deux nœuds, création d'un réseau NAT (journalisée). |
| 10 | 10:30 – 11:30 | M3 | Terminal + GitHub Actions | **Tests** : `pytest` (nombre de tests, durée), la CI GitHub verte avec le test libvirt réel. Montrer un test d'erreur (référence corrompue dans `.vmgit/` détectée — `test_reference_corrompue` ; jeton d'enrôlement à usage unique — `test_jeton_usage_unique_et_lie_au_noeud`). Résultat du scan des secrets (README, section 8). |
| 11 | 11:30 – 13:00 | Chacun, ~20 s | README, section 10 | **Difficultés et limites** : pas de KVM chez Oracle (d'où l'architecture Server / Agents) ; KVM imbriqué dans Hyper-V ; dates du diff à la nanoseconde (#65) ; VM poussée qui perd son réseau (#63 : l'adresse MAC est maintenant gardée quand la VM change de nœud, et les VM créées depuis un modèle ont un réseau indépendant de la MAC) ; libguestfs bloqué par l'isolation systemd de l'Agent (#71). Ce qui n'est pas fait : vignettes, PR et CI de VM, pas de `merge`. Dire honnêtement ce qui manque. |
| 12 | 13:00 – 14:30 | Chacun, ~20 s | README, section 13 + `docs/journal-ia.md` | **IA** : outils et modèles utilisés par chacun, à quoi ils ont servi, agents et sous-agents, tokens, **dépenses réelles et estimées**, total du groupe. Un exemple où l'IA s'est trompée et comment on l'a repéré. |
| 13 | 14:30 – 15:00 | M1 | Tableau de bord | Conclusion en une phrase, lien du dépôt. |

Prévoir **30 secondes de marge** : si une étape déborde, raccourcir la 9 (stockage et réseaux) ou la 4.

---

## Conseils de tournage

- Enregistrer **par séquence** (une prise par ligne du tableau), puis monter : une erreur ne fait pas tout recommencer.
- Les opérations longues (push, diff) peuvent être **accélérées au montage**, en le signalant à l'écran (« ×4 »).
- Ne jamais montrer à l'écran : le fichier `server.env` du serveur, une clé WireGuard, un lien d'activation ou un jeton d'enrôlement en clair, l'IP publique du PC. Flouter si besoin.
- Après le tournage : vérifier que la vidéo fait **moins de 15 minutes**, que chaque membre parle, et que l'erreur volontaire est bien visible.
