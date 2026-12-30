#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root: sudo ./install.sh"; exit 1; }
. /etc/os-release
[[ "${ID:-}" == ubuntu && "${VERSION_ID:-}" == "24.04" ]] || {
  echo "CLVPS currently supports Ubuntu 24.04 only."; exit 1;
}
SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for f in core.sh clvps.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh clvpsctl.py; do
  [[ -f "$SRC/$f" ]] || { echo "Missing package file: $f"; exit 1; }
done

STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p /var/backups/clvps /usr/local/lib/clvps /etc/clvps /var/lib/clvps
if [[ -e /usr/local/lib/clvps ]]; then
  tar -czf "/var/backups/clvps/preinstall-$STAMP.tar.gz" -C /usr/local/lib clvps 2>/dev/null || true
fi
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y curl ca-certificates jq python3 openssl build-essential zlib1g-dev libtomcrypt-dev libtommath-dev
install -m 0755 "$SRC/clvps.sh" /usr/local/sbin/clvps
for f in core.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh clvpsctl.py; do
  install -m 0644 "$SRC/$f" "/usr/local/lib/clvps/$f"
done
install -m 0600 /dev/null /etc/clvps/config
touch /var/lib/clvps/users.tsv
chmod 0600 /var/lib/clvps/users.tsv
ln -sf /usr/local/sbin/clvps /usr/local/bin/clvps
echo
echo "CLVPS foundation installed."
echo "Run: clvps"
echo "Xray, WebSocket and Dropbear are installed from their menu actions, not silently."
echo "OpenSSH configuration was not changed."
