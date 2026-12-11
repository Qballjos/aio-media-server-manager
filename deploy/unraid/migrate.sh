#!/bin/sh
# Move an existing Unraid install off privileged mode.
#
# Older templates ran the container privileged with --cap-add=SYS_MODULE. The
# current image only needs NET_ADMIN + SYS_ADMIN, ip_forward and /dev/net/tun
# for the optional VPN. This script edits your saved user template (a
# timestamped backup is kept next to it), keeps every other setting (paths,
# ports, GPU, your own extra parameters), adds the HolyArrs port (6262) if it is
# missing and recreates the container.
#
# Run as root on Unraid (terminal or User Scripts):
#   sh migrate.sh
# Options (environment):
#   TEMPLATE=/boot/config/plugins/dockerMan/templates-user/my-aio-media-manager.xml
#   CONTAINER=aio-media-manager   container name
#   RESTART=0                     only rewrite the template

set -eu

TEMPLATE="${TEMPLATE:-/boot/config/plugins/dockerMan/templates-user/my-aio-media-manager.xml}"
CONTAINER="${CONTAINER:-aio-media-manager}"
RESTART="${RESTART:-1}"
TUN_PATH="${TUN_PATH:-/dev/net/tun}"
UPDATE_CONTAINER="${UPDATE_CONTAINER:-/usr/local/emhttp/plugins/dynamix.docker.manager/scripts/update_container}"

if [ "$(id -u)" != 0 ]; then
  echo "Run this script as root on Unraid." >&2
  exit 1
fi
if [ ! -f "${TEMPLATE}" ]; then
  echo "No saved template at ${TEMPLATE}. Set TEMPLATE to your my-<name>.xml in templates-user." >&2
  exit 1
fi
if ! grep -q '<ExtraParams' "${TEMPLATE}" || ! grep -q '</Container>' "${TEMPLATE}"; then
  echo "${TEMPLATE} does not look like an Unraid container template; it was not changed." >&2
  exit 1
fi

# The VPN (wireguard-go/OpenVPN) needs /dev/net/tun.
if [ ! -c "${TUN_PATH}" ] && command -v modprobe >/dev/null 2>&1; then
  modprobe tun 2>/dev/null || true
fi

stamp="$(date +%Y%m%d%H%M%S)"
backup="${TEMPLATE}.bak-${stamp}"
cp -p "${TEMPLATE}" "${backup}"
tmp="$(mktemp "$(dirname "${TEMPLATE}")/.aio-template.XXXXXX")"
trap 'rm -f "${tmp}"' EXIT HUP INT TERM

awk '
function rebuild(params,    n, parts, i, out, tok) {
  n = split(params, parts, /[ \t]+/)
  out = "--cap-add=NET_ADMIN --cap-add=SYS_ADMIN --sysctl net.ipv4.ip_forward=1"
  for (i = 1; i <= n; i++) {
    tok = parts[i]
    if (tok == "") continue
    if (tok == "--privileged" || tok == "--privileged=true") continue
    if (tok == "--cap-add=SYS_MODULE" || tok == "--cap-add=NET_ADMIN" || tok == "--cap-add=SYS_ADMIN") continue
    if (tok == "--sysctl=net.ipv4.ip_forward=1") continue
    if ((tok == "--cap-add" || tok == "--sysctl") && i < n) {
      if (parts[i + 1] == "SYS_MODULE" || parts[i + 1] == "NET_ADMIN" || parts[i + 1] == "SYS_ADMIN" || parts[i + 1] == "net.ipv4.ip_forward=1") { i++; continue }
    }
    out = out " " tok
  }
  return out
}
{
  line = $0
  if (line ~ /<Privileged>/) {
    sub(/<Privileged>[^<]*<\/Privileged>/, "<Privileged>false</Privileged>", line)
  }
  if (line ~ /<ExtraParams\/>/) {
    sub(/<ExtraParams\/>/, "<ExtraParams>" rebuild("") "</ExtraParams>", line)
  } else if (match(line, /<ExtraParams>[^<]*<\/ExtraParams>/)) {
    inner = substr(line, RSTART + 13, RLENGTH - 13 - 14)
    line = substr(line, 1, RSTART - 1) "<ExtraParams>" rebuild(inner) "</ExtraParams>" substr(line, RSTART + RLENGTH)
  }
  if (line ~ /Target="\/dev\/net\/tun"/) has_tun = 1
  if (line ~ /Target="6262"/) has_holyarrs = 1
  if (line ~ /<\/Container>/ && !has_holyarrs) {
    print "  <Config Name=\"HolyArrs\" Target=\"6262\" Default=\"6262\" Mode=\"tcp\" Description=\"HolyArrs WebUI\" Type=\"Port\" Display=\"advanced\" Required=\"false\" Mask=\"false\">6262</Config>"
    has_holyarrs = 1
  }
  if (line ~ /<\/Container>/ && !has_tun) {
    print "  <Config Name=\"TUN device\" Target=\"/dev/net/tun\" Default=\"/dev/net/tun\" Mode=\"rw\" Description=\"Needed by the optional VPN (wireguard-go/OpenVPN).\" Type=\"Device\" Display=\"advanced\" Required=\"false\" Mask=\"false\">/dev/net/tun</Config>"
    has_tun = 1
  }
  print line
}
' "${TEMPLATE}" > "${tmp}"

if ! grep -q '<Privileged>false</Privileged>' "${tmp}" || ! grep -q 'Target="/dev/net/tun"' "${tmp}"; then
  echo "Could not rewrite ${TEMPLATE}; it was left unchanged." >&2
  exit 1
fi

chmod 644 "${tmp}" 2>/dev/null || true
mv "${tmp}" "${TEMPLATE}"
trap - EXIT HUP INT TERM

echo "Updated ${TEMPLATE} (backup: ${backup})."
if [ ! -c "${TUN_PATH}" ]; then
  echo "Note: ${TUN_PATH} is missing, so the VPN stays unavailable until 'modprobe tun' works on this server."
fi

manual="Docker tab → ${CONTAINER} → Edit → Apply (no changes needed) recreates it with the new settings."
if [ "${RESTART}" != 1 ]; then
  echo "Recreate the container to apply: ${manual}"
  exit 0
fi
if [ -x "${UPDATE_CONTAINER}" ] && "${UPDATE_CONTAINER}" "${CONTAINER}"; then
  echo "Recreated ${CONTAINER} without privileged mode."
else
  echo "Could not recreate ${CONTAINER} from the shell. ${manual}"
fi
