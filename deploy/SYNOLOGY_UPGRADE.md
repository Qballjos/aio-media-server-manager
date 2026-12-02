# Synology: move an existing AIO install off privileged mode

Use this when an AIO Media Server Manager install on a Synology (or XPEnology) NAS was set up before the reduced-privilege defaults. You can follow it on the NAS itself or remotely; you do not need to be on the same network as the person who wrote this guide.

**What changes:** the container stops running privileged with `SYS_MODULE`. It gets only what the optional VPN needs: `NET_ADMIN`, `SYS_ADMIN`, the `net.ipv4.ip_forward` setting, permission to create the TUN device itself (a `device_cgroup_rules` entry instead of mapping `/dev/net/tun`, so the container always starts) and `apparmor:unconfined` (DSM 7.4 enables AppArmor, whose default Docker profile stops the VPN apps from starting). The script also installs a small boot script, `/usr/local/etc/rc.d/aio-media-manager-tun.sh`, that loads DSM's `tun` module again after every reboot. Ports, folders, the GPU (`/dev/dri`), environment variables and all your data stay as they are. The image is updated in the same step.

**Time needed:** about 10 minutes, mostly the image download.

## Before you start

- You need a DSM account in the **administrators** group, and its password.
- Container Manager must be installed and the AIO project must be running.
- DSM 7.2 or later (required by Container Manager). The optional VPN also needs DSM's `tun` driver, which DSM 7.2 and later include on the models we know of; Synology publishes no official list (tested on DSM 7.4.1). If your NAS lacks it, the script says so and only the VPN is unavailable.
- Find the project folder: **Container Manager → Project → aio-media-manager → Settings** shows the path. The default is `/volume1/docker/aio-media-manager`. Write it down if it is different.
- Optional but recommended: in AIO, **Settings → Backups → Create backup**.

The script keeps a backup of your compose file (`docker-compose.yml.bak-<date>`) and running it twice changes nothing.

Pick **one** of the two ways below. Option A needs no SSH and works from the DSM web page, including over QuickConnect.

## Option A — DSM Task Scheduler (no SSH)

1. Open **Control Panel → Task Scheduler**.
2. **Create → Triggered Task → User-defined script**.
3. **General** tab: Task name `AIO upgrade`, User **root**, Event **Boot-up**, and **untick Enabled** (you will run it once by hand).
4. **Task Settings** tab: under *Run command*, paste:

   ```sh
   curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/beta/deploy/synology/migrate.sh -o /tmp/aio-migrate.sh
   PULL=1 sh /tmp/aio-migrate.sh > /volume1/docker/aio-media-manager/upgrade.log 2>&1
   rm -f /tmp/aio-migrate.sh
   ```

   If your project folder is not `/volume1/docker/aio-media-manager`, change the log path and put `PROJECT=/your/folder` in front of `PULL=1`.
5. Click **OK**, confirm with your password, select the task and click **Run**.
6. Wait about 5 minutes, then open **File Station → docker → aio-media-manager → upgrade.log**. The last line should say `Recreated the container without privileged mode.`
7. Delete the **AIO upgrade** task afterwards.

## Option B — SSH

1. **Control Panel → Terminal & SNMP → Enable SSH service** (port 22).
2. From a computer that can reach the NAS, connect. Replace `<user>` with your DSM admin account and `<nas>` with the NAS address:

   ```bash
   ssh <user>@<nas>
   ```

   Working from outside the NAS's network? Use the NAS's own VPN (VPN Server package), Tailscale or a similar tunnel. Do **not** open SSH to the internet with a port forward.
3. On the NAS, download and run the script. `sudo` asks for your DSM password:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/beta/deploy/synology/migrate.sh -o /tmp/aio-migrate.sh
   sudo env PULL=1 sh /tmp/aio-migrate.sh
   rm -f /tmp/aio-migrate.sh
   ```

   Different project folder: `sudo env PULL=1 PROJECT=/volume2/docker/aio-media-manager sh /tmp/aio-migrate.sh`
4. The script ends with `Recreated the container without privileged mode.` Turn the SSH service off again if you only enabled it for this.

> Once a stable release includes this script, `beta` in the URLs can be replaced by `main`.

## Check that it worked

1. Open `http://<nas>:8080` and sign in as before. You are **not** asked to create an account again.
2. **Container Manager → Container → aio-media-manager → Details**: *Privileged* is off.
3. If you use the VPN: **Settings → Network → VPN** shows the tunnel as up, and qBittorrent/Prowlarr are running.

## What the script tells you

| Message | Meaning / what to do |
|---|---|
| `Recreated the container without privileged mode.` | Done. |
| `this DSM version or NAS model has no tun driver` | Your DSM version or NAS model does not ship the `tun` driver the VPN needs, so the optional VPN is **not supported on this NAS**. AIO and all other apps work normally; just leave the VPN switched off. DSM 7.2 and later include it on the models we know of; on an older DSM, update DSM first. |
| `the tun driver could not be loaded right now` | The driver exists but did not load this time. The boot script loads it at the next NAS restart; restart the NAS once if you want to use the VPN straight away. Everything else works normally. |
| `Container Manager's Docker engine is not ready` | Start Container Manager and run it again. |
| `No docker-compose.yml at …` | The project folder is different: set `PROJECT=` as shown above. |
| `… has a custom layout … Edit it by hand` | The compose file was customised beyond the AIO service. Nothing was changed; edit it in Container Manager (remove `privileged`, `SYS_MODULE` and any `/dev/net/tun` device line; add `SYS_ADMIN`, the `ip_forward` sysctl, `device_cgroup_rules: ["c 10:200 rwm"]` and `security_opt: apparmor:unconfined`). |
| qBittorrent, Prowlarr or Shelfmark crash with `unshare: cannot change root filesystem propagation: Permission denied` | The compose file is missing `apparmor:unconfined` (installs migrated with an earlier version of the script). Run the script again; it adds the line and keeps everything else. |
| AIO does not start after a NAS reboot (installs migrated with an earlier version of the script) | The old migration mapped `/dev/net/tun`, which DSM only creates after loading `tun`. Run the script again: it removes that mapping and adds the boot script. |
| `Could not recreate it from SSH` | The file is already updated. In Container Manager: **Project → aio-media-manager → Action → Build**. |

## If the VPN still fails afterwards

Some older DSM kernels need more than these capabilities. In **Container Manager → Project → aio-media-manager → YAML**, add `privileged: true` under the service (the file has a comment showing where), save and rebuild.

## Undo

The old file is kept next to the new one. In File Station (or over SSH), copy `docker-compose.yml.bak-<date>` back over `docker-compose.yml`, then **Project → aio-media-manager → Action → Build**.
