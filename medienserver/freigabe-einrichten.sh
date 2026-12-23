#!/usr/bin/env bash
# Netzwerkfreigabe „Medien“ für den Windows-PC (Samba), damit Filme und Serien direkt auf die Platte kopiert
# werden können. Nur im Heimnetz erreichbar (die FritzBox gibt nichts frei). Zugriff nur mit Benutzer und Passwort.
#
# Verwendung:  sudo ./freigabe-einrichten.sh
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen."; exit 1; }
user=${SUDO_USER:-}
[[ -n "$user" && "$user" != root ]] || { echo "Bitte als normaler Benutzer mit sudo starten."; exit 1; }
findmnt -rn /mnt/medien >/dev/null || { echo "/mnt/medien ist nicht eingehängt – zuerst platte-einrichten.sh."; exit 1; }

conf=/etc/samba/smb.conf
if ! grep -q '^\[Medien\]' "$conf"; then
  cat >> "$conf" <<SMB

[Medien]
   path = /mnt/medien
   valid users = $user
   read only = no
   force user = $user
   create mask = 0664
   directory mask = 0775
SMB
fi
testparm -s >/dev/null
echo "Passwort für die Freigabe festlegen (darf vom Anmelde-Passwort abweichen, im Passwortmanager ablegen):"
smbpasswd -a "$user"
systemctl restart smbd

ip=$(hostname -I | awk '{print $1}')
echo
echo "Fertig. Am Windows-PC im Explorer:  \\\\$ip\\Medien"
echo "Benutzer: $user  (bei Nachfrage ggf. als  $(hostname)\\$user)"
echo "Tipp: Rechtsklick auf „Dieser PC“ → „Netzlaufwerk verbinden“ für einen festen Laufwerksbuchstaben."
