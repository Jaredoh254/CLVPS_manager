#!/usr/bin/env bash
CLVPS_USERS_FILE="/var/lib/clvps/managed-users"
clvps_init_db() {
  install -d -m 0700 /var/lib/clvps
  touch "$CLVPS_USERS_FILE"
  chmod 0600 "$CLVPS_USERS_FILE"
}
clvps_create_user() {
  clvps_init_db
  read -r -p "Username: " username
  clvps_valid_username "$username" || { echo "Invalid username."; return 1; }
  id "$username" >/dev/null 2>&1 && { echo "User already exists."; return 1; }
  read -r -s -p "Password: " password; echo
  [[ -n "$password" ]] || { echo "Password cannot be empty."; return 1; }
  useradd -m -s /bin/bash "$username"
  printf '%s:%s\n' "$username" "$password" | chpasswd
  unset password
  printf '%s\n' "$username" >> "$CLVPS_USERS_FILE"
  echo "SSH account created: $username"
}
clvps_delete_user() {
  clvps_init_db
  read -r -p "Username to delete: " username
  clvps_valid_username "$username" || { echo "Invalid username."; return 1; }
  grep -Fxq "$username" "$CLVPS_USERS_FILE" || { echo "Not a CLVPS-managed user."; return 1; }
  userdel -r "$username"
  grep -Fvx "$username" "$CLVPS_USERS_FILE" > "$CLVPS_USERS_FILE.tmp" || true
  mv "$CLVPS_USERS_FILE.tmp" "$CLVPS_USERS_FILE"
  chmod 0600 "$CLVPS_USERS_FILE"
  echo "Deleted: $username"
}
clvps_renew_user() {
  clvps_init_db
  read -r -p "Username to renew/unlock: " username
  clvps_valid_username "$username" || { echo "Invalid username."; return 1; }
  grep -Fxq "$username" "$CLVPS_USERS_FILE" || { echo "Not a CLVPS-managed user."; return 1; }
  passwd -u "$username"
  chage -E -1 "$username"
  echo "Account unlocked; no expiry scheduler is implemented in this development version."
}
clvps_list_users() {
  clvps_init_db
  if [[ -s "$CLVPS_USERS_FILE" ]]; then cat "$CLVPS_USERS_FILE"; else echo "No managed accounts."; fi
}
