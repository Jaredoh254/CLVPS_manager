#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
xray_setup() {
  clvps_root || return
  echo "Installing Xray-core using the upstream project's install-release script..."
  bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
  command -v xray >/dev/null || { echo "Xray binary not found; stopping."; return 1; }
  mkdir -p /usr/local/etc/xray
  python3 /usr/local/lib/clvps/clvpsctl.py xray-init
  systemctl enable xray
  systemctl restart xray
  systemctl --no-pager --full status xray || true
  echo "VLESS REALITY + VMess WS base config written. Retrieve client details with: clvps-client"
}
trojan_setup() {
  clvps_root || return
  command -v xray >/dev/null || { echo "Install Xray first (menu option 5)."; return; }
  read -r -p "Domain name (DNS must point to this VPS): " domain
  [[ "$domain" =~ ^([A-Za-z0-9-]+\.)+[A-Za-z]{2,}$ ]] || { echo "Invalid domain."; return; }
  read -r -p "Full certificate path: " cert
  read -r -p "Full private-key path: " key
  [[ -s "$cert" && -s "$key" ]] || { echo "Certificate/key file missing or empty."; return; }
  python3 /usr/local/lib/clvps/clvpsctl.py trojan-add "$domain" "$cert" "$key"
  systemctl restart xray
  echo "Trojan listener added. Ensure TCP port 443 is reachable and certificate is valid."
}
