#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
xray_setup() {
  clvps_root || return
  echo "Installing Xray-core using the upstream project's install-release script..."
  bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
  command -v xray >/dev/null || { echo "Xray binary not found; stopping."; return 1; }
  mkdir -p /usr/local/etc/xray
  python3 /usr/local/lib/clvps/clvpsctl.py xray-init || { echo "Xray initialization failed; existing config was not replaced."; return 1; }
  xray run -test -c /usr/local/etc/xray/config.json || { echo "Xray config validation failed; not restarting service."; return 1; }
  systemctl enable xray
  if ! systemctl restart xray; then
    echo "Xray failed to restart. Recent service log:"
    journalctl -u xray -n 40 --no-pager
    return 1
  fi
  systemctl is-active --quiet xray || { echo "Xray is not active; check journalctl -u xray."; return 1; }
  echo "VLESS REALITY + Vision: TCP 443."
  echo "VMess WebSocket: TCP 8081, path /planb-ws."
  echo "SSH WebSocket default: TCP 8080 (separate listener)."
  echo "If UFW is active, allow TCP 443 and 8081. Only open 8080 when SSH WebSocket is installed."
  echo "Client details: clvps-client SERVER_IP_OR_HOST"
}
trojan_setup() {
  clvps_root || return
  command -v xray >/dev/null || { echo "Install Xray first (menu option 5)."; return; }
  read -r -p "Domain name (DNS must point to this VPS): " domain
  [[ "$domain" =~ ^([A-Za-z0-9-]+\.)+[A-Za-z]{2,}$ ]] || { echo "Invalid domain."; return; }
  read -r -p "Full certificate path: " cert
  read -r -p "Full private-key path: " key
  [[ -s "$cert" && -s "$key" ]] || { echo "Certificate/key file missing or empty."; return; }
  python3 /usr/local/lib/clvps/clvpsctl.py trojan-add "$domain" "$cert" "$key" || return
  xray run -test -c /usr/local/etc/xray/config.json || { echo "Xray config test failed; not restarting."; return 1; }
  systemctl restart xray
  systemctl is-active --quiet xray || { echo "Xray failed to start; inspect journalctl -u xray."; return 1; }
  echo "Trojan listener added on TCP 8443. Ensure TCP 8443 is reachable and the certificate is valid."
}
