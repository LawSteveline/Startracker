#!/bin/sh
set -eu
pw=$(python3 -c 'import secrets; print(secrets.token_hex(8))')
sudo -n nmcli device wifi hotspot ifname wlan0 con-name Startracker-Hotspot ssid Startracker password "$pw"
sudo -n nmcli connection modify Startracker-Hotspot connection.autoconnect yes
printf 'WLAN_PASSWORT=%s\n' "$pw"
nmcli -g IP4.ADDRESS device show wlan0
