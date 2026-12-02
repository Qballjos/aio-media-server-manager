#!/bin/sh
# Move an existing Synology install off privileged mode.
#
# Older installs ran the container with `privileged: true` and SYS_MODULE. The
# current image only needs NET_ADMIN + SYS_ADMIN, ip_forward and /dev/net/tun
# for the optional VPN. This script rewrites the project's docker-compose.yml
# (a timestamped backup is kept next to it), keeps every other setting
# (ports, volumes, /dev/dri, environment) and recreates the container.
#
# Run over SSH on the NAS:
#   sudo sh migrate.sh
# Options (environment):
#   PROJECT=/volume1/docker/aio-media-manager   project folder
#   RESTART=0                                   only rewrite the file
#   PULL=1                                      pull the image before recreating

set -eu

# Container Manager installs docker in /usr/local/bin, which sudo's PATH omits on DSM.
PATH="${PATH}:/usr/local/bin:/var/packages/ContainerManager/target/usr/bin"
export PATH

VOLUME="${VOLUME:-/volume1}"
PROJECT="${PROJECT:-${VOLUME}/docker/aio-media-manager}"
COMPOSE="${PROJECT}/docker-compose.yml"
COMPOSE_PROJECT="${COMPOSE_PROJECT:-aio-media-manager}"
RESTART="${RESTART:-1}"
PULL="${PULL:-0}"
TUN_PATH="${TUN_PATH:-/dev/net/tun}"

if [ ! -f "${COMPOSE}" ]; then
  echo "No docker-compose.yml at ${COMPOSE}. Set PROJECT to your AIO project folder." >&2
  exit 1
fi
if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo "Container Manager's Docker engine is not ready. Start Container Manager and run this script with sudo." >&2
  exit 1
fi

# The VPN (wireguard-go/OpenVPN) needs /dev/net/tun. DSM often loads tun only on demand.
if [ ! -c "${TUN_PATH}" ] && [ -f /lib/modules/tun.ko ]; then
  insmod /lib/modules/tun.ko 2>/dev/null || true
fi
TUN=no
if [ -c "${TUN_PATH}" ] || [ "${TUN_PRESENT:-}" = 1 ]; then
  TUN=yes
fi

stamp="$(date +%Y%m%d%H%M%S)"
backup="${COMPOSE}.bak-${stamp}"
cp -p "${COMPOSE}" "${backup}"
tmp="$(mktemp "${PROJECT}/.docker-compose.XXXXXX")"
trap 'rm -f "${tmp}"' EXIT HUP INT TERM

# The generated file has one service whose keys sit at four spaces. Drop the
# old privilege settings and append the new ones at the end of that service.
if ! awk -v tun="${TUN}" '
function close_devices() {
  if (in_devices && tun == "yes") print "      - /dev/net/tun:/dev/net/tun"
  in_devices = 0
}
{
  line = $0
  if (skip) {
    if (line ~ /^      / || line ~ /^[[:space:]]*$/) next
    skip = 0
  }
  if (in_devices && line !~ /^      - /) close_devices()
  if (line ~ /^[^ #]/) {
    if (seen_services) layout_error = 1
    if (line ~ /^services:/) seen_services = 1
  }
  if (line ~ /^    privileged:/) next
  if (line ~ /^    cap_add:/ || line ~ /^    sysctls:/) { skip = 1; next }
  if (line ~ /^    # Last resort if the VPN still fails: privileged: true$/) next
  if (line ~ /^    # Not privileged: only what the optional VPN needs/) next
  if (line ~ /^    devices:/) { print line; in_devices = 1; had_devices = 1; next }
  if (in_devices && line ~ /\/dev\/net\/tun/) next
  print line
}
END {
  if (layout_error) exit 3
  close_devices()
  print "    # Not privileged: only what the optional VPN needs, scoped to this container."
  print "    cap_add:"
  print "      - NET_ADMIN"
  print "      - SYS_ADMIN"
  print "    sysctls:"
  print "      net.ipv4.ip_forward: \"1\""
  if (!had_devices && tun == "yes") {
    print "    devices:"
    print "      - /dev/net/tun:/dev/net/tun"
  }
  print "    # Last resort if the VPN still fails: privileged: true"
}
' "${COMPOSE}" > "${tmp}"; then
  echo "${COMPOSE} has a custom layout (more than the AIO service). Edit it by hand: remove privileged/SYS_MODULE and add NET_ADMIN, SYS_ADMIN, the ip_forward sysctl and /dev/net/tun." >&2
  exit 1
fi

# Refuse to install a file Docker cannot read; the original stays in place.
if docker compose version >/dev/null 2>&1; then
  if ! docker compose -f "${tmp}" config -q >/dev/null 2>&1; then
    echo "The rewritten compose file did not validate; ${COMPOSE} was left unchanged." >&2
    exit 1
  fi
fi

chmod 644 "${tmp}"
mv "${tmp}" "${COMPOSE}"
trap - EXIT HUP INT TERM

echo "Updated ${COMPOSE} (backup: ${backup})."
if [ "${TUN}" = no ]; then
  echo "Note: ${TUN_PATH} is missing, so the VPN stays unavailable until it exists (see SYNOLOGY_ADVANCED.md)."
fi

if [ "${RESTART}" != 1 ]; then
  echo "Recreate the container to apply: Container Manager → Project → aio-media-manager → Action → Build."
  exit 0
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "docker compose is not available over SSH. Recreate the container in Container Manager → Project → aio-media-manager → Action → Build."
  exit 0
fi
if [ "${PULL}" = 1 ]; then
  docker compose -p "${COMPOSE_PROJECT}" -f "${COMPOSE}" pull
fi
if docker compose -p "${COMPOSE_PROJECT}" -f "${COMPOSE}" up -d --force-recreate; then
  echo "Recreated the container without privileged mode. Open http://<nas-ip>:8080"
else
  echo "Could not recreate it from SSH. In Container Manager: Project → aio-media-manager → Action → Build." >&2
  exit 1
fi
