# Synology — Fortgeschritten

!!! info "Fortgeschritten"
    Dies ist die technische Referenz. Für die erste Installation nutze die Einsteigeranleitung. [Einsteigeranleitung](SYNOLOGY.md).

Führen Sie AIO als **ein** Container-Manager-**Projekt** aus. Fügen Sie keine zusätzlichen Dienste oder eigene Sonarr-/Radarr-/Download-Container daneben hinzu.

**Image:** `ghcr.io/qballjos/aio-media-server-manager:latest`  
Ihr DSM muss `linux/amd64`- oder `linux/arm64`-Images ausführen können.

## Container Manager zuerst installieren

Installieren und starten Sie **Container Manager** über DSM Package Center, bevor Sie das Skript ausführen. Lassen Sie DSM die Freigabe `docker` anlegen; erstellen Sie `/volume1/docker` nicht vorher von Hand. Das Skript prüft Paket, Docker-Engine und den vorhandenen Ordner `${VOLUME}/docker`, bevor es Ordner anlegt oder Daten migriert. Setzen Sie `VOLUME` auf das Volume dieser DSM-Freigabe.

## Ordner und das Projekt anlegen (SSH)

Aktivieren Sie SSH (**Systemsteuerung → Terminal und SNMP → SSH-Dienst aktivieren**), dann:

```bash
ssh admin@<nas-ip>
```

Das Installationsskript legt `/volume1/docker/aio-media-manager` an (mit `config/` und `backups/`) und einen Datenbaum im **DSM-Benutzer-Home** (`File Station → Home → aio-media-manager` mit `downloads/` und `media/`). Dieser Pfad ist ein echtes Benutzer-Home, deshalb kann DSM ihn anzeigen. Ein bloßer Ordner `/volume1/data` ist kein freigegebener Ordner und erscheint nicht in File Station; das Skript erneut ausführen verschiebt diesen Baum ins Home, falls er noch existiert. Downloads und Medien bleiben ein Bind (`/data`), damit *Arr Hardlinks nutzen kann. Config-Sicherungen gehen auf den Mount `/backups`; nehmen Sie diesen Ordner in eine Hyper-Backup-Aufgabe auf, oder zeigen Sie `BACKUPS=` auf ein anderes Volume.

Der Benutzer-Home-Dienst muss an sein (Systemsteuerung → Benutzer und Gruppe → Erweitert). SSH als der DSM-Benutzer, dessen Home die Bibliotheken halten soll, oder setzen Sie `HOME_USER=`.

```bash
id
curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sudo sh
```

Wenn SSH `admin` ist, Home aber einem anderen DSM-Benutzer gehören soll:

```bash
id media
sudo HOME_USER=media PUID=1026 PGID=100 sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

Anderes Volume oder andere Pfade:

```bash
sudo VOLUME=/volume2 \
     HOME_USER=media \
     BACKUPS=/volume1/backups/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

Um Bibliotheken auf einem freigegebenen DSM-Ordner statt im Home zu lassen, setzen Sie `DATA=` auf diesen Ordner (weiterhin ein Elternordner für `downloads` und `media`):

```bash
sudo DATA=/volume1/media/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

Die erzeugte Datei ist `/volume1/docker/aio-media-manager/docker-compose.yml` (kein `build:`-Schlüssel — Container Manager holt GHCR). Eine statische Kopie liegt in [`synology/docker-compose.yml`](synology/docker-compose.yml).

Wenn GHCR privat ist: `sudo docker login ghcr.io`, bevor Sie das Projekt starten.

## Optionaler SSD-Downloadspeicher

Erstellen Sie zuerst in DSM eine Freigabe auf einem unterstützten SSD-Speichervolume, etwa `/volume2/download-cache`. Mit DOWNLOAD_CACHE nutzen unvollständige Downloads und die Usenet-Entpackung die SSD. Fertige Torrents und importierte Medien bleiben am normalen DATA-Pfad. SSD-HDD-Importe kopieren Dateien. DSM SSD-Cache bietet keinen Ordner für einen Mount und beschleunigt große sequenzielle Transfers nicht garantiert; ein eigenes SSD-Volume legt den Speicherort gezielt fest. Das Skript formatiert keine Laufwerke. Halten Sie Platz für Download und Entpackung frei und konfigurieren Sie eine Freiplatzgrenze. Migrieren Sie vorhandene Dateien bei gestopptem AIO vor dem Hinzufügen der Mounts. Verwenden Sie bei erneuter Ausführung denselben DOWNLOAD_CACHE-Wert. Siehe [vollständige SSD-Anleitung mit Quelle](https://qballjos.github.io/aio-media-server-manager/deploy/SYNOLOGY/#optional-ssd-download-workspace).

```bash
sudo DOWNLOAD_CACHE=/volume2/download-cache/aio-media-manager \
     PUID=1026 PGID=100 \
     sh -c 'curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/install.sh | sh'
```

## In Container Manager importieren

1. Öffnen Sie **Container Manager → Projekt → Erstellen**.
2. **Projektname:** `aio-media-manager`
3. **Pfad:** `/volume1/docker/aio-media-manager` (derselbe Ordner, den das Skript genutzt hat).
4. **Quelle:** nutzen Sie die **vorhandene** `docker-compose.yml` (fügen Sie keine zweite Compose-Datei ein und keine weiteren Dienste hinzu).
5. Starten Sie das Projekt.

Die Oberfläche sollte einen einzelnen Dienst `aio-media-manager` zeigen. Öffnen Sie `http://<nas-ip>:8080` für den Manager. **Oberfläche öffnen** auf Katalogkarten nutzt die App-Ports (Sonarr `8989`, Radarr `7878`, …), die das Projekt-Compose jetzt veröffentlicht. Wenn Sie Compose vor dieser Änderung erzeugt haben, kopieren Sie die `ports:`-Liste aus [`synology/docker-compose.yml`](synology/docker-compose.yml) in die Projektdatei und erstellen Sie den Container neu.

Das Installationsskript hängt Host-`/sys` auch nur lesend unter `/host/sys` ein, damit die Server-Karte auf Start den Netzwerkverkehr des NAS zeigt. Wenn das Projekt-Compose davor erzeugt wurde, fügen Sie `- /sys:/host/sys:ro` unter `volumes:` ein und erstellen Sie neu. Ohne diese Zeile ist die Grafik nur der Verkehr dieses Containers. Installierte Apps aktualisieren Sie später unter **Einstellungen → Updates** (Zeitpläne standardmäßig aus). Das Projekt neu zu erstellen aktualisiert AIO.

Zum Starten über SSH statt über die Oberfläche:

```bash
sudo docker compose -f /volume1/docker/aio-media-manager/docker-compose.yml pull
sudo docker compose -f /volume1/docker/aio-media-manager/docker-compose.yml up -d
```

Danach listet Container Manager es weiter, wenn der Projektpfad übereinstimmt.

## Hardware-Transkodierung

Wenn `/dev/dri` existiert, fügen Sie diesen Block unter `aio-media-manager` in die Projekt-Compose-Datei ein, erstellen Sie neu und starten Sie das Projekt:

```yaml
    devices:
      - /dev/dri:/dev/dri
```

```bash
ls -l /dev/dri
```

## VPN (qBittorrent, Prowlarr, Flaresolverr, Shelfmark)

Benötigt den `tun`-Treiber von DSM, enthalten ab DSM 7.2 auf den uns bekannten Modellen (Synology veröffentlicht keine offizielle Liste; getestet mit DSM 7.4.1). Installations- und Migrationsskript laden ihn und legen ein Startskript an, damit er nach jedem Neustart wieder geladen wird; auf einer NAS ohne diesen Treiber melden sie, dass das VPN dort nicht unterstützt wird.

```bash
sudo mkdir -p /volume1/docker/aio-media-manager/config/vpn
# scp wg0.conf into that directory
```

Setzen Sie `AMM_VPN_ENABLED=true` im Projekt-Compose und starten Sie das Projekt erneut. Solange das VPN an ist, können Prowlarr, qBittorrent, Flaresolverr und Shelfmark das Haus-WAN nicht nutzen: sie verlassen das Netz nur durch den Tunnel. Ist der Tunnel beim Boot down, warten sie; AIO versucht das VPN erneut und startet sie, sobald der Handshake zurück ist. Ein lokaler DNS-Cache für diese Apps (an den Tunnel gebunden) verringert Indexer-Fehler durch kurze DNS-Timeouts. Der Synology-Kernel hat oft kein WireGuard-Modul; das Appliance-Image enthält **wireguard-go** als Rückfall und legt `/dev/net/tun` an, wenn es fehlt. Dafür muss `/dev/net/tun` in den Container durchgereicht werden. Das Installationsskript lädt `tun.ko`, wenn der Knoten fehlt, und reicht das Gerät nur durch, wenn es danach existiert, denn ein fehlendes Gerät verhindert den Containerstart. Meldet es, dass `/dev/net/tun` fehlt, führen Sie `sudo insmod /lib/modules/tun.ko` aus und entfernen Sie den Kommentar vor den `devices:`-Zeilen im Projekt-Compose. Statt des privilegierten Modus bekommt das Projekt `NET_ADMIN`, `SYS_ADMIN` und `net.ipv4.ip_forward=1`. Setzen Sie `privileged: true` nur als letzten Ausweg, wenn das VPN weiterhin fehlschlägt. Erstellen Sie den Container nach dem Holen eines aktuellen Images neu und speichern Sie das VPN danach unter **Einstellungen → VPN**. OpenVPN nutzt denselben Geräteknoten. Unter DSM kann die Synology-ACL die VPN-App-UID (910) nach `chown` blockieren; wenn diese Apps ihre Config-Ordner nicht schreiben können, löschen Sie die ACL auf dem Host-Pfad wie in den Logs beschrieben.

## Cloudflare Tunnel

Fügen Sie keinen zweiten Projektdienst hinzu. Schreiben Sie das Token auf das NAS und aktivieren Sie den Tunnel danach unter **Einstellungen → Externer Zugriff** (über Neustarts hinweg gespeichert). Optional setzen Sie `AMM_CLOUDFLARE_TUNNEL_ENABLED=true` im Projekt-Compose. Siehe [CLOUDFLARE.md](CLOUDFLARE.md).

```bash
sudo mkdir -p /volume1/docker/aio-media-manager/config/cloudflare
sudo tee /volume1/docker/aio-media-manager/config/cloudflare/tunnel.token >/dev/null <<'EOF'
eyJ...paste-token...
EOF
sudo chmod 600 /volume1/docker/aio-media-manager/config/cloudflare/tunnel.token
```

## Bestehende Installationen: Privileged-Modus abschalten

Installationen von vor den neuen Standardwerten laufen privileged mit `SYS_MODULE`. Das Image braucht jetzt nur `NET_ADMIN`, `SYS_ADMIN`, den `ip_forward`-Sysctl, `apparmor:unconfined` und eine `device_cgroup_rules`-Regel, mit der AIO `/dev/net/tun` selbst anlegt (kein gemapptes Gerät, der Container startet also auch, wenn DSM `tun` nicht geladen hat). Ein Startskript in `/usr/local/etc/rc.d` lädt `tun` nach jedem Neustart wieder. Das Migrationsskript sichert deine Projekt-`docker-compose.yml`, stellt sie auf diese Werte um (Ports, Pfade, GPU und eigene Zusatzparameter bleiben erhalten) und erstellt den Container neu. Ein zweiter Lauf ändert nichts.

```bash
curl -fsSL https://raw.githubusercontent.com/Qballjos/aio-media-server-manager/main/deploy/synology/migrate.sh -o /tmp/aio-migrate.sh
sudo env PULL=1 sh /tmp/aio-migrate.sh
```

Mit `PULL=1` (`sudo env PULL=1 sh …`) wird im selben Schritt das neueste Image geladen; `PROJECT=` setzen, wenn das Projekt nicht in `/volume1/docker/aio-media-manager` liegt. Das Skript findet Docker selbst in `/usr/local/bin` (DSMs `sudo` lässt den Ordner im Pfad weg). Für Nightly-Builds ersetze `main` in der URL durch `beta`. Mit `RESTART=0` wird nur die Datei umgeschrieben. Schritt für Schritt, auch ohne SSH über den Aufgabenplaner: [Synology-Upgrade-Anleitung](SYNOLOGY_UPGRADE.md) (Englisch).

## Rechte

`PUID`/`PGID` in der Compose-Datei müssen zum `chown` passen, den das Skript angewendet hat. Wenn Apps nicht schreiben können, korrigieren Sie den Besitzer über SSH, statt als root zu laufen.
