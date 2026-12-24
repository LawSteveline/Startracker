#!/bin/sh
# Private local CA for the tracker's own HTTPS service. Never share ca.key.
set -eu
umask 077
base="$HOME/startracker/tls"
mkdir -p "$base"
if [ -e "$base/ca.key" ] || [ -e "$base/ca.crt" ]; then
  echo 'Zertifikat existiert bereits; keine bestehenden Schl?ssel ?berschrieben.'
  exit 1
fi
openssl req -x509 -newkey rsa:3072 -nodes -days 3650 -sha256 -subj '/CN=Startracker lokale CA' -keyout "$base/ca.key" -out "$base/ca.crt" -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign'
openssl req -new -newkey rsa:2048 -nodes -sha256 -subj '/CN=startracker.local' -keyout "$base/server.key" -out "$base/server.csr"
printf '%s\n' 'basicConstraints=critical,CA:FALSE' 'keyUsage=critical,digitalSignature,keyEncipherment' 'extendedKeyUsage=serverAuth' 'subjectAltName=DNS:startracker.local,IP:10.42.0.1,IP:192.168.2.237' > "$base/server.ext"
openssl x509 -req -in "$base/server.csr" -CA "$base/ca.crt" -CAkey "$base/ca.key" -CAcreateserial -out "$base/server.crt" -days 397 -sha256 -extfile "$base/server.ext"
openssl x509 -in "$base/ca.crt" -outform DER -out "$base/startracker-ca.cer"
openssl x509 -in "$base/ca.crt" -noout -fingerprint -sha256
