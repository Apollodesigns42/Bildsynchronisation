#!/usr/bin/env bash
# Abgleich der AdGuard-Einstellungen NUC → M720q einrichten.
# Vorher auf dem M720q AdGuard installieren (heimserver/adguard/install.sh) und den Einrichtungsassistenten durchlaufen.
set -euo pipefail
cd "$(dirname "$0")"
docker compose version >/dev/null 2>&1 || { echo "Docker fehlt."; exit 1; }

if [[ ! -f .env ]]; then
  own=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i <= NF; i++) if ($i == "src") print $(i + 1)}' || true)
  read -rp "Adresse des NUC [192.168.178.23]: " nuc; nuc=${nuc:-192.168.178.23}
  read -rp "AdGuard-Benutzer auf dem NUC: " ou
  read -rsp "AdGuard-Passwort auf dem NUC: " op; echo
  read -rp "AdGuard-Benutzer auf diesem M720q: " ru
  read -rsp "AdGuard-Passwort auf diesem M720q: " rp; echo
  for v in "$op" "$rp"; do [[ "$v" != *"'"* ]] || { echo "Passwörter mit ' werden nicht unterstützt."; exit 1; }; done
  umask 077
  {
    echo "ORIGIN_URL=http://${nuc}:3080"
    echo "ORIGIN_USERNAME='${ou}'"
    echo "ORIGIN_PASSWORD='${op}'"
    echo "REPLICA1_URL=http://${own}:3080"
    echo "REPLICA1_USERNAME='${ru}'"
    echo "REPLICA1_PASSWORD='${rp}'"
  } > .env
  echo ".env angelegt (nur für dich lesbar)."
fi

docker compose pull
docker compose up -d
sleep 15
echo
docker logs adguard-sync --tail 15
echo
echo "Steht oben „Sync done“ (oder ähnlich) ohne Fehler, läuft der Abgleich."
