# noVNC (intégré)

Copie de **noVNC 1.5.0** (https://github.com/novnc/noVNC, archive de l'étiquette `v1.5.0`,
SHA-256 `6a73e41f98388a5348b7902f54b02d177cb73b7e5eb0a7a0dcf688cc2c79b42a`), réduite au strict
nécessaire : la bibliothèque `core/` et le module de décompression `vendor/pako/`. Aucune
modification. Licence : MPL 2.0 pour noVNC, MIT pour pako (voir `LICENSE.txt`).

Ces fichiers sont servis par VMHub Server sous `/static/novnc/` : la politique de sécurité du site
(CSP) n'autorise que les scripts de même origine, d'où une copie plutôt qu'un CDN.
