# CLVPS Manager — PLAN B NET (client command patch)

This patch adds the missing `clvps-client` command to the existing v0.2 package.

## Files in this patch
Replace these existing files on the repository `main` branch:
- `install.sh`
- `clvpsctl.py`
- `syntax-check.sh`

Add this new file:
- `clvps-client`

Keep the other existing files unchanged.

## What the command does
After the updated package is installed, run:
```bash
sudo clvps-client SERVER_IP_OR_HOST
```
It reads the existing Xray configuration and prints VLESS REALITY and Trojan links only when their required settings are present.

It deliberately reports VMess as local-only when its inbound is bound to `127.0.0.1`; it does not fabricate a public VMess link. A public WebSocket reverse-proxy/front-end still needs to be implemented and configured before VMess WS can be advertised to clients.

## Important
This patch does not make the whole CLVPS manager production-ready. It fixes the missing command only. Run `bash -n` and `python3 -m py_compile` checks before deployment, and test on a fresh Ubuntu 24.04 VPS. Do not overwrite the repository's other files.
