#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo: sudo clvps"; exit 1; }
source /usr/local/lib/clvps/core.sh
source /usr/local/lib/clvps/ssh_accounts.sh
source /usr/local/lib/clvps/xray.sh
source /usr/local/lib/clvps/ws.sh
source /usr/local/lib/clvps/dropbear.sh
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
  echo "8) Build/install Dropbear 2019.78 (separate port)"
  echo "9) Server status"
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
    9) clvps_info || echo "Could not read server status."; clvps_pause ;;
    0) exit 0 ;;
    *) echo "Invalid choice."; sleep 1 ;;
  esac
done
