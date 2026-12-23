#!/usr/bin/env bash
# Gesundheits-Check für den Medienserver (M720q). Schickt eine E-Mail, wenn etwas nicht stimmt.
# Prüft: SSD und USB-Platte (SMART, Temperatur), Platte eingehängt, Speicherplatz, Prozessor-Temperatur,
# automatische Updates, Container (Jellyfin, AdGuard, Abgleich) und ob AdGuard hier Anfragen beantwortet.
#
# Verwendung:  sudo ./check.sh          # prüfen, bei Problemen Mail (täglich per cron)
#              sudo ./check.sh test     # Test-Mail
#              sudo ./check.sh zeigen   # nur anzeigen
#
# Einstellungen in check.env – dieselbe Datei wie auf dem NUC (heimserver/check.env) funktioniert.
set -uo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen."; exit 1; }
[[ -f check.env ]] || { echo "check.env fehlt – vom NUC kopieren (siehe README)."; exit 1; }
set -a; source check.env; set +a

mode=${1:-mail}
problems=(); infos=()
problem() { problems+=("$1"); }
info()    { infos+=("$1"); }

send_mail() {  # $1 = Betreff, $2 = Text
  local msg; msg=$(mktemp)
  {
    echo "From: Medienserver <$MAIL_FROM>"
    echo "To: $MAIL_TO"
    echo "Subject: =?UTF-8?B?$(printf '%s' "$1" | base64 -w0)?="
    echo "Date: $(LC_ALL=C date -R)"
    echo "MIME-Version: 1.0"
    echo "Content-Type: text/plain; charset=UTF-8"
    echo "Content-Transfer-Encoding: 8bit"
    echo
    printf '%s\n' "$2"
  } > "$msg"
  curl -sS --ssl-reqd --url "$SMTP_URL" --mail-from "$MAIL_FROM" --mail-rcpt "$MAIL_TO" \
       --upload-file "$msg" -K - <<<"user = \"$SMTP_USER:$SMTP_PASS\""
  local rc=$?; rm -f "$msg"; return $rc
}

if [[ $mode == test ]]; then
  send_mail "Medienserver: Test-Mail" "Der E-Mail-Versand von check.sh funktioniert." \
    && echo "Test-Mail an $MAIL_TO gesendet." || { echo "Versand fehlgeschlagen – SMTP-Daten in check.env prüfen."; exit 1; }
  exit 0
fi

# --- 1. Datenträger (SMART) – SSD und USB-Platte ----------------------------------
if command -v smartctl >/dev/null 2>&1; then
  while read -r dev _ type _; do
    [[ -n "$dev" && "$dev" != \#* ]] || continue
    # -n standby: eine ruhende USB-Platte nicht nur für den Check aufwecken
    out=$(smartctl -n standby -H -A -d "$type" "$dev" 2>&1); rc=$?
    if (( rc == 2 )) && grep -qi standby <<<"$out"; then info "$dev: ruht gerade (nicht geweckt)"; continue; fi
    ident=$(smartctl -i -d "$type" "$dev" 2>/dev/null)
    model=$(awk -F: '/Model Number|Device Model|Product:/ {gsub(/^ +/,"",$2); print $2; exit}' <<<"$ident")
    rpm=$(awk -F: '/Rotation Rate/ {gsub(/^ +/,"",$2); print $2; exit}' <<<"$ident")
    if [[ -n "$rpm" && "$rpm" != *Solid* ]]; then kind="Festplatte"; tmax=${HDD_TEMP_WARN:-55}; else kind="SSD"; tmax=${SSD_TEMP_WARN:-70}; fi
    name="$dev${model:+ ($model)}"
    before=${#problems[@]}
    if (( rc & 8 )) || (( rc & 16 )) || grep -qiE 'result: FAILED|FAILING_NOW' <<<"$out"; then
      problem "$kind $name meldet einen drohenden Ausfall!"
    fi
    realloc=$(awk '$2 ~ /^(Reallocated_Sector_Ct|Reallocated_Event_Count)$/ {s+=$10} END {print s+0}' <<<"$out")
    pending=$(awk '$2 ~ /^(Current_Pending_Sector|Offline_Uncorrectable)$/ {s+=$10} END {print s+0}' <<<"$out")
    used=$(awk -F: '/Percentage Used/ {gsub(/[ %]/,"",$2); print $2}' <<<"$out")
    temp=$(awk '$2 ~ /^(Temperature_Celsius|Airflow_Temperature_Cel)$/ {print $10+0; exit} /^Temperature:/ {print $2+0; exit}' <<<"$out")
    [[ -n "$temp" ]] && (( temp >= tmax )) && problem "$kind $name ist $temp °C warm (Grenze $tmax °C) – Belüftung prüfen."
    (( realloc > 0 )) && problem "$kind $name: $realloc ersetzte Sektoren – Zustand beobachten."
    (( pending > 0 )) && problem "$kind $name: $pending nicht lesbare Sektoren."
    [[ -n "$used" ]] && (( used >= 80 )) && problem "$kind $name: zu $used % abgenutzt."
    detail=""; [[ -n "$temp" ]] && (( temp > 0 )) && detail=", $temp °C"
    (( ${#problems[@]} == before )) && info "$kind $name: ok$detail"
  done < <(smartctl --scan-open)
fi

# --- 2. USB-Platte eingehängt, Speicherplatz --------------------------------------
medien=/mnt/medien
[[ -f jellyfin/.env ]] && medien=$(set -a; source jellyfin/.env; echo "${MEDIEN_DIR:-/mnt/medien}")
findmnt -rn "$medien" >/dev/null || problem "USB-Platte ist nicht eingehängt ($medien) – Kabel/Netzteil prüfen, dann: sudo mount $medien"
for p in / "$medien"; do
  findmnt -rn "$p" >/dev/null || continue
  pct=$(df -P "$p" | awk 'NR==2 {sub("%","",$5); print $5}')
  if (( pct >= ${DISK_WARN_PERCENT:-85} )); then problem "Speicher $p ist zu $pct % voll."; else info "Speicher $p: $pct % belegt"; fi
done

# --- 3. Prozessor-Temperatur ------------------------------------------------------
for h in /sys/class/hwmon/hwmon*; do
  [[ $(cat "$h/name" 2>/dev/null) == coretemp ]] || continue
  t=$(( $(cat "$h/temp1_input" 2>/dev/null || echo 0) / 1000 ))
  if (( t >= ${CPU_TEMP_WARN:-85} )); then problem "Prozessor ist $t °C warm – Lüftung/Staub prüfen."; else info "Prozessor: $t °C"; fi
  break
done

# --- 4. Automatische Updates ------------------------------------------------------
if [[ -f /var/lib/medienserver/update-ok ]]; then
  d=$(( ($(date +%s) - $(cat /var/lib/medienserver/update-ok)) / 86400 ))
  if (( d > ${UPDATE_MAX_AGE_DAYS:-10} )); then problem "Automatische Updates seit $d Tagen nicht erfolgreich – Log: /var/log/medienserver-update.log"
  else info "Updates: zuletzt vor $d Tagen erfolgreich"; fi
else
  info "Updates: noch kein automatischer Lauf (donnerstags 5:30)"
fi

# --- 5. Container -----------------------------------------------------------------
containers=()
[[ -f jellyfin/.env ]] && containers+=(jellyfin)
[[ -f ../heimserver/adguard/.env ]] && containers+=(adguard)
[[ -f adguard-sync/.env ]] && containers+=(adguard-sync)
before=${#problems[@]}
for c in "${containers[@]}"; do
  state=$(docker inspect -f '{{.State.Status}}' "$c" 2>/dev/null) || { problem "Container $c existiert nicht."; continue; }
  [[ $state == running ]] || problem "Container $c: $state"
done
(( ${#containers[@]} && ${#problems[@]} == before )) && info "Container: alle ${#containers[@]} laufen"

# --- 6. AdGuard (Ersatz-DNS) beantwortet Anfragen und filtert ---------------------
if [[ -f ../heimserver/adguard/.env ]]; then
  ip=$(set -a; source ../heimserver/adguard/.env; echo "$ADGUARD_IP")
  normal=$(dig +short +time=3 +tries=1 @"$ip" "${ADGUARD_CONTROL_DOMAIN:-www.wikipedia.org}" A 2>/dev/null | tail -n1)
  ad=$(dig +short +time=3 +tries=1 @"$ip" "${ADGUARD_TEST_DOMAIN:-googleads.g.doubleclick.net}" A 2>/dev/null | tail -n1)
  if [[ -z "$normal" ]]; then problem "AdGuard auf diesem Gerät beantwortet keine Anfragen."
  elif [[ -n "$ad" && "$ad" != 0.0.0.0 ]]; then problem "AdGuard auf diesem Gerät filtert nicht (Abgleich vom NUC prüfen: docker logs adguard-sync)."
  else info "AdGuard (Ersatz): antwortet und filtert"; fi
  if [[ -f adguard-sync/.env ]] && docker logs --since 1h adguard-sync 2>&1 | grep -qE '\bERROR\b|"level":"error"|level=error'; then
    problem "AdGuard-Abgleich vom NUC meldet Fehler – docker logs adguard-sync"
  fi
fi

# --- Bericht -----------------------------------------------------------------------
report=""
if (( ${#problems[@]} )); then
  report+="PROBLEME:"$'\n'; for p in "${problems[@]}"; do report+="  ✗ $p"$'\n'; done; report+=$'\n'
fi
report+="In Ordnung:"$'\n'; for i in "${infos[@]}"; do report+="  ✓ $i"$'\n'; done
report+=$'\n'"Geprüft am $(date '+%d.%m.%Y %H:%M') auf $(hostname)."

if [[ $mode == zeigen ]]; then echo "$report"
elif (( ${#problems[@]} )); then send_mail "Medienserver: ${#problems[@]} Problem(e)" "$report"
elif [[ -n "${OK_MAIL_WEEKDAY:-}" && $(date +%u) == "$OK_MAIL_WEEKDAY" ]]; then send_mail "Medienserver: alles in Ordnung" "$report"
fi
(( ${#problems[@]} == 0 ))
