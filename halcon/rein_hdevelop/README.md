# Sternsuche und Katalogabgleich vollständig in HDevelop

Das aktuelle Programm ist `sternkatalog_schnell.hdev`. Beim Ausführen werden
Bildvorschau, Sternsuche, Einlesen des Katalogs, geometrischer Abgleich und
Ergebnisanzeige ausschließlich mit HALCON/HDevelop ausgeführt. Python, OpenCV,
ExifTool und der Astrometry.net-Solver werden dafür nicht aufgerufen.

## Start

1. `../Starten.bat` öffnen. Die Datei startet HDevelop mit
   `sternkatalog_schnell.hdev`; sie führt keine Python-Vorbereitung aus.
2. In HDevelop **Run/F5** drücken. Das erste vorhandene CR2-Beispiel und der
   lokale Sternindex sind in den Einstellungen oben im Programm eingetragen.
3. Grüne Kreuze zeigen die zugeordneten Sterne. `Success`, `BestCount`,
   `RefinedRms`, `RaDeg` und `DecDeg` stehen im Variablenfenster. `Success=0`
   bedeutet, dass kein Ergebnis angenommen wurde.

Nach einem vollständigen Lauf zeigen `ZeitBild`, `ZeitSternsuche`,
`ZeitKatalog`, `ZeitDreiecke`, `ZeitAbgleich` und `ZeitGesamt` im
Variablenfenster die gemessenen Sekunden. Für einen Geschwindigkeitsvergleich
das Programm durchlaufen lassen; beim schrittweisen Debuggen oder Anhalten
zählt die Wartezeit mit. Programmstart und Öffnen von HDevelop sind nicht in
`ZeitGesamt` enthalten.

Für ein anderes Foto die Werte `BildDatei`, `RA0Deg`, `DEC0Deg` und ggf.
`SuchradiusDeg` oben im HDevelop-Programm ändern. `IndexDatei` verweist auf
den mitgelieferten lokalen Index. Die eingeblendeten absoluten Pfade gelten
für diesen PC; nach einem Verschieben des Projekts müssen sie angepasst werden.
Nicht mehrere Instanzen gleichzeitig ausführen: Die JPEG-Vorschau wird unter
dem festen Namen `%TEMP%/startracker_halcon_rein_vorschau.jpg` abgelegt.

## Warum die schnelle Version schneller ist

Die Sicherung `sternkatalog_vor_tempo_20261220.hdev` enthält die alte
Einzelberechnung der Katalogdreiecke. Die schnelle Version berechnet sie in
HALCON blockweise und speichert sie beim ersten Lauf in
`%TEMP%/startracker_halcon_dreieckcache_v1.tup`. Beim nächsten Lauf werden sie
nur dann wiederverwendet, wenn die projizierten Katalogkoordinaten exakt zu
den aktuell berechneten Koordinaten passen. Andernfalls oder bei einem
unlesbaren Cache werden die Dreiecke neu berechnet. Es wird ein Cache für ein
Suchgebiet gehalten; sehr große Katalogausschnitte werden nicht gespeichert.
Die Katalogdatei wird weiterhin überprüft; der Cache ist keine vollständige
Vorabauswertung des Fotos. `CacheBenutzt = 1` zeigt die Wiederverwendung an,
`CacheMeldung` erläutert den Status.

Während des Laufs werden die automatischen HDevelop-Aktualisierungen von
Variablenfenster, Programmcursor, Zeiten und Grafik deaktiviert. Das Endbild
wird ausdrücklich angezeigt und die Aktualisierung danach wieder aktiviert;
auch bei einem abgefangenen Programmfehler wird sie wieder eingeschaltet. Bei
einem manuellen Abbruch lässt sich die Aktualisierung bei Bedarf in HDevelop
unter `Edit > Preferences > Runtime Settings` wieder einschalten. Das kann in
der grafischen Entwicklungsumgebung erheblich schneller sein; die dortige
Laufzeit wurde nicht automatisch vermessen.

Der bisherige Code bleibt unter `sternkatalog_rein.hdev` und
`sternkatalog_vor_tempo_20261220.hdev` erhalten. Für die Schule lassen sich
die Schritte in der schnellen Version weiterhin einzeln untersuchen; bei
schrittweiser Ausführung wird die Wartezeit in den Zeitvariablen mitgezählt.

## Was im Programm passiert

1. `fread_bytes` liest den Anfang der Canon-CR2. Das Programm prüft das
   TIFF-Verzeichnis und extrahiert die darin angegebene eingebettete JPEG-
   Vorschau. `read_image` lädt diese Vorschau. Die CR2 wird nicht verändert.
   **Das ist keine Entwicklung der vollen RAW-Sensordaten.** Es werden nur
   little-endian CR2 mit passender JPEG-Vorschau in den ersten 8 MiB unterstützt.
2. HALCON wandelt das Bild in Grau um, schätzt den lokalen Hintergrund mit
   `mean_image` und subtrahiert ihn. Ein Schwellwert liefert helle Regionen.
   Größe und Abmessungen filtern die Kandidaten; `area_center_gray` berechnet
   ihre helligkeitsgewichteten Mittelpunkte. Die 30 hellsten gehen weiter.
3. HDevelop liest `index-4115.fits` binär ein, findet den Katalogdatenbereich
   und dekodiert die darin gespeicherten dreidimensionalen Stern-Einheitsvektoren.
   Es prüft Dateiform und Vektorlängen, berechnet daraus RA/DEC und projiziert
   den gewählten Himmelsausschnitt auf eine Tangentialebene. Unterstützt wird
   das geprüfte lokale 4115-Format, kein allgemeiner FITS-Importer.
4. HALCON bildet Dreiecke aus Katalog- und Bildpunkten. Die Verhältnisse der
   Dreiecksseiten liefern Kandidaten unabhängig von Rotation und gleichmäßiger
   Skalierung. Katalogdreiecke werden blockweise mit Tupeloperationen statt in
   einer inneren Einzelschleife berechnet. Für jeden Kandidaten werden auch
   beide Spiegelungen geprüft.
5. Weitere Sternpaare verifizieren den Kandidaten. Mindestens acht Paare
   innerhalb von 24 Pixeln sind erforderlich; bei 20 Treffern stoppt die Suche
   frühzeitig. `vector_to_similarity` passt die Zuordnung mit allen Paaren an;
   bei einem RMS-Fehler über 20 Pixel wird das Ergebnis verworfen.
6. Die inverse Transformation und die Rückprojektion liefern RA und DEC der
   **Bildmitte**, nicht die Ausrichtung der Trackerachse.

## Stand und Grenzen

Die Suche benötigt eine **grob bekannte Himmelsregion** und ist kein blindes
All-Sky-Plate-Solving. Der erste Beispieldatensatz nutzt RA 83,1° / DEC −6,5°
als Vorinformation aus der früheren Auswertung. Das Verfahren berücksichtigt
unter anderem Linsenverzeichnung und Eigenbewegung noch nicht. Die heuristischen
Grenzen sind kein statistischer Sicherheitsnachweis; falsche Treffer sind möglich.
Ein erfolgreicher Bildabgleich ist keine validierte Polausrichtung. Die Pi-App
und die Dreipunktberechnung wurden durch dieses PC-Programm nicht umgestellt.

Auf dem vorhandenen PC mit HALCON 26.11 Student wurden drei CR2-Beispielfotos
getestet: 25, 27 und 29 zugeordnete Sterne. Ein falsches Suchgebiet und ein
Satz zufälliger Bildpunkte wurden zurückgewiesen. Gedrehte und gespiegelte
synthetische Bildpunkte wurden ebenfalls erkannt; eine künstlich abgeschnittene
CR2 wurde mit Fehlermeldung abgelehnt. Die JPEG-Vorschau der vorhandenen
5D-Mark-IV-CR2 wurde ebenfalls erfolgreich extrahiert; ein Katalogabgleich
dieser Datei wurde dabei nicht durchgeführt. Das sind begrenzte Tests und keine
unabhängige Genauigkeitsvalidierung.

## Geschwindigkeitstest

In `sternkatalog_schnell.hdev` zeigen gelbe Kreuze erkannte helle
Kandidaten und grüne Kreuze die davon erfolgreich dem Katalog zugeordneten
Sterne. Ein gelber Kandidat ist noch kein bestätigter Stern; auch Rauschen
oder andere Lichtpunkte können erfasst werden. Standardmäßig erscheinen die
500 hellsten Kandidaten (`MaxAnzeigeSterne`); für den schnellen Abgleich
werden weiterhin nur die 30 hellsten (`MaxAbgleichSterne`) verwendet. Beide
Grenzen lassen sich am Programmanfang ändern. Schwache Sterne unterhalb des
Schwellwerts werden nicht markiert. Die Anzeige erscheint bei erfolgreichem
Katalogabgleich.

Beim Vergleich auf dem vorhandenen Windows-PC benötigte Foto 1 in einem
gepufferten HALCON-Kommandozeilenlauf vor der Optimierung rund 3,05 s und
danach rund 0,26 s innerhalb des Programms. Die Katalogdreiecke benötigten
dabei rund 2,92 s bzw. 0,15 s. Programmstart und GUI-Interaktion sind darin
nicht enthalten; andere Bilder und Suchgebiete können anders lange dauern.
Für die drei Beispielfotos sowie je einen Test mit falschem Suchgebiet und mit
zufälligen Bildpunkten lieferten alte und optimierte Version bei den
ausgegebenen Treffern und Koordinaten dieselben Werte. Die bisherige
HDevelop-Datei ist als `sternkatalog_vor_tempo_20261220.hdev` gesichert.
Bei einer weiteren Messung mit der gespeicherten optimierten Version dauerte
Foto 2 etwa 1,62 s und das falsche Suchgebiet etwa 5,62 s. Diese Einzelmessungen
sind keine garantierten Laufzeiten.

Die getrennte schnelle Schulversion benötigte für Foto 1 in einem weiteren
gepufferten Kommandozeilentest rund 0,29 s beim erstmaligen Berechnen und rund
0,15 s mit vorhandenem Cache. Mit denselben drei Beispielfotos, einem falschen
Suchgebiet und zufälligen Bildpunkten wurden dieselben ausgegebenen Ergebnisse
wie in `sternkatalog_rein.hdev` erzielt. Ein beschädigter Cache und ein
geändertes Suchgebiet wurden in Tests neu berechnet. GUI- und Startzeiten sind
auch in diesen Messungen nicht enthalten.
