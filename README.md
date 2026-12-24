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

Am aktuellen 0,9°-Motor wurde später erneut bestätigt, dass 12.800 Impulse
genau eine Umdrehung der Motorwelle ergeben: effektiv 1/32 Mikroschritt.
Die jeweilige Jumperstellung muss nach Umbauten erneut geprüft werden.

Die Stromversorgung des Shields und USB müssen vor dem Umstecken von Jumpern
oder Motoren getrennt werden. Die Mikroschritt-Einstellung muss zum Programm
passen; vor einer Nachführung daher die Jumperstellung und die Schrittweite
des jeweiligen Motors überprüfen.

## Arduino-Programme

Das auf dem angeschlossenen Nano für die Websteuerung verwendete Programm ist
`websteuerung/steuerung.ino.cpp`. Es startet mit deaktiviertem Treiber und
stoppt bei Ausfall der seriellen Verbindung zum Pi. Die Nachführung und
Aufnahmesequenzen laufen auch nach dem Trennen des Handys weiter; zum Stoppen
erneut verbinden und den Stoppknopf verwenden. Die Websteuerung verwendet zwei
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

## Tests und Video

Im Tab „Tests & Video“ lassen sich Kamera-ISO und feste Belichtungszeiten
laden und mehrfach auswählen. „Testreihe starten“ fotografiert jede
Kombination einmal, maximal 40 Bilder. Die Kamera muss im manuellen Modus
sein und ausschließlich RAW speichern; Blende und Nachführung werden nicht
verändert. Die Dateien bleiben auf der Kamerakarte und werden zusätzlich mit
`reihe.json` nach `~/startracker/testreihen/<ID>/` kopiert. Die JSON-Datei
enthält die eingestellten Werte, Kamerapfade und den Zeitpunkt des
Auslösebefehls; letzterer ist nicht die gemessene Belichtungsmitte. Der Stopp
wirkt nach dem aktuellen Schritt. Danach stellt das Programm die vorherigen
ISO- und Zeitwerte wieder her; eine fehlgeschlagene Wiederherstellung wird
gemeldet. Die Ergebnisse können über die Dateiliste heruntergeladen werden.

„Video starten“ speichert die vorhandene Livevorschau ohne Ton unter
`~/startracker/videos/<ID>/vorschau.avi`; das Video enthält keine
Einblendungen der Website. Es wird keine neue Kamera-Videodatei aufgenommen.
Die AVI-Datei verwendet die mittlere Bildrate; `zeiten.json` enthält die
einzelnen relativen Bildzeitpunkte. Die maximale Dauer ist zehn Minuten.
Video und Testreihe laufen auf dem Pi weiter, wenn das Handy die Seite
verlässt. Eine fortlaufende Auswertung mit Pfeilen ist noch nicht vorhanden;
der vorhandene Overlay-Modus verwendet einzelne, eingefrorene Bilder.

## Projektstruktur

- [Websteuerung](websteuerung/) umfasst den Pi-Server, die Arduino-Firmware und Tests.
- [Polausrichtung](polausrichtung/) wertet Kalibrierungsserien aus.
- [HALCON](halcon/) enthält Programme zum Sternkatalogabgleich.
- [Sternfelder](beispiele/sternfelder/) zeigt fünf verkleinerte JPEG-Vorschauen ohne EXIF-Daten.

RAW-Dateien, Standortdaten und Pi-Importe mit lokalen FITS-Indizes bleiben unter
`data/` auf dem jeweiligen Rechner. Für die Auswertung mit Originaldaten
müssen diese separat bereitgestellt werden. Die Vorschauen ersetzen keine RAW-Dateien.
