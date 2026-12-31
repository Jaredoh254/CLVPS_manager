#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
failed=0
for f in setup.sh install.sh clvps.sh core.sh ssh_accounts.sh xray.sh ws.sh dropbear.sh tls.sh syntax-check.sh clvps-client; do
  if bash -n "$f"; then echo "OK bash: $f"; else failed=1; fi
done
python3 -m py_compile clvpsctl.py && echo "OK python: clvpsctl.py" || failed=1
if python3 -m unittest discover -s tests -v; then echo "OK protocol, WebSocket and TLS routing tests"; else failed=1; fi
(( failed == 0 )) || exit 1
echo "Syntax checks passed. This does not prove live protocol connectivity."
