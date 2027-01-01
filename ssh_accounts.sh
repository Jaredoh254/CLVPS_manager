#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh

ssh_db_ready() {
  mkdir -p "$(dirname "$CLVPS_DB")"
  touch "$CLVPS_DB"
  chmod 0600 "$CLVPS_DB"
}

ssh_set_db_expiry() {
  local user="$1" expiry="$2" tmp
  ssh_db_ready
  tmp="$(mktemp "${CLVPS_DB}.XXXXXX")"
  awk -F '\t' -v OFS='\t' -v u="$user" -v e="$expiry" '
    $1 == u { $2=e; found=1 }
    { print }
    END { if (!found) print u,e,"ssh" }
  ' "$CLVPS_DB" > "$tmp"
  chmod 0600 "$tmp"
  mv "$tmp" "$CLVPS_DB"
}

ssh_create() {
  clvps_root || return
  read -r -p "Username: " u
  clvps_valid_user "$u" || { echo "Invalid username (3-32 chars; letters/numbers/._-)."; return; }
  id "$u" &>/dev/null && { echo "User already exists."; return; }
  printf "Password (8 characters minimum): "
  clvps_read_password
  p="$REPLY"
  clvps_password_valid "$p" || { unset p; echo "Use at least 8 characters."; return; }
  read -r -p "Validity in days [30]: " days; days=${days:-30}
  [[ "$days" =~ ^[0-9]{1,4}$ ]] && (( days > 0 && days <= 3650 )) || { unset p; echo "Invalid days."; return; }

  expiry="$(date -d "+$days days" +%F)" || { unset p; echo "Could not calculate expiry."; return; }
  if ! useradd -m -s /bin/bash "$u"; then
    unset p
    echo "Could not create system user."
    return 1
  fi
  if ! printf '%s:%s\n' "$u" "$p" | chpasswd; then
    userdel -r "$u" >/dev/null 2>&1 || true
    unset p
    echo "Could not set password; user creation rolled back."
    return 1
  fi
  unset p
  if ! chage -E "$expiry" "$u"; then
    userdel -r "$u" >/dev/null 2>&1 || true
    echo "Could not set account expiry; user creation rolled back."
    return 1
  fi
  ssh_set_db_expiry "$u" "$expiry"
  echo "Created SSH account: $u (expires $expiry)."
}

ssh_delete() {
  clvps_root || return
  read -r -p "Username to delete: " u
  clvps_valid_user "$u" || { echo "Invalid username."; return; }
  [[ "$u" == root ]] && { echo "Refusing to delete root."; return; }
  id "$u" &>/dev/null || { echo "No such system user."; return; }
  userdel -r "$u" || { echo "Could not delete system user."; return 1; }
  ssh_db_ready
  local tmp
  tmp="$(mktemp "${CLVPS_DB}.XXXXXX")"
  awk -F '\t' -v u="$u" '$1 != u' "$CLVPS_DB" > "$tmp"
  chmod 0600 "$tmp"
  mv "$tmp" "$CLVPS_DB"
  echo "Deleted $u."
}

ssh_renew() {
  clvps_root || return
  read -r -p "Username: " u
  clvps_valid_user "$u" || { echo "Invalid username."; return; }
  id "$u" &>/dev/null || { echo "No such system user."; return; }
  [[ "$u" == root ]] && { echo "Refusing to modify root expiry."; return; }
  read -r -p "Add how many days? [30]: " days; days=${days:-30}
  [[ "$days" =~ ^[0-9]{1,4}$ ]] && (( days > 0 && days <= 3650 )) || { echo "Invalid days."; return; }

  local current base expiry
  current="$(chage -l -i "$u" 2>/dev/null | awk -F: 'tolower($1) ~ /account expires/ {gsub(/^[[:space:]]+/, "", $2); print $2; exit}')"
  if [[ -n "$current" && "$current" != "never" ]]; then
    base="$(date -d "$current" +%F 2>/dev/null)" || base="$(date +%F)"
    [[ "$(date -d "$base" +%s)" -lt "$(date +%s)" ]] && base="$(date +%F)"
  else
    base="$(date +%F)"
  fi
  expiry="$(date -d "$base +$days days" +%F)" || { echo "Could not calculate expiry."; return; }

  chage -E "$expiry" "$u" || { echo "Could not update system account expiry."; return 1; }
  ssh_set_db_expiry "$u" "$expiry"
  echo "Renewed $u until $expiry (added $days days to the later of today or its current expiry)."
}

ssh_list() {
  clvps_root || return
  ssh_db_ready
  printf '%-22s %-15s %-12s\n' USER EXPIRES STATUS
  while IFS=$'\t' read -r u exp kind; do
    [[ -n "${u:-}" ]] || continue
    id "$u" &>/dev/null || continue
    status="$(passwd -S "$u" 2>/dev/null | awk '{print $2}')"
    if [[ "$exp" != "never" && -n "$exp" ]] && [[ "$(date -d "$exp" +%s 2>/dev/null || echo 0)" -lt "$(date +%s)" ]]; then
      status="EXPIRED"
    fi
    printf '%-22s %-15s %-12s\n' "$u" "${exp:-unknown}" "${status:-unknown}"
  done < "$CLVPS_DB"
}
