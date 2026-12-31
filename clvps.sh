#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo: sudo clvps"; exit 1; }
source /usr/local/lib/clvps/core.sh
source /usr/local/lib/clvps/ssh_accounts.sh
source /usr/local/lib/clvps/xray.sh
source /usr/local/lib/clvps/ws.sh
source /usr/local/lib/clvps/dropbear.sh
source /usr/local/lib/clvps/tls.sh

protocol_accounts_menu() {
  local action protocol username days
  while true; do
    echo
    echo "===== PLAN B NET PROTOCOL ACCOUNTS ====="
    echo "Customer connection limit: UNLIMITED (default)"
    echo "1) Create VLESS account"
    echo "2) Create VMess account"
    echo "3) Create Trojan account"
    echo "4) Delete protocol account"
    echo "5) Renew protocol account"
    echo "6) List protocol accounts"
    echo "0) Back"
    read -r -p "Select: " action
    case "$action" in
      1) protocol=vless; read -r -p "Username: " username; read -r -p "Validity days [30]: " days; days=${days:-30}; python3 /usr/local/lib/clvps/clvpsctl.py account create "$protocol" "$username" "$days" ;;
      2) protocol=vmess; read -r -p "Username: " username; read -r -p "Validity days [30]: " days; days=${days:-30}; python3 /usr/local/lib/clvps/clvpsctl.py account create "$protocol" "$username" "$days" ;;
      3) protocol=trojan; read -r -p "Username: " username; read -r -p "Validity days [30]: " days; days=${days:-30}; python3 /usr/local/lib/clvps/clvpsctl.py account create "$protocol" "$username" "$days" ;;
      4) read -r -p "Protocol (vless/vmess/trojan): " protocol; read -r -p "Username: " username; python3 /usr/local/lib/clvps/clvpsctl.py account delete "$protocol" "$username" ;;
      5) read -r -p "Protocol (vless/vmess/trojan): " protocol; read -r -p "Username: " username; read -r -p "Add days [30]: " days; days=${days:-30}; python3 /usr/local/lib/clvps/clvpsctl.py account renew "$protocol" "$username" "$days" ;;
      6) read -r -p "Protocol (vless/vmess/trojan): " protocol; python3 /usr/local/lib/clvps/clvpsctl.py account list "$protocol" all ;;
      0) return 0 ;;
      *) echo "Invalid selection." ;;
    esac
    read -r -p "Press Enter to continue..." _
  done
}

while true; do
  clear 2>/dev/null || true
  echo "======================================"
  echo "       PLAN B NET — CLVPS MANAGER"
  echo "       PLAN B NET IS THE DEVELOPER"
  echo "======================================"
  echo "1) Create SSH account"
  echo "2) Delete SSH account"
  echo "3) Renew SSH account"
  echo "4) List SSH accounts"
  echo "5) Install/configure Xray (VLESS REALITY + VMess WS)"
  echo "6) Configure Trojan TLS (domain + certificate required)"
  echo "7) Install SSH WebSocket service"
  echo "8) Build/install Dropbear 2019.78 (WebSocket/TLS backend)"
  echo "9) Configure SSH TLS + VLESS shared port 443 (Stunnel/HAProxy)"
  echo "10) Server status"
  echo "11) Manage VLESS / VMess / Trojan accounts"
  echo "0) Exit"
  read -r -p "Select: " choice
  case "$choice" in
    1) ssh_create || echo "SSH account operation did not complete."; clvps_pause ;;
    2) ssh_delete || echo "SSH account operation did not complete."; clvps_pause ;;
    3) ssh_renew || echo "SSH account operation did not complete."; clvps_pause ;;
    4) ssh_list || echo "Could not list SSH accounts."; clvps_pause ;;
    5) xray_setup || echo "Xray setup did not complete."; clvps_pause ;;
    6) trojan_setup || echo "Trojan setup did not complete."; clvps_pause ;;
    7) ws_setup || echo "SSH WebSocket setup did not complete."; clvps_pause ;;
    8) dropbear_setup || echo "Dropbear setup did not complete."; clvps_pause ;;
    9) ssh_tls_setup || echo "SSH TLS / shared port 443 setup did not complete."; clvps_pause ;;
    10) clvps_info || echo "Could not read server status."; clvps_pause ;;
    11) protocol_accounts_menu ;;
    0) exit 0 ;;
    *) echo "Invalid choice."; sleep 1 ;;
  esac
done
