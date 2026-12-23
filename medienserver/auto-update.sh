#!/usr/bin/env bash
# Automatische Updates für den Medienserver – wöchentlich per cron (donnerstags), als root.
# Ubuntu-Pakete, Container, Neustart falls nötig. Der tägliche Check meldet, wenn Updates länger scheitern.
#
# Verwendung:  sudo ./auto-update.sh                # Updates einspielen, ggf. neu starten
#              sudo ./auto-update.sh ohne-neustart
set -uo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen."; exit 1; }
status=/var/lib/medienserver
mkdir -p "$status"
log() { echo "== $(date '+%F %T') $*"; }
fehler=0

log "Ubuntu-Pakete"
export DEBIAN_FRONTEND=noninteractive
apt=(apt-get -q -y -o DPkg::Lock::Timeout=600
     -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
"${apt[@]}" update || fehler=1
"${apt[@]}" full-upgrade || fehler=1
"${apt[@]}" autoremove --purge || true

log "Container"
./update.sh || fehler=1

if (( fehler == 0 )); then
  date +%s > "$status/update-ok"
  log "Updates erfolgreich."
else
  log "Mindestens ein Update ist fehlgeschlagen – siehe oben."
fi

if [[ -f /var/run/reboot-required && ${1:-} != ohne-neustart ]]; then
  log "Neustart wegen: $(tr '\n' ' ' < /var/run/reboot-required.pkgs 2>/dev/null)"
  sync
  systemctl reboot
fi
