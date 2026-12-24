# Dreipunkt-Polausrichtung – PC-Prototyp

## Raspberry Pi / Website

Der Pi besitzt eine getrennte Umgebung `~/startracker/astro-env` und die
Auswertung samt Katalogen unter `~/startracker/astro`. Die Website wertet nach
einer abgeschlossenen Drei-Bilder-Automatik die Gruppe im Hintergrund aus,
sofern ein Standort gespeichert ist. Alternativ lässt sich eine bestehende
Gruppe auswählen. Die Umrechnung nach Höhe/Azimut erfolgt jeweils mit dem
gespeicherten Zeitpunkt und berücksichtigt damit die Erdrotation zwischen
Aufnahmen und Fahrten. Die aufgezeichnete Handyzeit bezieht sich auf den
Auslöseauftrag, nicht exakt auf die Belichtungsmitte; die Genauigkeit muss im
Praxistest überprüft werden. Auf dem Pi 3 dauerte ein CR2-Sternabgleich rund
24–36 Sekunden, ein verkleinertes Bild etwa 19 Sekunden.

Die Einzelbild-Nachkontrolle ist nur bei unveränderter Verbindung von Kamera
und Trackerachse sowie gleichem Standort gültig. Eine Live-Korrektur im
Videobild und automatische zweiachsige Zielanfahrt sind nicht implementiert.
Andromeda und Orion werden nur anhand ihres Abstands zur letzten gelösten
Bildmitte angezeigt; die zweite Achse ist manuell.

Mit `Import-vom-Pi.bat` werden die Aufnahmegruppen erneut in einen neuen,
zeitgestempelten Ordner unter `data` kopiert. Der Pi muss dazu über das
Netzwerk erreichbar sein. Während einer laufenden Aufnahme nicht importieren,
damit keine unvollständigen Dateien übernommen werden.

Start unter Windows: `Starten.bat`. Wähle drei CR2-Bilder in chronologischer
Reihenfolge, die bei unveränderter Montierung an drei Drehstellungen der
Trackerachse aufgenommen wurden. Trage Standort und Aufnahmezeiten ein und
prüfe insbesondere, ob die Uhr der Kamera stimmt. EXIF-Zeiten sind ohne
Zeitzone; der angegebene UTC-Versatz muss zur Kamera und zum Aufnahmedatum
passen. Bei langen Belichtungen entsteht ein zusätzlicher Zeitfehler, da hier
der Aufnahmebeginn verwendet wird.

„Sterne in Bild 1 anzeigen“ zeigt die gefundenen Kandidaten. „Drei Bilder
auswerten“ führt einen lokalen Astrometry.net-Katalogabgleich aus und gibt
RA/Deklination der Bildmitten und die berechnete Höhen- und Azimutkorrektur
aus. Positiver Azimut bedeutet Drehung Richtung Osten. Die angezeigten Werte
sind noch nicht anhand echter Tracker-Aufnahmen und einer unabhängigen
Referenz validiert und dürfen nicht als bestätigte Ausrichtung gelten.
Mit „Bild 1 am Himmel finden“ lässt sich ein einzelnes Bild testen; das
Beispiel `data/5DM46621.CR2` wird, sofern vorhanden, vorausgewählt.

„Bericht zur Gruppe“ erstellt einen HTML-Bericht mit Sternkandidaten,
Katalogabgleich, Drehungen und geschätzter Achsenkorrektur. Die Gruppen-JSONs
müssen neben den drei CR2-Dateien liegen. Wenn der Standort nicht in den
Metadaten enthalten ist, muss der eingegebene Standort für die Aufnahmen
überprüft werden. Die Zeitreferenz ist der Auslöseauftrag, nicht der exakt
gemessene Belichtungsbeginn. Der Bericht zeigt deshalb ergänzend eine
Sensitivitätsrechnung für beispielhafte Zeitfehler.

„Einzelbild nachkontrollieren“ verwendet ein neues Bild als Bild 1 und
anschließend die `auswertung/ergebnis.json` als Kalibriermodell. Die Kamera
muss seit der Kalibrierung fest mit der Trackerachse verbunden geblieben sein;
auch der Standort muss gleich bleiben. Eine neue zeitlich korrekt erfasste
Aufnahme ist nötig. Eine Drehung um die Trackerachse selbst ist möglich. Der
Test mit dem dritten Referenzbild prüft die mathematische Rückrechnung, aber
bestätigt die Genauigkeit bei einer realen Verstellung noch nicht.

Die Pi-Webseite bietet eine Test-Aufnahmegruppe mit drei einzelnen CR2-Fotos
und JSON-Metadaten unter `~/startracker/kalibrierungen/<Gruppen-ID>/`. Die
geplanten Abstände und die Brennweite sind Eingaben, keine Messwerte. Die
automatische Folge mit zwei Schrittfahrten berechnet Impulse aus der auf der
Webseite gespeicherten Mikroschritt-Einstellung, 400 Vollschritten pro
Motorumdrehung und der Tracker-Übersetzung. 1/32 wurde für den aktuellen
0,9°-Motor bestätigt; die bisher angenommene Übersetzung 101,25:1 muss für
den montierten Tracker überprüft werden. Der Arduino zählt ausgegebene Impulse;
die Achsposition wird nicht gemessen. Die Firmware startet gestoppt und
hält bei Ausfall der Pi–Arduino-Verbindung an; bei Verlust der Handyverbindung
läuft die Folge weiter. Die vollständige Folge ist noch nicht mit
Motor und Kamera getestet. Die Handyzeit wird als Referenz zum Zeitpunkt des Auslösebefehls notiert;
sie ist keine bestätigte exakte Belichtungszeit. Nach einem Neustart bleibt der
Ordner erhalten, die aktuelle Gruppe muss aber neu angelegt werden.

Die Kamera muss sich zwischen den Bildern tatsächlich um die Trackerachse
drehen, ohne die Montierung in Höhe oder Azimut zu verstellen. Mit zu kleiner
Bewegung, wenig Sternen, starkem Weitwinkel-Verzug, falscher Zeit oder falschem
Standort sind die Ergebnisse unzuverlässig. Das PC-Programm steuert keinen
Motor und erfasst keine Bilder. Das Pi-Programm besitzt noch keine an der
Trackerachse überprüfte Winkelfahrt oder Endschalterfunktion.

Die OpenCV-Implementierung `OpenCVStarDetector.detect` liefert Positionen,
Helligkeiten und Bildgröße an `solve_stars`; diese Schnittstelle kann später
durch eine HALCON-Sternerkennung ersetzt werden. Die drei gelösten
Bildrichtungen werden jeweils zum Aufnahmezeitpunkt in das lokale
Horizontsystem umgerechnet. Daraus wird die gemeinsame Rotationsachse
bestimmt und mit dem Himmelspol am Standort verglichen.

Die heruntergeladenen lokalen Indexdateien 4111–4117 und 4119 decken nur einen Teil der
möglichen Bildfelder ab. Weitere passende Dateien sind von
https://data.astrometry.net/4100/ erhältlich. Auf Windows wird bei einem
Projektpfad mit Umlauten eine Kopie der Indexdateien im temporären Verzeichnis
abgelegt, da der native Solver solche Pfade nicht zuverlässig öffnen kann.
Die Weitwinkeldateien 4118 und 4218 ließen sich mit der getesteten Windows-
Version des Solvers nicht laden und sind deshalb nicht enthalten.

Pakete: OpenCV, NumPy, rawpy, Pillow, Astropy und astrometry-net-engine. Die
`.venv` und Indizes sind nicht Teil des Git-Repositories. Auf dem aktuellen PC
wurde die Umgebung bereits eingerichtet. Für eine neue Installation unter
Windows: `python -m venv .venv` im Projektordner und anschließend
`.venv\Scripts\python -m pip install -r polausrichtung\requirements.txt`.
