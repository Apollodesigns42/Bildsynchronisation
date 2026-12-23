#!/usr/bin/env bash
# Aktualisiert die Container des Medienservers: Jellyfin, AdGuard und den AdGuard-Abgleich (sofern eingerichtet).
set -euo pipefail
cd "$(dirname "$0")"
for dir in jellyfin ../heimserver/adguard adguard-sync; do
  if [[ -f $dir/.env ]]; then
    (cd "$dir" && docker compose pull -q && docker compose up -d)
  fi
done
docker image prune -f >/dev/null
