# Synology — Advanced

!!! info "Advanced"
    This is the technical reference. For a first installation, follow the beginner guide instead. [Beginner guide](SYNOLOGY.md).

Run AIO as **one** Container Manager **project**. Do not add extra services or separate Sonarr/Radarr/download containers next to it.

**Image:** `ghcr.io/qballjos/aio-media-server-manager:latest`  
Your DSM needs to run `linux/amd64` or `linux/arm64` images.

## Install Container Manager first

In **DSM Package Center**, install **Container Manager**, finish its setup, and start it. Let DSM create the `docker` shared folder; do not create `/volume1/docker` manually before installing the package. The script checks the package, Docker engine, and existing `${VOLUME}/docker` folder before creating folders or migrating files. If DSM installed the shared folder on another volume, set `VOLUME` to that volume.

## Create folders and the project (SSH)

Enable SSH (**Control Panel → Terminal & SNMP → Enable SSH service**), then:

```bash
ssh admin@<nas-ip>
```

The install script creates `/volume1/docker/aio-media-manager` (with `config/` and `backups/`) and a data tree in the **DSM user home** (`File Station → Home → aio-media-manager` with `downloads/` and `media/`). That path is a real user home, so DSM can browse it. A raw `/volume1/data` folder is not a shared folder and does not show up in File Station; re-running the script moves that tree into home if it still exists. By default downloads and media stay in one bind (`/data`); hardlinks require the same filesystem. Optional SSD staging adds two nested mounts, described below. Config backups go to the `/backups` mount; include that folder in a Hyper Backup task, or point `BACKUPS=` at another volume.

User Home Service must be on (Control Panel → User & Group → Advanced). SSH as the DSM user whose Home should hold the libraries, or set `HOME_USER=`.

```bash
id
curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sudo sh
```

If SSH is `admin` but Home should belong to another DSM user:

```bash
id media
sudo HOME_USER=media PUID=1026 PGID=100 sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

Other volume or paths:

```bash
sudo VOLUME=/volume2 \
     HOME_USER=media \
     BACKUPS=/volume1/backups/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

To keep libraries on a DSM shared folder instead of Home, set `DATA=` to that folder (still one parent for `downloads` and `media`):

```bash
sudo DATA=/volume1/media/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

The generated file is `/volume1/docker/aio-media-manager/docker-compose.yml` (no `build:` key — Container Manager pulls GHCR). A static copy lives in [`synology/docker-compose.yml`](synology/docker-compose.yml).

If GHCR is private: `sudo docker login ghcr.io` before starting the project.

## Optional SSD download workspace

For faster downloads and unpacking, use an **existing shared folder on a dedicated SSD storage volume**, for example `download-cache` on `/volume2`. Create the volume and shared folder in DSM Storage Manager / Control Panel first, on hardware that supports SSD storage pools. The installer does not format drives or turn SSD cache devices into storage volumes.

```bash
sudo DOWNLOAD_CACHE=/volume2/download-cache/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

The script creates `incomplete/` and `complete/` inside that location and mounts them at `/data/downloads/incomplete` and `/data/downloads/complete`. This accelerates active Usenet/torrent downloads and Usenet unpacking. Finished torrents remain under the normal `DATA/downloads/torrents` location for seeding, and imported media remains under `DATA/media`. SSD-to-HDD imports copy files rather than hardlinking across volumes. The normal HDD-only layout remains available by omitting `DOWNLOAD_CACHE` on a new setup.

DSM **SSD cache** is managed transparently by DSM and has no directory to bind into a container. Synology says its benefits are limited for large sequential reads/writes, so adding SSD cache does not guarantee faster downloads. A dedicated SSD volume makes staging placement explicit. See [Synology SSD cache guidance](https://kb.synology.com/en-global/DSM/help/DSM/StorageManager/genericssdcache).

Keep enough free SSD space for concurrent downloads and extraction (compressed plus extracted data), and set each downloader's minimum-free-space threshold. No automatic HDD overflow is provided. For an existing installation, stop AIO and copy/verify the staging files before adding the mounts; the installer refuses to hide populated staging directories. When re-running setup, pass the same `DOWNLOAD_CACHE` value so existing mounts are preserved.

## Import in Container Manager

1. Open **Container Manager → Project → Create**.
2. **Project name:** `aio-media-manager`
3. **Path:** `/volume1/docker/aio-media-manager` (same folder the script used).
4. **Source:** use the **existing** `docker-compose.yml` (do not paste a second compose file or add more services).
5. Start the project.

The UI should show a single service `aio-media-manager`. Open `http://<nas-ip>:8080` for the manager. **Open UI** on catalog cards uses the app ports (Sonarr `8989`, Radarr `7878`, …), which the project compose now publishes. If you generated compose before that change, copy the `ports:` list from [`synology/docker-compose.yml`](synology/docker-compose.yml) into the project file and recreate the container.

The install script also mounts host `/sys` read-only at `/host/sys` so Home's Server card shows the NAS network traffic. If the project compose was generated before that, add `- /sys:/host/sys:ro` under `volumes:` and recreate. Without it, the graph is only this container's traffic. Installed apps update later from **Settings → Updates** (schedules default to off). Recreating the project updates AIO.

To start from SSH instead of the UI:

```bash
sudo docker compose -f /volume1/docker/aio-media-manager/docker-compose.yml pull
sudo docker compose -f /volume1/docker/aio-media-manager/docker-compose.yml up -d
```

After that, Container Manager still lists it if the project path matches.

## Hardware transcoding

If `/dev/dri` exists, add this block under `aio-media-manager` in the project compose file, then recreate and start the project:

```yaml
    devices:
      - /dev/dri:/dev/dri
```

```bash
ls -l /dev/dri
```

## VPN (qBittorrent, Prowlarr, Flaresolverr, Shelfmark)

Requires DSM's `tun` driver, included in DSM 7.2 and later on the models we know of (Synology publishes no official list; tested on DSM 7.4.1). The install and migration scripts load it and add a boot script so it is loaded again after every reboot; on a NAS without it they report that the VPN is not supported there.

```bash
sudo mkdir -p /volume1/docker/aio-media-manager/config/vpn
# scp wg0.conf into that directory
```

Set `AMM_VPN_ENABLED=true` in the project compose, then start the project again. While VPN is on, Prowlarr, qBittorrent, Flaresolverr, and Shelfmark cannot use the house WAN: they only leave through the tunnel. If the tunnel is down at boot, they wait; AIO retries the VPN and starts them when the handshake is back. A local DNS cache for those apps (bound to the tunnel) reduces indexer failures from short DNS timeouts. Synology’s kernel often has no WireGuard module; the appliance image includes **wireguard-go** as a fallback and creates `/dev/net/tun` when it is missing. That needs `/dev/net/tun` mapped into the container. The install script loads `tun.ko` when the node is missing and maps the device only if it then exists, because a missing device stops the container from starting. If it reports that `/dev/net/tun` is missing, run `sudo insmod /lib/modules/tun.ko` and uncomment the `devices:` lines in the project compose. The project also gets `NET_ADMIN`, `SYS_ADMIN` and `net.ipv4.ip_forward=1` instead of privileged mode. Set `privileged: true` only as a last resort if the VPN still fails. Recreate the container after pulling a current image, then save VPN in **Settings → VPN**. OpenVPN uses the same device node. On DSM, Synology ACL can block the VPN app uid (910) after `chown`; if those apps cannot write their config folders, clear the ACL on the host path as the logs describe.

## Cloudflare Tunnel

Do not add a second project service. Write the token on the NAS, then enable the tunnel in **Settings → External access** (saved across restarts). Optionally set `AMM_CLOUDFLARE_TUNNEL_ENABLED=true` in the project compose. See [CLOUDFLARE.md](CLOUDFLARE.md).

```bash
sudo mkdir -p /volume1/docker/aio-media-manager/config/cloudflare
sudo tee /volume1/docker/aio-media-manager/config/cloudflare/tunnel.token >/dev/null <<'EOF'
eyJ...paste-token...
EOF
sudo chmod 600 /volume1/docker/aio-media-manager/config/cloudflare/tunnel.token
```

## Existing installs: drop privileged mode

Installs made before the reduced-privilege defaults run the container privileged with `SYS_MODULE`. The image now needs only `NET_ADMIN`, `SYS_ADMIN`, the `ip_forward` sysctl, `apparmor:unconfined` and a `device_cgroup_rules` entry that lets AIO create `/dev/net/tun` itself (no device mapping, so the container also starts when DSM has not loaded `tun`). A boot script in `/usr/local/etc/rc.d` loads `tun` again after every reboot. The migration script backs up your project `docker-compose.yml`, switches it to those settings (keeping ports, paths, GPU and your own extra parameters) and recreates the container. Running it twice changes nothing.

```bash
curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/migrate.sh -o /tmp/aio-migrate.sh
sudo env PULL=1 sh /tmp/aio-migrate.sh
```

Add `PULL=1` (`sudo env PULL=1 sh …`) to fetch the newest image in the same step, and `PROJECT=` if the project is not in `/volume1/docker/aio-media-manager`. The script finds Docker in `/usr/local/bin` itself (DSM's `sudo` leaves it off the path). For nightly builds, replace `main` with `beta` in the URL. Set `RESTART=0` to only rewrite the file. Step by step, including a no-SSH route via Task Scheduler: [Synology upgrade guide](SYNOLOGY_UPGRADE.md).

## Permissions

`PUID`/`PGID` in the compose file must match the `chown` the script applied. If apps cannot write, fix ownership over SSH rather than running as root.
