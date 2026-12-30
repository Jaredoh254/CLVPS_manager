#!/usr/bin/env bash

ssh_valid_username() {
  [[ "${1:-}" =~ ^[a-z_][a-z0-9_-]{1,31}$ ]]
}

ssh_create_user() {
  clvps_require_root || return
  local u p exp
  read -r -p "Username: " u
  ssh_valid_username "$u" || { echo "Invalid username."; return; }
  id "$u" >/dev/null 2>&1 && { echo "That username already exists."; return; }
  read -r -s -p "Password (minimum 12 characters): " p; echo
  (( ${#p} >= 12 )) || { unset p; echo "Password too short."; return; }
  read -r -p "Expiry date (YYYY-MM-DD): " exp
  date -d "$exp" '+%F' >/dev/null 2>&1 || { unset p; echo "Invalid date."; return; }
  if [[ "$(date -d "$exp" +%s)" -le "$(date +%s)" ]]; then
    unset p; echo "Expiry must be in the future."; return
  fi
  useradd -m -s /bin/bash -e "$exp" "$u"
  if ! printf '%s:%s\n' "$u" "$p" | chpasswd; then
    userdel -r "$u" >/dev/null 2>&1 || true
    unset p
    echo "Password setup failed; account creation rolled back."
    return 1
  fi
  unset p
  echo "SSH account created: $u"
  echo "OpenSSH port is unchanged. This development build does not configure Dropbear."
}

ssh_delete_user() {
  clvps_require_root || return
  local u
  read -r -p "Username to delete: " u
  ssh_valid_username "$u" || { echo "Invalid username."; return; }
  id "$u" >/dev/null 2>&1 || { echo "User not found."; return; }
  case "$u" in root|daemon|bin|sys|sync|games|man|lp|mail|news|uucp|proxy|www-data|backup|list|irc|_*) echo "Refusing to delete a system account."; return ;; esac
  read -r -p "This removes $u and its home directory. Type DELETE to confirm: " confirm
  [[ "$confirm" == DELETE ]] || { echo "Cancelled."; return; }
  userdel -r "$u"
  echo "Deleted $u."
}

ssh_renew_user() {
  clvps_require_root || return
  local u exp
  read -r -p "Username: " u
  ssh_valid_username "$u" || { echo "Invalid username."; return; }
  id "$u" >/dev/null 2>&1 || { echo "User not found."; return; }
  read -r -p "New expiry date (YYYY-MM-DD): " exp
  date -d "$exp" '+%F' >/dev/null 2>&1 || { echo "Invalid date."; return; }
  [[ "$(date -d "$exp" +%s)" -gt "$(date +%s)" ]] || { echo "Expiry must be in the future."; return; }
  chage -E "$exp" "$u"
  echo "Expiry updated for $u."
}

ssh_list_users() {
  printf '%-22s %-18s\n' "USERNAME" "ACCOUNT EXPIRES"
  while IFS=: read -r u _ uid _ _ _ _; do
    (( uid >= 1000 && uid < 60000 )) || continue
    [[ "$u" == nobody ]] && continue
    expiry="$(chage -l "$u" 2>/dev/null | awk -F': ' '/Account expires/{print $2}')"
    printf '%-22s %-18s\n' "$u" "${expiry:-unknown}"
  done </etc/passwd
}
