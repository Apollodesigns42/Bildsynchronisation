#!/usr/bin/env bash
# Einrichtung von Jellyfin auf dem Medienserver (nach einrichten.sh und platte-einrichten.sh).
set -euo pipefail
cd "$(dirname "$0")"

docker compose version >/dev/null 2>&1 || { echo "Docker fehlt – zuerst sudo ../einrichten.sh, dann neu anmelden."; exit 1; }
[[ -e /dev/dri/renderD128 ]] || { echo "Keine Grafikeinheit (/dev/dri/renderD128) gefunden – im BIOS die interne Grafik aktivieren."; exit 1; }

if [[ ! -f .env ]]; then
  render=$(getent group render | cut -d: -f3)
  [[ -n "$render" ]] || { echo "Gruppe „render“ fehlt."; exit 1; }
  sed -e "s|^JELLYFIN_UID=.*|JELLYFIN_UID=$(id -u)|" -e "s|^JELLYFIN_GID=.*|JELLYFIN_GID=$(id -g)|" \
      -e "s|^RENDER_GID=.*|RENDER_GID=${render}|" .env.example > .env
  echo ".env angelegt."
else
  echo ".env existiert bereits – wird unverändert verwendet."
fi
set -a; source .env; set +a
findmnt -rn "$MEDIEN_DIR" >/dev/null || echo "Hinweis: $MEDIEN_DIR ist nicht eingehängt – Jellyfin sieht dann keine Filme."

echo "== Quick Sync prüfen"
if vainfo --display drm --device /dev/dri/renderD128 2>/dev/null | grep -q 'VAProfileHEVCMain'; then
  echo "Quick Sync verfügbar (H.264 und HEVC)."
else
  echo "Hinweis: vainfo meldet kein HEVC – Treiber prüfen: sudo apt install intel-media-va-driver-non-free"
fi

mkdir -p config cache
docker compose pull
docker compose up -d

ip=$(hostname -I | awk '{print $1}')
echo
echo "Jellyfin läuft: http://${ip}:8096  (Einrichtung siehe README, Abschnitt Medienserver)"
