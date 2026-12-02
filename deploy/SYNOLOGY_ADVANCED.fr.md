# Synology — Avancé

!!! info "Avancé"
    Cette page est la référence technique. Pour une première installation, suivez le guide débutant. [Guide débutant](SYNOLOGY.md).

Faites tourner AIO comme **un** **projet** Container Manager. N’ajoutez pas de services supplémentaires ni de conteneurs Sonarr/Radarr/téléchargement à côté.

**Image :** `ghcr.io/qballjos/aio-media-server-manager:latest`  
Votre DSM doit pouvoir exécuter des images `linux/amd64` ou `linux/arm64`.

## Installer Container Manager en premier

Installez et démarrez **Container Manager** dans le Centre de paquets DSM avant de lancer le script. Laissez DSM créer le partage `docker` ; ne créez pas `/volume1/docker` manuellement avant l’installation. Le script vérifie le paquet, le moteur Docker et le dossier `${VOLUME}/docker` existant avant toute création ou migration. Réglez VOLUME sur le volume de ce partage DSM.

## Créer les dossiers et le projet (SSH)

Activez SSH (**Panneau de configuration → Terminal et SNMP → Activer le service SSH**), puis :

```bash
ssh admin@<nas-ip>
```

Le script d’installation crée `/volume1/docker/aio-media-manager` (avec `config/` et `backups/`) et un arbre de données dans le **home utilisateur DSM** (`File Station → Home → aio-media-manager` avec `downloads/` et `media/`). Ce chemin est un vrai home utilisateur, donc DSM peut le parcourir. Un dossier brut `/volume1/data` n’est pas un dossier partagé et n’apparaît pas dans File Station ; relancer le script déplace cet arbre dans le home s’il existe encore. Téléchargements et médias restent un seul bind (`/data`) pour que *Arr puisse faire des liens physiques. Les sauvegardes de config vont sur le montage `/backups` ; incluez ce dossier dans une tâche Hyper Backup, ou pointez `BACKUPS=` vers un autre volume.

Le service Home utilisateur doit être activé (Panneau de configuration → Utilisateur et groupe → Avancé). SSH en tant que l’utilisateur DSM dont le Home doit contenir les bibliothèques, ou définissez `HOME_USER=`.

```bash
id
curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sudo sh
```

Si SSH est `admin` mais que le Home doit appartenir à un autre utilisateur DSM :

```bash
id media
sudo HOME_USER=media PUID=1026 PGID=100 sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

Autre volume ou autres chemins :

```bash
sudo VOLUME=/volume2 \
     HOME_USER=media \
     BACKUPS=/volume1/backups/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

Pour garder les bibliothèques sur un dossier partagé DSM au lieu du Home, mettez `DATA=` sur ce dossier (toujours un parent unique pour `downloads` et `media`) :

```bash
sudo DATA=/volume1/media/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

Le fichier généré est `/volume1/docker/aio-media-manager/docker-compose.yml` (pas de clé `build:` — Container Manager tire GHCR). Une copie statique se trouve dans [`synology/docker-compose.yml`](synology/docker-compose.yml).

Si GHCR est privé : `sudo docker login ghcr.io` avant de démarrer le projet.

## Stockage SSD facultatif pour les téléchargements

Créez d’abord dans DSM un partage sur un volume SSD pris en charge, par exemple `/volume2/download-cache`. Avec DOWNLOAD_CACHE, les téléchargements incomplets et la décompression Usenet utilisent ce SSD. Les torrents terminés et les médias importés restent dans DATA. Les imports SSD-HDD copient les fichiers. Le cache SSD DSM ne fournit aucun dossier à monter et ne garantit pas une accélération des gros transferts séquentiels ; un volume SSD dédié permet de choisir leur emplacement. Le script ne formate aucun disque. Gardez assez d’espace pour télécharger et décompresser et configurez un seuil d’espace libre dans les clients. Migrez les fichiers existants avec AIO arrêté avant d’ajouter les montages. Conservez la même valeur DOWNLOAD_CACHE lors des exécutions suivantes. Voir le [guide SSD complet avec sa source](https://qballjos.github.io/aio-media-server-manager/deploy/SYNOLOGY/#optional-ssd-download-workspace).

```bash
sudo DOWNLOAD_CACHE=/volume2/download-cache/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

## Importer dans Container Manager

1. Ouvrez **Container Manager → Projet → Créer**.
2. **Nom du projet :** `aio-media-manager`
3. **Chemin :** `/volume1/docker/aio-media-manager` (le même dossier que le script a utilisé).
4. **Source :** utilisez le `docker-compose.yml` **existant** (ne collez pas un second fichier Compose et n’ajoutez pas d’autres services).
5. Démarrez le projet.

L’interface doit montrer un seul service `aio-media-manager`. Ouvrez `http://<nas-ip>:8080` pour le gestionnaire. **Ouvrir l’interface** sur les cartes du catalogue utilise les ports des apps (Sonarr `8989`, Radarr `7878`, …), que le Compose du projet publie maintenant. Si vous avez généré le Compose avant ce changement, copiez la liste `ports:` de [`synology/docker-compose.yml`](synology/docker-compose.yml) dans le fichier du projet et recréez le conteneur.

Le script d’installation monte aussi `/sys` de l’hôte en lecture seule sur `/host/sys`, pour que la carte Serveur de l’accueil montre le trafic réseau du NAS. Si le Compose du projet a été généré avant cela, ajoutez `- /sys:/host/sys:ro` sous `volumes:` et recréez. Sans cette ligne, le graphique n’est que le trafic de ce conteneur. Les apps installées se mettent à jour plus tard depuis **Réglages → Mises à jour** (planifications désactivées par défaut). Recréer le projet met AIO à jour.

Pour démarrer en SSH au lieu de l’interface :

```bash
sudo docker compose -f /volume1/docker/aio-media-manager/docker-compose.yml pull
sudo docker compose -f /volume1/docker/aio-media-manager/docker-compose.yml up -d
```

Ensuite, Container Manager le liste encore si le chemin du projet correspond.

## Transcodage matériel

Si `/dev/dri` existe, ajoutez ce bloc sous `aio-media-manager` dans le fichier Compose du projet, puis recréez et démarrez le projet :

```yaml
    devices:
      - /dev/dri:/dev/dri
```

```bash
ls -l /dev/dri
```

## VPN (qBittorrent, Prowlarr, Flaresolverr, Shelfmark)

Nécessite le pilote `tun` de DSM, présent dans DSM 7.2 et suivants sur les modèles que nous connaissons (Synology ne publie pas de liste officielle ; testé sous DSM 7.4.1). Les scripts d’installation et de migration le chargent et ajoutent un script de démarrage pour le recharger après chaque redémarrage ; sur un NAS qui n’en dispose pas, ils indiquent que le VPN n’y est pas pris en charge.

```bash
sudo mkdir -p /volume1/docker/aio-media-manager/config/vpn
# scp wg0.conf into that directory
```

Mettez `AMM_VPN_ENABLED=true` dans le Compose du projet, puis redémarrez le projet. Tant que le VPN est actif, Prowlarr, qBittorrent, Flaresolverr et Shelfmark ne peuvent pas utiliser le WAN de la maison : ils ne sortent que par le tunnel. Si le tunnel est coupé au boot, ils attendent ; AIO réessaie le VPN et les démarre quand la poignée de main est de retour. Un cache DNS local pour ces apps (lié au tunnel) réduit les échecs d’indexeurs dus à de courts délais DNS. Le noyau Synology n’a souvent pas de module WireGuard ; l’image de l’appliance inclut **wireguard-go** en repli et crée `/dev/net/tun` s’il manque. Il faut pour cela que `/dev/net/tun` soit mappé dans le conteneur. Le script d’installation charge `tun.ko` si le nœud manque et ne mappe le périphérique que s’il existe ensuite, car un périphérique manquant empêche le conteneur de démarrer. S’il signale que `/dev/net/tun` manque, lancez `sudo insmod /lib/modules/tun.ko` et décommentez les lignes `devices:` dans le Compose du projet. Au lieu du mode privilégié, le projet reçoit `NET_ADMIN`, `SYS_ADMIN` et `net.ipv4.ip_forward=1`. Ne mettez `privileged: true` qu’en dernier recours si le VPN échoue encore. Recréez le conteneur après avoir tiré une image à jour, puis enregistrez le VPN dans **Réglages → VPN**. OpenVPN utilise le même nœud de périphérique. Sur DSM, l’ACL Synology peut bloquer l’uid des apps VPN (910) après `chown` ; si ces apps ne peuvent pas écrire leurs dossiers de config, effacez l’ACL sur le chemin hôte comme le décrivent les journaux.

## Cloudflare Tunnel

N’ajoutez pas un second service au projet. Écrivez le jeton sur le NAS, puis activez le tunnel dans **Réglages → Accès externe** (conservé entre les redémarrages). Vous pouvez aussi mettre `AMM_CLOUDFLARE_TUNNEL_ENABLED=true` dans le Compose du projet. Voir [CLOUDFLARE.md](CLOUDFLARE.md).

```bash
sudo mkdir -p /volume1/docker/aio-media-manager/config/cloudflare
sudo tee /volume1/docker/aio-media-manager/config/cloudflare/tunnel.token >/dev/null <<'EOF'
eyJ...paste-token...
EOF
sudo chmod 600 /volume1/docker/aio-media-manager/config/cloudflare/tunnel.token
```

## Installations existantes : quitter le mode privilégié

Les installations antérieures aux nouveaux réglages lancent le conteneur en mode privilégié avec `SYS_MODULE`. L’image n’a plus besoin que de `NET_ADMIN`, `SYS_ADMIN`, du sysctl `ip_forward`, d’`apparmor:unconfined` et d’une règle `device_cgroup_rules` qui permet à AIO de créer `/dev/net/tun` lui-même (aucun périphérique mappé : le conteneur démarre même si DSM n’a pas chargé `tun`). Un script de démarrage dans `/usr/local/etc/rc.d` recharge `tun` après chaque redémarrage. Le script de migration sauvegarde votre `docker-compose.yml` du projet, l’adapte à ces réglages (ports, chemins, GPU et paramètres supplémentaires conservés) et recrée le conteneur. Le relancer ne change rien.

```bash
curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/migrate.sh -o /tmp/aio-migrate.sh
sudo env PULL=1 sh /tmp/aio-migrate.sh
```

Ajoutez `PULL=1` (`sudo env PULL=1 sh …`) pour récupérer la dernière image dans la même étape, et `PROJECT=` si le projet n’est pas dans `/volume1/docker/aio-media-manager`. Le script trouve Docker lui-même dans `/usr/local/bin` (le `sudo` de DSM l’omet du chemin). Pour les versions nightly, remplacez `main` par `beta` dans l’URL. Avec `RESTART=0`, seul le fichier est réécrit. Pas à pas, y compris sans SSH via le Planificateur de tâches : [guide de mise à niveau Synology](SYNOLOGY_UPGRADE.md) (en anglais).

## Droits

`PUID`/`PGID` dans le fichier Compose doivent correspondre au `chown` appliqué par le script. Si les apps ne peuvent pas écrire, corrigez le propriétaire en SSH plutôt que de tourner en root.
