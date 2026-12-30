#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
bash -n install.sh clvps lib/core.sh modules/ssh_accounts.sh
echo "Shell syntax checks passed."
