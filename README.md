# CLVPS Manager — Phase 2 protocol module

Brand: **PLAN B NET**
Target: Ubuntu 24.04 LTS with the initial CLVPS bootstrap and Xray installed.

## What this phase adds

- VLESS + REALITY + Vision over TCP on port 443.
- VMess over WebSocket (no TLS) on port 10000, path `/vmess`.
- Automatic UUID, REALITY key pair, short ID and client-link generation.
- Xray config validation before service restart, with a backup of the previous config.

## Install

Run as root on the target VPS:

```bash
bash install-phase2.sh
```

Then:

```bash
clvps-protocols show
clvps-protocols links
```

Allow inbound TCP 443 and 10000 in the provider firewall and UFW (if enabled).

## Important limitations

- This is a Phase 2 add-on, not the complete CLVPS Manager.
- It intentionally replaces the Xray config with the two CLVPS inbounds after backing up the previous config. Do not run it if you have custom Xray inbounds you need to preserve.
- It creates one shared UUID for initial protocol testing. Multi-user protocol account management is a later integration task.
- VMess WebSocket here is unencrypted. Use only for testing or behind a properly configured TLS reverse proxy; do not expose sensitive traffic over untrusted networks.
- Trojan/TLS is not enabled because a valid domain and trusted certificate are required for a safe default.
- SSH WebSocket is not included in this phase.
- No claim of production readiness is made until tested on a clean Ubuntu 24.04 VPS and from external client networks.
