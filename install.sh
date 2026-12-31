#!/usr/bin/env bash
set -Eeuo pipefail

[[ $EUID -eq 0 ]] || { echo "Run as root: sudo ./install.sh"; exit 1; }
. /etc/os-release
[[ "${ID:-}" == "ubuntu" && "${VERSION_ID:-}" == "24.04" ]] || {
  echo "CLVPS currently supports Ubuntu 24.04 only."; exit 1;
}
[[ -d /run/systemd/system ]] || { echo "A running systemd environment is required."; exit 1; }

SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for f in core.sh clvps.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh tls.sh clvpsctl.py clvps-client; do
  [[ -s "$SRC/$f" ]] || { echo "Missing or empty package file: $f" >&2; exit 1; }
done
[[ -x "$SRC/syntax-check.sh" && -s "$SRC/tests/test_protocol_accounts.py" && -s "$SRC/tests/test_websocket_bridge.py" && -s "$SRC/tests/test_tls_sni_router.py" ]] || {
  echo "Missing validation scripts or protocol/WebSocket/TLS routing integration tests; refusing installation." >&2
  exit 1
}

echo "Running pre-install syntax and regression checks..."
bash "$SRC/syntax-check.sh"

echo "Installing runtime and Dropbear build dependencies..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  curl ca-certificates jq python3 openssl build-essential zlib1g-dev \
  libtomcrypt-dev libtommath-dev libpam0g-dev iproute2 procps passwd

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="/var/backups/clvps"
BACKUP_ARCHIVE="$BACKUP_DIR/preinstall-$STAMP.tar.gz"
mkdir -p "$BACKUP_DIR"
TARGETS=(
  usr/local/lib/clvps
  usr/local/sbin/clvps
  usr/local/sbin/clvps-client
  usr/local/bin/clvps
  usr/local/bin/clvps-client
  etc/clvps
  var/lib/clvps
  etc/systemd/system/clvps-expiry.service
  etc/systemd/system/clvps-expiry.timer
)
EXISTING=()
for path in "${TARGETS[@]}"; do
  [[ -e "/$path" || -L "/$path" ]] && EXISTING+=("$path")
done
if (("${#EXISTING[@]}" > 0)); then
  tar -czpf "$BACKUP_ARCHIVE" -C / "${EXISTING[@]}"
  tar -tzf "$BACKUP_ARCHIVE" >/dev/null
  echo "Previous CLVPS files backed up and verified: $BACKUP_ARCHIVE"
fi

TIMER_WAS_ACTIVE=0
TIMER_WAS_ENABLED=0
systemctl is-active --quiet clvps-expiry.timer && TIMER_WAS_ACTIVE=1 || true
systemctl is-enabled --quiet clvps-expiry.timer && TIMER_WAS_ENABLED=1 || true
ROLLBACK_DONE=0
rollback_install() {
  local rc="${1:-1}"
  (( ROLLBACK_DONE == 0 )) || return "$rc"
  ROLLBACK_DONE=1
  trap - ERR INT TERM
  echo "Installation failed or was interrupted; restoring previous CLVPS files..." >&2
  systemctl stop clvps-expiry.timer 2>/dev/null || true
  for path in "${TARGETS[@]}"; do rm -rf -- "/$path"; done
  if [[ -s "$BACKUP_ARCHIVE" ]]; then
    if ! tar -xzpf "$BACKUP_ARCHIVE" -C /; then
      echo "CRITICAL: restore failed. Backup retained at $BACKUP_ARCHIVE" >&2
      return 1
    fi
  fi
  systemctl daemon-reload || true
  if (( TIMER_WAS_ENABLED )); then systemctl enable clvps-expiry.timer >/dev/null 2>&1 || true
  else systemctl disable clvps-expiry.timer >/dev/null 2>&1 || true; fi
  if (( TIMER_WAS_ACTIVE )); then systemctl start clvps-expiry.timer >/dev/null 2>&1 || true
  else systemctl stop clvps-expiry.timer >/dev/null 2>&1 || true; fi
  echo "Previous CLVPS state restored." >&2
  return "$rc"
}
trap 'rollback_install $?' ERR
trap 'rollback_install 130; exit 130' INT
trap 'rollback_install 143; exit 143' TERM

install -d -m 0755 /usr/local/lib/clvps /etc/clvps /var/lib/clvps
install -m 0755 "$SRC/clvps.sh" /usr/local/sbin/clvps
install -m 0755 "$SRC/clvps-client" /usr/local/sbin/clvps-client
for f in core.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh tls.sh clvpsctl.py; do
  install -m 0644 "$SRC/$f" "/usr/local/lib/clvps/$f"
done
touch /etc/clvps/config /var/lib/clvps/users.tsv
chmod 0600 /etc/clvps/config /var/lib/clvps/users.tsv
ln -sfn /usr/local/sbin/clvps /usr/local/bin/clvps
ln -sfn /usr/local/sbin/clvps-client /usr/local/bin/clvps-client

cat >/etc/systemd/system/clvps-expiry.service <<'EOF'
[Unit]
Description=PLAN B NET expired protocol account cleanup
After=network-online.target
Wants=network-online.target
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
systemctl is-active --quiet clvps-expiry.timer
[[ -x /usr/local/sbin/clvps && -x /usr/local/sbin/clvps-client ]]
[[ -s /usr/local/lib/clvps/clvpsctl.py && -s /etc/systemd/system/clvps-expiry.service ]]
python3 -m py_compile /usr/local/lib/clvps/clvpsctl.py
systemctl list-timers --all clvps-expiry.timer --no-pager >/dev/null

trap - ERR INT TERM
echo
echo "CLVPS management foundation installed and verified."
echo "Run: clvps"
echo "Client details: clvps-client SERVER_IP_OR_HOST"
echo "OpenSSH configuration was not changed."
[[ ! -s "$BACKUP_ARCHIVE" ]] || echo "Previous installation backup: $BACKUP_ARCHIVE"
