#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root."; exit 1; }
[[ -r /etc/os-release ]] || { echo "Cannot identify operating system."; exit 1; }
. /etc/os-release
[[ "${ID:-}" == ubuntu && "${VERSION_ID:-}" == "24.04" ]] || {
  echo "This development installer supports Ubuntu 24.04 only."; exit 1;
}
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for f in core.sh ssh_accounts.sh clvps.sh; do
  [[ -f "$SCRIPT_DIR/$f" ]] || { echo "Missing required file: $f"; exit 1; }
done
install -d -m 0755 /usr/local/lib/clvps
install -m 0755 "$SCRIPT_DIR/core.sh" /usr/local/lib/clvps/core.sh
install -m 0755 "$SCRIPT_DIR/ssh_accounts.sh" /usr/local/lib/clvps/ssh_accounts.sh
install -m 0755 "$SCRIPT_DIR/clvps.sh" /usr/local/sbin/clvps
echo "CLVPS development foundation installed."
echo "Open the menu with: clvps"
echo "This is not the complete VPN installer; see README.md."
