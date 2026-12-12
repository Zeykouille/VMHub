# Exemples de journaux d'audit réels

Extraits du serveur de démonstration (30 novembre et 1er décembre 2026), au format JSON Lines : une ligne par action.

- [audit-server.jsonl](audit-server.jsonl) — journal du **Server** : créations de comptes, activations, connexions (mot de passe puis code MFA), refus, actions d'administration, enrôlement d'un Agent refusé.
- [audit-vm-vmhub-demo.jsonl](audit-vm-vmhub-demo.jsonl) — journal de la **VM `vmhub-demo`** (VM de démonstration du serveur, retirée le 12 décembre) : `init`, commits, branche, checkouts (avec leur durée), `fsck`.

Les adresses IP publiques ont été remplacées par des adresses de documentation (`203.0.113.x`, RFC 5737). Le journal ne contient jamais de secret : ni mot de passe, ni code, ni jeton, ni lien d'activation.

| Champ | Sens |
|---|---|
| `ts` | Date et heure (UTC) |
| `user` | Qui (`admin-cli` : commande d'administration sur le serveur ; `null` : action système) |
| `action` | Quoi (`login`, `commit`, `checkout`, `admin.compte.creation`…) |
| `result` | `ok`, `refusé`, `bloqué` ou `erreur` |
| `reason` | Pourquoi, en cas de refus |
| `ip`, `vm`, `node`, `target`, `commit`, `duration_ms`… | Contexte de l'action |
