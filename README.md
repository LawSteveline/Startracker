# Startracker – Testaufbau

Arduino Nano ATmega328P mit CNC Shield V4 (HW-702), TMC2209 und X-Achse.
Auf diesem Aufbau wurden X-STEP an D5, X-DIR an D2 und ENABLE an D8
erfolgreich getestet. Der ursprüngliche Motor wurde mit 0,9° pro Vollschritt
angegeben. Die Schrittweite des zweiten Testmotors ist noch nicht bestätigt.

## Beobachtungen zu den drei Jumpern unter dem X-Treiber

„Oben“, „Mitte“ und „unten“ bezeichnen die Positionen, wie sie beim Test
vom Nutzer betrachtet wurden; eine Zuordnung zu den Treiberpins ist nicht
abschließend verifiziert. Die Ergebnisse sind Beobachtungen dieses konkreten
Aufbaus und keine allgemeingültige Jumpertabelle.

| Oben | Mitte | Unten | Beobachtung |
| --- | --- | --- | --- |
| aus | aus | aus | Bei 6.400 Impulsen etwa eine Motorumdrehung; bei 0,9°/Schritt entsprechend 1/16. |
| aus | aus | aus | Beim zweiten Motor bei 12.800 Impulsen zwei Umdrehungen; bei 0,9°/Schritt entsprechend 1/16. |
| aus | ein | aus | Bei 6.400 Impulsen etwa eine Viertelumdrehung; bei 0,9°/Schritt entsprechend 1/64. |
| ein | ein | ein | Zuvor wurden bei 6.400 Impulsen etwa 16 Umdrehungen berichtet; Ergebnis widerspricht den üblichen TMC2209-Standalone-Einstellungen und ist ungeklärt. |
| ein | aus | ein | Beim zweiten Motor wurden bei 12.800 Impulsen etwa acht Umdrehungen berichtet. |
| ein | aus | aus | Beim zweiten Motor wurden bei 12.800 Impulsen mehrere Umdrehungen berichtet; Anzahl noch zu bestätigen. |
| aus | aus | ein | Beim zweiten Motor wurde bei 12.800 Impulsen etwa eine Viertelumdrehung berichtet. |
| ein | ein | aus | Beim zweiten Motor wurden bei 12.800 Impulsen etwa 16 Umdrehungen berichtet. |
| aus | ein | ein | Beim zweiten Motor genau eine Umdrehung bei 12.800 Impulsen; bei 0,9°/Schritt entsprechend 1/32. |

Die Stromversorgung des Shields und USB müssen vor dem Umstecken von Jumpern
oder Motoren getrennt werden. Die Mikroschritt-Einstellung muss zum Programm
passen; vor einer Nachführung daher die Jumperstellung und die Schrittweite
des jeweiligen Motors überprüfen.

## Arduino-Programme

Das auf dem angeschlossenen Nano für die Websteuerung verwendete Programm ist
`websteuerung/steuerung.ino.cpp`. Es startet mit deaktiviertem Treiber und
stoppt bei fehlendem Kontakt zur Oberfläche. Die Websteuerung verwendet zwei
Testgeschwindigkeiten. Der langsame Lauf beruht auf den unten beschriebenen
Annahmen; die tatsächliche Tracker-Übersetzung ist noch nicht bestätigt.

`src/main.cpp` ist ein separates, älteres PlatformIO-Testprogramm und nicht
die derzeit eingesetzte Firmware. Achtung: Bei dessen Übertragung gilt:

Nach Einschalten oder Reset beginnt nach fünf Sekunden automatisch die
siderische Nachführung für 1/32-Mikroschritte. Voraussetzungen sind ein
0,9°-Motor und die Übersetzung 101,25:1. Auf diesem Aufbau: oberer Jumper
frei, mittlerer und unterer gesteckt. Das Programm hat keine Endschalterfunktion.

## Raspberry Pi und Kamera

Die Websteuerung liegt in `websteuerung/server.py`, die schnellere Fotoserie
läuft separat in `websteuerung/fast_series.py`. Die Firmware spricht mit dem Pi
über USB-Seriell; auf dem Testgerät ist der FTDI-Anschluss anhand seiner
Seriennummer im Server fest eingestellt. Motor und Kamera lassen sich über
Port 8080 bedienen. Die Fotoserie verwendet feste Belichtungszeiten und ein
einzelnes Dateiformat (RAW oder JPEG). Die Originaldateien bleiben auf der
Kamerakarte; CR2-Dateien und eingebettete JPEG-Ansichten können zusätzlich
auf den Pi kopiert werden.

Der Pi benötigt Python 3, pyserial, gphoto2, die Python-Bindings für gphoto2
und ExifTool. Auf dem Testgerät liegen die beiden letztgenannten Pakete
benutzerspezifisch unter `~/startracker/pythonlibs` bzw. `~/startracker/exiftool`;
die entsprechenden Pfade sind im Programm eingetragen. `startracker.service`
beschreibt den Systemdienst. `hotspot.sh` ist ein ursprüngliches Hilfsskript;
der anschließend eingerichtete Hotspot wurde separat angepasst.

Die Oberfläche bietet keine eigene Anmeldung und ist für Geräte im LAN und
Hotspot erreichbar. WLAN-Zugangsdaten, SSH-Schlüssel, heruntergeladene Fotos
und erzeugte Firmware-Dateien gehören nicht ins Repository.
