#!/usr/bin/env bash
clvps_banner() {
  printf '\n====================================\n'
  printf '          PLAN B NET\n'
  printf '       IS THE DEVELOPER\n'
  printf '       POWERED BY PLAN B NET\n'
  printf '====================================\n\n'
}
clvps_valid_username() {
  [[ "${1:-}" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]
}
