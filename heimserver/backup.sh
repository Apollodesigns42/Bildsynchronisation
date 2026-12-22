#!/usr/bin/env bash
# Verschlüsseltes, versioniertes Backup von Fotos (Immich), Cloud (OpenCloud), Dokumenten
# (Paperless-ngx) und Rezepten (Mealie) mit restic,
# standardmäßig auf die Hetzner Storage Box. Als root ausführen.
#
# Verwendung:  sudo ./backup.sh init     # einmalig: Passwort erzeugen, Repository anlegen
#              sudo ./backup.sh          # Backup ausführen (z.B. nächtlich per cron)
#              sudo ./backup.sh status   # vorhandene Backup-Stände anzeigen
#
# Einstellungen in backup.env (Vorlage: backup.env.example).
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen."; exit 1; }
command -v restic >/dev/null 2>&1 || { echo "restic fehlt: sudo apt install restic"; exit 1; }
[[ -f backup.env ]] || { echo "backup.env fehlt – backup.env.example kopieren und anpassen."; exit 1; }

set -a; source backup.env; set +a
limit=(); [[ -z "${BWLIMIT:-}" ]] || limit=(--limit-upload "$BWLIMIT")

# restic backup mit bis zu drei Versuchen: Bricht die Verbindung zur Storage Box ab
# ("Connection reset by peer"), wird nach zwei Minuten neu verbunden und weitergemacht.
# Bereits hochgeladene Teile werden dabei nicht noch einmal übertragen.
sichern() {
  local versuch
  for versuch in 1 2 3; do
    restic backup "${limit[@]}" "$@" && return 0
    (( versuch < 3 )) || break
    echo "-- Versuch $versuch fehlgeschlagen, neuer Versuch in 2 Minuten"
    sleep 120
    restic unlock || true
  done
  return 1
}

case ${1:-run} in
  init)
    if [[ ! -s $RESTIC_PASSWORD_FILE ]]; then
      # Ohne Pipe, sonst bricht "set -o pipefail" ab, wenn head die Pipe schließt
      pw=$(LC_ALL=C tr -dc 'A-Za-z0-9' < <(head -c 2000 /dev/urandom))
      (umask 077; printf '%s' "${pw:0:40}" > "$RESTIC_PASSWORD_FILE")
      echo "Backup-Passwort erzeugt: $(cat "$RESTIC_PASSWORD_FILE")"
      echo "→ JETZT im Passwortmanager speichern. Ohne dieses Passwort lässt sich nichts wiederherstellen."
    fi
    restic init
    exit 0 ;;
  status)
    restic snapshots
    exit 0 ;;
  run) ;;
  *) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac

# Nie zwei Läufe gleichzeitig: Dauert ein Backup nach großen Datenmengen länger als
# bis zur nächsten Nacht, wird der neue Lauf übersprungen statt am Repository zu scheitern.
exec 9>/run/heimserver-backup.lock
if ! flock -n 9; then
  echo "== $(date '+%F %T') Vorheriges Backup läuft noch – dieser Lauf wird übersprungen."
  exit 0
fi

echo "== $(date '+%F %T') Backup startet"

# Sperren abgebrochener Läufe entfernen (z.B. nach Neustart oder Verbindungsabbruch).
# restic entfernt dabei nur verwaiste Sperren, nie die eines laufenden Backups.
restic unlock

# --- Fotos (Immich) ---
set -a; source .env; set +a
UPLOAD_LOCATION=$(realpath "$UPLOAD_LOCATION")
dump="$UPLOAD_LOCATION/backups/manual-$(date +%Y%m%d-%H%M%S).sql.gz"
mkdir -p "$UPLOAD_LOCATION/backups"
docker exec immich_postgres pg_dumpall --clean --if-exists --username="$DB_USERNAME" | gzip > "$dump"
ls -1t "$UPLOAD_LOCATION"/backups/manual-*.sql.gz 2>/dev/null | tail -n +4 | xargs -r rm --

# Vorschaubilder und umgewandelte Videos erzeugt Immich bei Bedarf neu.
sichern --tag immich \
  --exclude "$UPLOAD_LOCATION/thumbs" --exclude "$UPLOAD_LOCATION/encoded-video" \
  "$UPLOAD_LOCATION"

# --- Cloud (OpenCloud), falls eingerichtet ---
if [[ -f cloud/.env ]]; then
  (
    cd cloud
    set -a; source .env; set +a
    dirs=("$(realpath "$OC_CONFIG_DIR")" "$(realpath "$OC_DATA_DIR")")
    # 1. Vorab bei laufendem OpenCloud: lädt den Großteil neuer Dateien hoch, auch wenn
    #    das Stunden dauert (z.B. nach dem Hochladen vieler Fotos).
    #    Dateien, die währenddessen verschwinden (z.B. halbfertige Uploads), sind hier egal:
    #    restic meldet dann "incomplete metadata" – kein neuer Versuch, Schritt 2 sichert sauber.
    restic backup "${limit[@]}" --tag opencloud-vorab \
      --exclude "$(realpath "$OC_DATA_DIR")/storage/users/uploads" "${dirs[@]}" || true
    # 2. Für ein stimmiges Backup OpenCloud anhalten. Dank Vorab-Lauf ist nur noch der
    #    Rest seit Schritt 1 zu übertragen – meist wenige Minuten statt stundenlanger Pause.
    trap 'docker start opencloud >/dev/null' EXIT
    docker stop opencloud >/dev/null
    sichern --tag opencloud "${dirs[@]}"
    docker start opencloud >/dev/null
    trap - EXIT
    # Der Vorab-Stand wird nicht gebraucht, die Daten stecken im stimmigen Stand.
    restic forget --tag opencloud-vorab --keep-last 1 >/dev/null || true
  )
fi

# --- Dokumente (Paperless-ngx), falls eingerichtet ---
if [[ -f dokumente/.env ]]; then
  (
    cd dokumente
    set -a; source .env; set +a
    docker exec paperless_db pg_dump -U paperless paperless | gzip > "$PAPERLESS_DATA_DIR/datenbank.sql.gz"
    sichern --tag paperless "$(realpath "$PAPERLESS_DATA_DIR")" "$(realpath "$PAPERLESS_MEDIA_DIR")"
  )
fi

# --- Rezepte (Mealie), falls eingerichtet ---
if [[ -f rezepte/.env ]]; then
  (
    cd rezepte
    set -a; source .env; set +a
    # SQLite-Datenbank: für ein stimmiges Backup Mealie kurz anhalten (wenige Sekunden)
    trap 'docker start mealie >/dev/null' EXIT
    docker stop mealie >/dev/null
    sichern --tag mealie "$(realpath "$MEALIE_DATA_DIR")"
  )
fi

# --- Passwortmanager (Vaultwarden), falls eingerichtet ---
if [[ -f passwoerter/.env ]]; then
  (
    cd passwoerter
    set -a; source .env; set +a
    # SQLite-Datenbank: für ein stimmiges Backup kurz anhalten (wenige Sekunden)
    trap 'docker start vaultwarden >/dev/null' EXIT
    docker stop vaultwarden >/dev/null
    sichern --tag vaultwarden "$(realpath "$VAULTWARDEN_DATA_DIR")"
  )
fi

# --- Smart Home (Home Assistant), falls eingerichtet ---
if [[ -f smarthome/.env ]]; then
  (
    # Datenbank mit dem Verlauf: für ein stimmiges Backup kurz anhalten (ca. 1 Minute)
    trap 'docker start homeassistant >/dev/null' EXIT
    docker stop homeassistant >/dev/null
    sichern --tag homeassistant "$(realpath smarthome/config)"
  )
fi

# --- Music Assistant, falls eingerichtet – nur die Einstellungen (Sprachmodelle lädt der Dienst neu) ---
if [[ -f sprache/.env ]]; then
  (
    cd sprache
    set -a; source .env; set +a
    if [[ -d "$SPRACHE_DATA_DIR/music-assistant" ]]; then
      sichern --tag music-assistant "$(realpath "$SPRACHE_DATA_DIR/music-assistant")"
    fi
  )
fi

# --- Startseite (Homepage), falls eingerichtet – nur die Einstellungen ---
if [[ -f startseite/.env ]]; then
  sichern --tag homepage "$(realpath startseite/config)"
fi

# --- Container-Verwaltung (Portainer), falls eingerichtet – nur die Einstellungen ---
if [[ -f verwaltung/.env ]]; then
  sichern --tag portainer "$(realpath verwaltung/data)"
fi

# --- Werbeblocker (AdGuard Home), falls eingerichtet – nur die Einstellungen ---
if [[ -f adguard/.env ]]; then
  sichern --tag adguard "$(realpath adguard/conf)"
fi

# --- Alte Stände aufräumen (sonntags, das Aufräumen dauert etwas) ---
if [[ $(date +%u) == 7 ]]; then
  restic forget --prune --group-by tags \
    --keep-daily "${KEEP_DAILY:-7}" --keep-weekly "${KEEP_WEEKLY:-4}" --keep-monthly "${KEEP_MONTHLY:-12}"
  restic check
fi

# Zeitstempel für check.sh: Das letzte Backup lief vollständig durch.
mkdir -p /var/lib/heimserver && date +%s > /var/lib/heimserver/backup-ok

echo "== $(date '+%F %T') Backup fertig"
