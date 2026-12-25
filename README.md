# Startracker – vom OG Star Tracker V2 zur Panoramakamera

Für lange Belichtungen am Nachthimmel muss die Kamera der scheinbaren
Bewegung der Sterne folgen. Dafür nutze ich die 3D-gedruckte Mechanik des
[OG Star Tracker V2](https://www.printables.com/model/348574-og-star-tracker-v2)
von [OG Star Tech](https://github.com/OG-star-tech/OG-star-tracker-).
Hier entwickle ich meine eigene Steuerung für Motor und Kamera. Langfristig
möchte ich mit demselben Aufbau auch mehrzeilige Panoramen aufnehmen.

## Was heute funktioniert

- **Einachsige Nachführung.** Ein Arduino Nano steuert den Schrittmotor über
  einen TMC2209. Start, Stopp und Geschwindigkeit lassen sich vom Handy
  über die [Websteuerung auf dem Raspberry Pi](websteuerung/) bedienen.
  Die genaue Übersetzung am montierten Tracker muss ich noch überprüfen.
- **Kamerasteuerung.** Über die Weboberfläche kann ich die Livevorschau
  ansehen, Fotoserien starten und verschiedene Kombinationen aus ISO und
  Belichtungszeit testen.

## In Arbeit – automatische Polausrichtung

Damit die Nachführung stimmt, muss die Drehachse des Trackers parallel zur
Erdachse stehen. Dafür soll der Tracker selbst messen, wie weit er noch
vom Himmelspol abweicht.

Der [Prototyp für die Dreipunktmessung](polausrichtung/) kann drei Aufnahmen
mit zwei Motorfahrten dazwischen automatisch anstoßen. Der Pi gleicht die
Sternfelder mit einem lokalen Katalog ab und berechnet aus den Bildrichtungen,
Aufnahmezeiten und dem Standort die nötige Korrektur in Höhe und Azimut.
**Die Montierung verstelle ich bisher von Hand.**

Als Nächstes will ich die komplette Folge mit Motor und Kamera unter freiem
Himmel testen und die berechneten Korrekturen mit einer unabhängigen
Referenz vergleichen. Danach möchte ich beim Verstellen direkt im Livebild
sehen, in welche Richtung und wie weit ich noch korrigieren muss.

## Ausblick – zweite Achse und Panoramen

1. **Mechanik weiterentwickeln.** Mit Claude möchte ich die Halterung für
   eine zweite motorisierte Achse als 3D-Modell entwerfen. Am Probedruck
   will ich prüfen, wie weit sich die Kamera mit Objektiv schwenken und
   neigen lässt, ohne am Aufbau anzustoßen.
2. **Beide Achsen ansteuern.** Für ein Panorama soll die Kamera eine Position
   anfahren, ausschwingen und erst dann auslösen. Am Ende einer Reihe soll
   die zweite Achse die Kamera für die nächste Bildreihe neigen.
3. **Panoramaserien planen.** In der Weboberfläche möchte ich Bildbereich,
   Brennweite, Sensorgröße und gewünschte Überlappung angeben. Daraus soll
   der Pi die Aufnahmepositionen berechnen und das Raster automatisch abfahren.

Die zweite Achse und der Panoramamodus sind geplant. Der aktuelle Aufbau
hat eine motorisierte Achse.

## Roadmap

### Polar alignment

- **Calibrate the rotation axis.** Fit a mathematical model of the axis to
  the camera orientations measured during the [three-point test](polausrichtung/).
  Repeat the test to quantify how consistently it estimates the axis.
- **Automate polar alignment.** Process images to detect stars, match them
  against the local catalogue and calculate altitude and azimuth corrections.
  Validate the corrections outdoors before automating the physical adjustments.
  For now, the mount is adjusted by hand.

### Mechanics and motion

- **Develop the OG Star Tracker V2 further.** Measure the actual gear ratio
  and tracking error on the assembled tracker to guide mechanical changes.
- **Design parametric CAD models.** Create my own adjustable models for
  motor mounts and camera brackets and publish 3D-printable parts with
  assembly notes.
- **Add a second motorised axis.** Calibrate its travel and coordinate both
  motors so the camera can move between rows of a panorama.

### Capture and control

- **Automate panoramas.** Calculate the spacing between shots from the lens
  field of view and desired overlap. Move, allow vibrations to settle and
  trigger the shutter at each position for single-row and multi-row captures.
- **Extend the [smartphone interface](websteuerung/).** Guide the user
  through alignment, preview the panorama grid and show capture progress
  with controls to pause and resume a sequence.

## Hardware und Testaufbau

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
- [Sternfelder](beispiele/sternfelder/) zeigt fünf verkleinerte JPEG-Vorschauen ohne EXIF-Daten.

RAW-Dateien, Standortdaten und Pi-Importe mit lokalen FITS-Indizes bleiben unter
`data/` auf dem jeweiligen Rechner. Für die Auswertung mit Originaldaten
müssen diese separat bereitgestellt werden. Die Vorschauen ersetzen keine RAW-Dateien.
