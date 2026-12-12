# node-01 dans Hyper-V : note de reprise

> Note de travail pour la session Claude Code lancée **sur le PC Windows**. À fusionner dans [INFRASTRUCTURE.md](INFRASTRUCTURE.md) une fois node-01 en place.

## Décision (12 déc. 2026)

Le PC (32 Go) **garde Windows 11 Professionnel**. Ubuntu n'est donc pas installé directement dessus, contrairement à ce que prévoit INFRASTRUCTURE.md :

- **`node-01`** est une **VM Ubuntu Server 24.04 dans Hyper-V**, avec la virtualisation imbriquée activée pour que KVM fonctionne à l'intérieur.
- **`node-02`** sera une **seconde VM Hyper-V**, à côté de node-01, et non à l'intérieur : trois niveaux d'imbrication seraient trop lents.

## Fait

- [x] Windows 11 Pro, **Hyper-V déjà activé**
- [x] ISO officielle téléchargée depuis releases.ubuntu.com : `ubuntu-24.04.4-live-server-amd64.iso`, empreinte SHA256 vérifiée
- [x] Utilisateur ajouté au groupe « Administrateurs Hyper-V »
- [x] VM `node-01` créée dans `F:\Hyper-V` (SSD NVMe ; C: manque de place) : génération 2, Secure Boot avec le modèle « Microsoft UEFI CA », 4 vCPU, 16 Go fixes, VHDX dynamique de 150 Go, « Default Switch », virtualisation imbriquée et usurpation MAC activées, points de contrôle automatiques désactivés
- [x] Ubuntu Server 24.04.4 installé : utilisateur `bastien`, volume racine étendu à 145 Go (l'installateur n'en prend que la moitié), SSH par clé seule (`/etc/ssh/sshd_config.d/10-cle-seule.conf`), `linux-cloud-tools-virtual`
- [x] `/dev/kvm` présent (`kvm-ok`), `sudo deploy/install.sh agent` passé : libvirt actif, compte `vmhub` dans `kvm` et `libvirt`, agent installé mais pas encore enrôlé
- IP via le « Default Switch » : `172.29.230.189` le 12 déc. 2026, elle **change à chaque redémarrage de Windows** ; à défaut de KVP, la retrouver avec `Get-NetNeighbor -LinkLayerAddress 00-15-5D-38-01-00`
- Piège : avec `core.autocrlf=true`, une copie du dépôt faite depuis Windows (`git archive`, zip…) donne des scripts en CRLF (`set: pipefail: invalid option name`). Corrigé par `.gitattributes` (`eol=lf`)

## Reste à faire, une étape à la fois

L'utilisateur préfère avancer **petit à petit** : une étape, on vérifie, puis la suivante.

Étapes 1 à 6 faites (voir ci-dessus). Prochaine : 7.

1. Vérifier l'empreinte de l'ISO (`Get-FileHash`, à comparer avec `SHA256SUMS`) et l'espace disque (`Get-PSDrive C`, environ 150 Go souhaités).
2. Ajouter l'utilisateur au groupe « Administrateurs Hyper-V » (PowerShell administrateur, puis se déconnecter et se reconnecter), pour gérer les VM sans droits administrateur.
3. Créer la VM `node-01` : génération 2, Secure Boot avec le modèle « Microsoft UEFI Certificate Authority » (nécessaire pour Ubuntu), 4 vCPU ou plus, environ 16 Go de RAM **fixe** (pas de mémoire dynamique avec l'imbrication), disque de 150 Go, commutateur « Default Switch ».
4. Activer la virtualisation imbriquée, VM arrêtée :
   ```powershell
   Set-VMProcessor -VMName node-01 -ExposeVirtualizationExtensions $true
   ```
   Si le commutateur ne permet pas aux VM imbriquées d'atteindre le réseau, activer aussi l'usurpation d'adresse MAC (`Set-VMNetworkAdapter -VMName node-01 -MacAddressSpoofing On`).
5. Installer Ubuntu (avec l'ISO, ou avec une image cloud et cloud-init pour tout scripter), en activant OpenSSH avec une clé.
6. Dans la VM : `ls /dev/kvm`, puis `sudo deploy/install.sh agent`.
7. WireGuard : node-01 en `10.10.0.11`, et pair à déclarer sur le serveur Oracle (`b1`).
8. Jeton d'enrôlement (`vmhub-server enroll-token node-01`), puis `install.sh agent --server … --token … --name node-01 --address 10.10.0.11:8443`.
9. Première VM de démo dans libvirt, puis `sudo -u vmhub vmgit init <vm> /var/lib/vmhub-agent/repos/<vm>`.
10. Mettre INFRASTRUCTURE.md à jour (Hyper-V, node-02 en VM sœur, répartition de la RAM), puis fermer #1, #2, #41 et #42.

Les mots de passe et les clés privées restent sur les machines et ne sont jamais versionnés.
