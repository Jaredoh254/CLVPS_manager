#!/usr/bin/env bash
set -euo pipefail
LIB="/usr/local/lib/clvps"
[[ -r "$LIB/core.sh" && -r "$LIB/ssh_accounts.sh" ]] || {
  echo "CLVPS files not installed. Run the reviewed install.sh as root."; exit 1;
}
. "$LIB/core.sh"
. "$LIB/ssh_accounts.sh"
while true; do
  clear 2>/dev/null || true
  clvps_banner
  cat <<'MENU'
1) Create SSH account
2) Delete SSH account
3) Renew SSH account
4) List CLVPS-managed SSH accounts
5) Server information
0) Exit
MENU
  read -r -p "Choose: " choice
  case "$choice" in
    1) clvps_create_user; read -r -p "Press Enter to continue..." _ ;;
    2) clvps_delete_user; read -r -p "Press Enter to continue..." _ ;;
    3) clvps_renew_user; read -r -p "Press Enter to continue..." _ ;;
    4) clvps_list_users; read -r -p "Press Enter to continue..." _ ;;
    5) hostname; uptime; df -h /; read -r -p "Press Enter to continue..." _ ;;
    0) exit 0 ;;
    *) echo "Invalid choice."; sleep 1 ;;
  esac
done
