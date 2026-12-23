#!/usr/bin/env bash
# Grundeinrichtung des Medienservers (Lenovo M720q) nach der Ubuntu-Server-Installation.
#  - Pakete (Docker, smartmontools, Samba, Intel-Grafiktreiber für Quick Sync)
#  - SSH nur mit Schlüssel (sobald einer hinterlegt ist), Journal auf 14 Tage begrenzt
#  - cron: automatische Updates donnerstags 5:30, täglicher Check 8:10
# Danach: platte-einrichten.sh, jellyfin/install.sh, AdGuard, adguard-sync/install.sh (siehe README).
#
# Verwendung:  sudo ./einrichten.sh
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen."; exit 1; }
user=${SUDO_USER:-}
[[ -n "$user" && "$user" != root ]] || { echo "Bitte als normaler Benutzer mit sudo starten (nicht als root anmelden)."; exit 1; }
dir=$(pwd)

echo "== Pakete"
export DEBIAN_FRONTEND=noninteractive
apt-get -q update
apt-get -q -y full-upgrade
# intel-media-va-driver-non-free: Quick Sync für Jellyfin; vainfo zum Prüfen
apt-get -q -y install curl git parted bind9-dnsutils smartmontools samba vainfo intel-media-va-driver-non-free

if ! command -v docker >/dev/null 2>&1; then
  echo "== Docker"
  curl -fsSL https://get.docker.com | sh
fi
usermod -aG docker "$user"

echo "== Journal auf 14 Tage begrenzen"
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nMaxRetentionSec=14day\nMaxFileSec=1day\n' > /etc/systemd/journald.conf.d/aufbewahrung.conf
systemctl restart systemd-journald

echo "== SSH"
keys="$(getent passwd "$user" | cut -d: -f6)/.ssh/authorized_keys"
if [[ -s "$keys" ]]; then
  printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/00-haerten.conf
  sshd -t && systemctl reload ssh
  echo "SSH: nur noch mit Schlüssel."
else
  echo "Noch kein SSH-Schlüssel für $user hinterlegt – Passwort-Anmeldung bleibt vorerst an."
  echo "Am PC (PowerShell):  type \$env:USERPROFILE\\.ssh\\id_ed25519.pub | ssh $user@<IP> \"mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys\""
  echo "Danach dieses Skript erneut starten."
fi

echo "== Automatische Updates und täglicher Check (cron)"
tmp=$(mktemp)
crontab -l 2>/dev/null | grep -v 'medienserver/auto-update.sh\|medienserver/check.sh' > "$tmp" || true
# Donnerstag statt Mittwoch (NUC): nie starten beide AdGuards gleichzeitig neu
echo "30 5 * * 4 $dir/auto-update.sh >> /var/log/medienserver-update.log 2>&1" >> "$tmp"
echo "10 8 * * * $dir/check.sh >> /var/log/medienserver-check.log 2>&1" >> "$tmp"
crontab "$tmp"; rm -f "$tmp"

echo
echo "Grundeinrichtung fertig. Bitte einmal ab- und wieder anmelden (wegen der Docker-Gruppe)."
echo "Weiter mit:  sudo ./platte-einrichten.sh"
