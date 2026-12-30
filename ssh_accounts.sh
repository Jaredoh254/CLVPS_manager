#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
ssh_create() {
  clvps_root || return
  read -r -p "Username: " u
  clvps_valid_user "$u" || { echo "Invalid username (3-32 chars; letters/numbers/._-)."; return; }
  id "$u" &>/dev/null && { echo "User already exists."; return; }
  read -r -s -p "Password: " p; echo
  [[ ${#p} -ge 10 ]] || { echo "Use at least 10 characters."; return; }
  read -r -p "Validity in days [30]: " days; days=${days:-30}
  [[ "$days" =~ ^[0-9]{1,4}$ ]] && (( days > 0 && days <= 3650 )) || { echo "Invalid days."; return; }
  useradd -m -s /bin/bash "$u"
  printf '%s:%s\n' "$u" "$p" | chpasswd
  chage -E "$(date -d "+$days days" +%F)" "$u"
  unset p
  printf '%s\t%s\t%s\n' "$u" "$(date -d "+$days days" +%F)" "ssh" >> "$CLVPS_DB"
  chmod 0600 "$CLVPS_DB"
  echo "Created SSH account: $u (expires in $days days)."
}
ssh_delete() {
  clvps_root || return
  read -r -p "Username to delete: " u
  clvps_valid_user "$u" || { echo "Invalid username."; return; }
  id "$u" &>/dev/null || { echo "No such system user."; return; }
  [[ "$u" == root ]] && { echo "Refusing to delete root."; return; }
  userdel -r "$u"
  awk -F '\t' -v u="$u" '$1 != u' "$CLVPS_DB" > "$CLVPS_DB.tmp" && mv "$CLVPS_DB.tmp" "$CLVPS_DB"
  echo "Deleted $u."
}
ssh_renew() {
  clvps_root || return
  read -r -p "Username: " u
  id "$u" &>/dev/null || { echo "No such system user."; return; }
  read -r -p "Add how many days? [30]: " days; days=${days:-30}
  [[ "$days" =~ ^[0-9]{1,4}$ ]] && (( days > 0 && days <= 3650 )) || { echo "Invalid days."; return; }
  chage -E "$(date -d "+$days days" +%F)" "$u"
  echo "Expiry updated to $(date -d "+$days days" +%F)."
}
ssh_list() {
  printf '%-22s %-15s %-10s\n' USER EXPIRES STATUS
  while IFS=$'\t' read -r u exp kind; do
    [[ -n "${u:-}" ]] || continue
    status="$(passwd -S "$u" 2>/dev/null | awk '{print $2}' || echo unknown)"
    printf '%-22s %-15s %-10s\n' "$u" "$exp" "$status"
  done < "$CLVPS_DB"
}
