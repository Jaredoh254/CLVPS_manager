#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root: sudo ./install.sh"; exit 1; }
. /etc/os-release
[[ "${ID:-}" == ubuntu && "${VERSION_ID:-}" == "24.04" ]] || {
  echo "CLVPS currently supports Ubuntu 24.04 only."; exit 1;
}
SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for f in core.sh clvps.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh tls.sh clvpsctl.py clvps-client; do
  [[ -f "$SRC/$f" ]] || { echo "Missing package file: $f"; exit 1; }
done
[[ -x "$SRC/syntax-check.sh" && -f "$SRC/tests/test_protocol_accounts.py" ]] || {
  echo "Missing validation scripts/tests; refusing installation." >&2
  exit 1
}
echo "Running pre-install syntax and regression checks..."
bash "$SRC/syntax-check.sh"

STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p /var/backups/clvps /usr/local/lib/clvps /etc/clvps /var/lib/clvps
if [[ -d /usr/local/lib/clvps ]] && find /usr/local/lib/clvps -mindepth 1 -print -quit | grep -q .; then
  tar -czf "/var/backups/clvps/preinstall-$STAMP.tar.gz" -C /usr/local/lib clvps
fi
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y curl ca-certificates jq python3 openssl build-essential zlib1g-dev libtomcrypt-dev libtommath-dev libpam0g-dev
install -m 0755 "$SRC/clvps.sh" /usr/local/sbin/clvps
install -m 0755 "$SRC/clvps-client" /usr/local/sbin/clvps-client
for f in core.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh tls.sh clvpsctl.py; do
  install -m 0644 "$SRC/$f" "/usr/local/lib/clvps/$f"
done
touch /etc/clvps/config /var/lib/clvps/users.tsv
chmod 0600 /etc/clvps/config /var/lib/clvps/users.tsv
ln -sf /usr/local/sbin/clvps /usr/local/bin/clvps
ln -sf /usr/local/sbin/clvps-client /usr/local/bin/clvps-client

cat >/etc/systemd/system/clvps-expiry.service <<'EOF'
[Unit]
Description=PLAN B NET expired protocol account cleanup
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/local/lib/clvps/clvpsctl.py expire
EOF

cat >/etc/systemd/system/clvps-expiry.timer <<'EOF'
[Unit]
Description=Run PLAN B NET account expiry cleanup periodically

[Timer]
OnBootSec=3min
OnUnitActiveSec=5min
Persistent=true
Unit=clvps-expiry.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now clvps-expiry.timer
echo
echo "CLVPS management foundation installed."
echo "Run: clvps"
echo "Client details: clvps-client SERVER_IP_OR_HOST"
echo "OpenSSH configuration was not changed."
