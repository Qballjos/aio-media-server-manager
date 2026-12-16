# Avancé

Ces pages concernent les réglages personnalisés et le dépannage technique. Ce ne sont pas des étapes obligatoires après l’installation.

[Revenir au parcours débutant](INSTALL.md){ .md-button }

## Connexions, réglages et dépannage

- [Connexions, réglages et dépannage](USAGE_ADVANCED.md)
- [Ports et variables de configuration](REFERENCE.md)

- [Vérifications, sauvegardes externes et restauration](operations.md)
- [Sessions, HTTPS et récupération d’urgence](security-operations.md)

## Stockage personnalisé, migration et installation manuelle

- [Unraid](deploy/UNRAID_ADVANCED.md)
- [Synology](deploy/SYNOLOGY_ADVANCED.md)
- [Docker](deploy/DOCKER_ADVANCED.md)
- [TrueNAS](deploy/TRUENAS_ADVANCED.md)
- [Linux / LXC sans Docker](deploy/LINUX.md)

## Accès distant

- [Cloudflare Tunnel](deploy/CLOUDFLARE.md)
- [Cloudflare Access](deploy/CLOUDFLARE_ACCESS.md)

## Économie d’énergie (heures calmes)

L’économie d’énergie retient les tâches de fond planifiées de certaines applications pendant une plage horaire quotidienne pour réduire la consommation. Les applications continuent de fonctionner. Elle est désactivée par défaut. Activez-la dans Paramètres → Économie d’énergie, puis choisissez l’heure de début et de fin ainsi que les jours.

Pendant les heures calmes, le gestionnaire met ces tâches en attente dans les applications suivantes, puis les rétablit :

- Sonarr et Radarr : l’intervalle de synchronisation RSS passe à 0.
- Jellyfin : les déclencheurs d’analyse de la bibliothèque sont retirés. Les autres tâches Jellyfin ne sont pas modifiées.
- Plex : seulement les mises à jour planifiées de la bibliothèque. Les serveurs qui n’exposent plus ce réglage affichent « non prise en charge ». La fenêtre de maintenance n’est pas modifiée.
- Prowlarr : non prise en charge.

Les heures calmes ne commencent qu’après 10 minutes sans téléchargement, lecture ni maintenance. Dès qu’une de ces activités démarre, les heures calmes se terminent immédiatement et les tâches retenues reprennent. Pendant les heures calmes, la vérification d’isolation VPN s’exécute toutes les 30 secondes au lieu de 5, les vérifications de notifications (y compris les alertes VPN et tunnel) toutes les 5 minutes au lieu d’une minute, et un redémarrage après plantage peut prendre quelques secondes de plus. Les sauvegardes et vérifications de mise à jour planifiées pendant les heures calmes s’exécutent après la fin de la plage.

Les variables `AMM_POWER_SAVE_ENABLED`, `AMM_POWER_SAVE_START`, `AMM_POWER_SAVE_END` et `AMM_POWER_SAVE_DAYS` (numéros de jour, lundi = 0) correspondent aux champs des paramètres.

« Lecture en cours » sur l’accueil peut afficher la ville des spectateurs hors de votre réseau (Paramètres → Système, ou `AMM_VIEWER_LOCATION_LOOKUP=true`). Désactivé par défaut, car leur adresse IP est envoyée à ipwho.is.
