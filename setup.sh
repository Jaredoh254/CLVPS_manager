#!/usr/bin/env bash
set -Eeuo pipefail

[[ $EUID -eq 0 ]] || { echo 'Run as root: sudo bash setup.sh'; exit 1; }
. /etc/os-release
[[ "${ID:-}" == ubuntu && "${VERSION_ID:-}" == 24.04 ]] || {
  echo 'CLVPS currently supports Ubuntu 24.04 LTS only.' >&2
  exit 1
}

command -v curl >/dev/null 2>&1 || {
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y curl ca-certificates
}

REPO='https://raw.githubusercontent.com/Jaredoh254/CLVPS_manager/main'
FILES=(setup.sh install.sh clvps.sh core.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh tls.sh clvpsctl.py clvps-client syntax-check.sh tests/test_protocol_accounts.py tests/test_websocket_bridge.py tests/test_tls_sni_router.py)
SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
TEMP_DIR=''
if [[ ! -s "$SRC/install.sh" || ! -s "$SRC/clvpsctl.py" || ! -s "$SRC/tests/test_websocket_bridge.py" || ! -s "$SRC/tests/test_tls_sni_router.py" ]]; then
  TEMP_DIR="$(mktemp -d /tmp/clvps-bootstrap.XXXXXX)"
  trap '[[ -z "$TEMP_DIR" ]] || rm -rf "$TEMP_DIR"' EXIT
  for file in "${FILES[@]}"; do
    echo "Downloading ${file}..."
    mkdir -p "$(dirname "$TEMP_DIR/$file")"
    curl -fLsS --retry 3 "$REPO/$file" -o "$TEMP_DIR/$file" || {
      echo "Download failed: $file" >&2
      exit 1
    }
  done
  SRC="$TEMP_DIR"
else
  echo "Using the checked-out CLVPS source tree."
fi
chmod 0755 "$SRC/install.sh" "$SRC/clvps.sh" "$SRC/clvps-client" "$SRC/syntax-check.sh"
echo 'Running pre-install syntax and regression checks...'
bash "$SRC/syntax-check.sh"
echo 'Starting CLVPS installer...'
bash "$SRC/install.sh"
echo 'Bootstrap completed. Run: clvps'
