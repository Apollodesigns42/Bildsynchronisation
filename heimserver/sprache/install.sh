#!/usr/bin/env bash
# Einrichtung des lokalen Sprachassistenten (Whisper, Piper) und von Music Assistant auf dem NUC.
set -euo pipefail
cd "$(dirname "$0")"

docker compose version >/dev/null 2>&1 || { echo "Docker fehlt – zuerst heimserver/install.sh ausführen."; exit 1; }

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo ".env angelegt (Standard: Whisper small-int8, Stimme de_DE-thorsten-medium)."
else
  echo ".env existiert bereits – wird unverändert verwendet."
fi

set -a; source .env; set +a
mkdir -p "$SPRACHE_DATA_DIR"/{whisper,piper,music-assistant}

docker compose pull
docker compose up -d

ip=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
echo "Fertig. Beim ersten Start laden Whisper und Piper ihre Modelle (einige Minuten)."
echo "Fortschritt:  docker logs -f whisper   bzw.   docker logs -f piper"
echo
echo "Home Assistant: Einstellungen → Geräte & Dienste → Integration hinzufügen → „Wyoming-Protokoll“"
echo "  Whisper:  Host 127.0.0.1, Port 10300"
echo "  Piper:    Host 127.0.0.1, Port 10200"
echo "Music Assistant: http://${ip:-<IP des NUC>}:8095 – danach in Home Assistant die Integration „Music Assistant“ hinzufügen."
