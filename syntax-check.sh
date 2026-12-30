#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for f in install.sh clvps.sh core.sh ssh_accounts.sh; do
  bash -n "$SCRIPT_DIR/$f"
done
echo "Shell syntax checks passed."
