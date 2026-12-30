#!/usr/bin/env bash
set -Eeuo pipefail

LIB_DIR="/usr/local/lib/clvps"
[[ -r "$LIB_DIR/core.sh" ]] || { echo "CLVPS core library is missing. Re-run the installer."; exit 1; }
[[ -r "$LIB_DIR/modules/ssh_accounts.sh" ]] || { echo "SSH account module is missing. Re-run the installer."; exit 1; }

# shellcheck source=/dev/null
source "$LIB_DIR/core.sh"
# shellcheck source=/dev/null
source "$LIB_DIR/modules/ssh_accounts.sh"

while true; do
  clear 2>/dev/null || true
  clvps_banner
  echo "1) Create SSH account"
  echo "2) Delete SSH account"
  echo "3) Renew SSH account"
  echo "4) List SSH accounts"
  echo "5) Server information"
  echo "6) Development status"
  echo "0) Exit"
  echo
  read -r -p "Choose: " choice
  case "$choice" in
    1) ssh_create_user; read -r -p "Press Enter to continue..." _ ;;
    2) ssh_delete_user; read -r -p "Press Enter to continue..." _ ;;
    3) ssh_renew_user; read -r -p "Press Enter to continue..." _ ;;
    4) ssh_list_users; read -r -p "Press Enter to continue..." _ ;;
    5) clvps_server_info; read -r -p "Press Enter to continue..." _ ;;
    6) clvps_status; read -r -p "Press Enter to continue..." _ ;;
    0) exit 0 ;;
    *) echo "Invalid choice."; sleep 1 ;;
  esac
done
