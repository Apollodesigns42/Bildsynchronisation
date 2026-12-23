#!/usr/bin/env bash
# Formatiert die externe USB-Platte (z.B. WD Elements 20 TB) und hängt sie dauerhaft unter /mnt/medien ein.
# ACHTUNG: Alle Daten auf der gewählten Platte werden gelöscht. Nur für eine neue/leere Platte verwenden.
#
# Verwendung:  sudo ./platte-einrichten.sh
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen."; exit 1; }
user=${SUDO_USER:-root}
mnt=/mnt/medien

if findmnt -rn "$mnt" >/dev/null; then
  echo "$mnt ist bereits eingehängt:"; df -h "$mnt"; exit 0
fi

echo "Angeschlossene USB-Platten:"
lsblk -d -o NAME,SIZE,MODEL,SERIAL,TRAN | awk 'NR == 1 || $NF == "usb"'
mapfile -t usb < <(lsblk -dn -o NAME,TRAN | awk '$2 == "usb" {print $1}')
(( ${#usb[@]} )) || { echo "Keine USB-Platte gefunden. Ist sie eingesteckt und eingeschaltet?"; exit 1; }
default=${usb[0]}
read -rp "Welche Platte soll formatiert werden? [$default]: " disk
disk=${disk:-$default}; disk=${disk#/dev/}
[[ " ${usb[*]} " == *" $disk "* ]] || { echo "$disk ist keine USB-Platte – abgebrochen."; exit 1; }
dev=/dev/$disk

echo
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT "$dev"
echo
echo "ALLE DATEN AUF $dev ($(lsblk -dn -o SIZE,MODEL "$dev")) WERDEN GELÖSCHT."
read -rp "Zum Fortfahren JA eingeben: " ok
[[ "$ok" == JA ]] || { echo "Abgebrochen."; exit 1; }

# Falls Ubuntu die Platte (z.B. mit NTFS ab Werk) automatisch eingehängt hat
for p in $(lsblk -ln -o NAME "$dev" | tail -n +2); do umount "/dev/$p" 2>/dev/null || true; done
wipefs -a "$dev"
parted -s "$dev" mklabel gpt mkpart medien ext4 0% 100%
udevadm settle; sleep 2
part=$(lsblk -ln -o NAME,TYPE "$dev" | awk '$2 == "part" {print "/dev/" $1; exit}')
# -m 0: keine 5 % für root reservieren (bei 20 TB wären das 1 TB), -T largefile: wenige große Dateien
mkfs.ext4 -F -m 0 -T largefile -L medien "$part"

uuid=$(blkid -s UUID -o value "$part")
mkdir -p "$mnt"
sed -i "\|[[:space:]]$mnt[[:space:]]|d" /etc/fstab
# nofail: Der M720q startet auch ohne angeschlossene Platte
echo "UUID=$uuid  $mnt  ext4  defaults,noatime,nofail,x-systemd.device-timeout=30s  0  2" >> /etc/fstab
systemctl daemon-reload
mount "$mnt"
mkdir -p "$mnt"/{Filme,Serien,Musik}
chown -R "$user:$user" "$mnt"

echo
df -h "$mnt"
echo "Fertig. Ordner: $mnt/Filme, $mnt/Serien, $mnt/Musik"
echo "Weiter mit:  sudo ./freigabe-einrichten.sh   (Zugriff vom Windows-PC)"
