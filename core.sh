#!/usr/bin/env bash
CLVPS_LIB="/usr/local/lib/clvps"
CLVPS_DB="/var/lib/clvps/users.tsv"
CLVPS_CFG="/etc/clvps/config"
clvps_root() { [[ $EUID -eq 0 ]] || { echo "Please run clvps as root."; return 1; }; }
clvps_die() { echo "ERROR: $*" >&2; return 1; }
clvps_pause() { read -r -p "Press Enter to continue..." _; }
clvps_valid_user() { [[ "${1:-}" =~ ^[a-zA-Z][a-zA-Z0-9_.-]{2,31}$ ]]; }
clvps_random_hex() { openssl rand -hex "${1:-8}"; }
clvps_info() {
  echo "===== PLAN B NET / CLVPS ====="
  . /etc/os-release 2>/dev/null || true
  echo "OS: ${PRETTY_NAME:-unknown}"
  echo "Kernel: $(uname -r)"
  echo "Uptime: $(uptime -p 2>/dev/null || true)"
  echo "Disk: $(df -h / | awk 'NR==2 {print $3 " used / " $4 " free (" $5 ")"}')"
  echo "Memory: $(free -h | awk '/Mem:/ {print $3 " used / " $2 " total"}')"
  echo "Xray: $(systemctl is-active xray 2>/dev/null || echo not-installed)"
  echo "SSH: $(systemctl is-active ssh 2>/dev/null || echo unknown)"
  echo "Dropbear: $(systemctl is-active clvps-dropbear 2>/dev/null || echo not-installed)"
  echo "SSH WebSocket: $(systemctl is-active clvps-ws 2>/dev/null || echo not-installed)"
  echo "PLAN B NET IS THE DEVELOPER"
}

# Read a password without exposing its characters; display one asterisk per character.
clvps_read_password() {
  local char
  REPLY=''
  while IFS= read -r -s -n1 char; do
    [[ -z "$char" ]] && break
    case "$char" in
      $'\177'|$'\b')
        if [[ -n "$REPLY" ]]; then
          REPLY="\${REPLY%?}"
          printf '\b \b'
        fi
        ;;
      *)
        REPLY+="$char"
        printf '*'
        ;;
    esac
  done
  printf '\n'
}
clvps_password_valid() { [[ \${#1} -ge 8 ]]; }
