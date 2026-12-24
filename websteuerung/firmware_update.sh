#!/bin/sh
set -eu
pid=$(systemctl show -p MainPID --value startracker.service)
if [ "$pid" -le 1 ]; then echo 'Webdienst nicht bereit'; exit 1; fi
kill -USR1 "$pid"
trap 'kill -USR2 "$pid" 2>/dev/null || true' EXIT
sleep 2
if fuser /dev/ttyUSB0 >/dev/null 2>&1; then echo 'Serielle Schnittstelle noch belegt'; exit 1; fi
backup="/home/david/startracker/firmware-vor-winkelfahrt-$(date +%Y%m%d-%H%M%S).hex"
avrdude -c arduino -p m328p -P /dev/ttyUSB0 -b 115200 -U "flash:r:$backup:i"
avrdude -c arduino -p m328p -P /dev/ttyUSB0 -b 115200 -D -U flash:w:/home/david/startracker/steuerung_auto.hex:i
echo "Bisherige Firmware gesichert: $backup"
