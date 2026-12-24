# Sternkatalog-Abgleich in HALCON: Schulprojekt-Prototyp

> **Aktuelle Version:** [Reines HDevelop-Programm](rein_hdevelop/README.md).
> `Starten.bat` öffnet jetzt diese Version direkt. Die folgende Beschreibung
> dokumentiert die ältere Python/OpenCV-Vorbereitung; ihre Dateien bleiben
> zur Nachvollziehbarkeit erhalten und werden vom neuen Start nicht verwendet.

Dieser Prototyp ordnet Sternpositionen aus einem Foto Sternen des lokalen
Katalogs zu. **Der geometrische Mustervergleich, die Verifikation, die
Transformation und die Rückrechnung der Bildmitte sind in HDevelop umgesetzt.**
Die Vorbereitung verwendet derzeit Python/OpenCV: Sie extrahiert die
Sternkandidaten aus der eingebetteten JPEG-Vorschau der CR2 und liest den
vorhandenen Astrometry.net-FITS-Index aus. Der Astrometry.net-Solver wird
beim HALCON-Abgleich nicht aufgerufen.

Das Programm ist ein **Prototyp mit grob bekanntem Suchgebiet**. Es ist kein
blindes All-Sky-Plate-Solving, wurde nicht am nächtlichen Aufbau validiert und
ersetzt noch nicht die bestehende Auswertung auf dem Pi. Seine Ergebnisse sind
nicht als bestätigte Polausrichtung zu verwenden. Die Student-Edition und ihre
Lizenzbedingungen gelten separat.

## Historischer Start der älteren Version

1. Für die ältere Version die Python-Vorbereitung ausdrücklich ausführen und
   anschließend `katalog_abgleich.hdev` öffnen. `Starten.bat` startet dagegen
   inzwischen das neue reine HDevelop-Programm.
2. In HDevelop das geöffnete Programm mit **Run/F5** starten. Im Grafikfenster
   werden die zugeordneten Bildsterne grün markiert.
3. Im Variablenfenster stehen `Success`, `BestCount`, `RefinedRms`, `RaDeg`
   und `DecDeg`. Die zugeordneten Bild- und Katalogindizes sind in
   `BestImageIds` und `BestCatIds`; die Katalogkoordinaten der Treffer in
   `MatchedRa` und `MatchedDec`.

Das Standard-Suchzentrum `RA 83,1° / DEC -6,5°` stammt aus der früheren
Auswertung des ersten Beispielfotos. Es ist bewusst eine **Vorinformation**;
der Test beweist keine unbekannte All-Sky-Suche. Drehrichtung, Drehwinkel und
Bildposition werden nicht vorgegeben. Ein anderer Ausschnitt braucht ein
passendes Suchzentrum; die Python-Vorbereitung kann mit Parametern aufgerufen
werden. Beispiel aus dem Ordner `EigeneProgrammierung`:

```powershell
.\Startracker\.venv\Scripts\python.exe .\Startracker\halcon\vorbereiten.py --bild .\Startracker\data\pi-import-20261218-171844\kalibrierungen\1797372338944676632\02__X1B1066.CR2 --ra 78.4 --dec=-6.2
```

Danach `katalog_abgleich.hdev` in HDevelop ausführen. `--radius` steuert den
Suchradius in Grad (Standard: 9); `--index` und `--max-sterne` sind ebenfalls
einstellbar. Die Vorbereitung legt Daten in `%TEMP%/startracker_halcon` ab;
bei jedem Lauf werden sie überschrieben. Das ältere Programm enthält einen
TEMP-Pfad in `DataDir`. Auf einem anderen Windows-Konto muss diese Zeile
angepasst werden. `hdev_erzeugen.py` überschreibt eine abweichend bearbeitete
HDevelop-Datei nur nach ausdrücklichem Aufruf mit `--force`.

## Ablauf

1. Python liest die hellsten Bildpunkte und extrahiert echte Sternpositionen
   aus dem vorhandenen `index-4115.fits`. Es wählt einen Radius um das
   vorgegebene Himmelszentrum und projiziert die Katalogpositionen auf eine
   Tangentialebene. Das vereinfachte FITS-Lesen unterstützt das geprüfte
   lokale Indexformat; es ist kein allgemeiner FITS-Katalogimport.
2. HDevelop bildet im Katalog und im Bild **Dreiecke** und vergleicht die
   beiden Verhältnisse der kürzeren Seiten zur längsten. Sie ändern sich bei
   Verschiebung, Drehung und einheitlicher Skalierung nicht.
3. Für passende Dreiecke berechnet HDevelop eine Ähnlichkeitstransformation,
   prüft beide möglichen Spiegelungen und zählt weitere Bild-Katalog-Paare.
   Jeder Katalogpunkt wird höchstens einmal gezählt. Mindestens acht Paare
   müssen innerhalb von 24 Pixeln liegen; ab 20 Treffern stoppt die Suche
   frühzeitig.
4. `vector_to_similarity` passt die Transformation mit allen gefundenen
   Paaren erneut an. Der RMS-Fehler der Zuordnung muss höchstens 20 Pixel
   betragen. Aus dem transformierten Bildmittelpunkt berechnet HDevelop RA
   und DEC. `Success = 0` bedeutet: **keinen Treffer verwenden**.

Das Verfahren ignoriert unter anderem Linsenverzeichnung und Eigenbewegung
der Sterne und sucht keine vollständigen Himmelskataloge ab. Die heuristische
Treffergrenze ist kein statistischer Sicherheitsnachweis; falsche Treffer
sind möglich. Der Pixel-RMS beschreibt die Zuordnung im Bild, nicht die
Unsicherheit der Achsausrichtung. Katalogindizes sind hier laufinterne
Zeilennummern, keine Tycho-Sternnamen.

## Bisherige Tests

Mit dem vorhandenen Tycho-2-basierten Index 4115 und drei Beispielbildern:

| Bild | Treffer | RMS | RA / DEC aus HALCON |
| --- | ---: | ---: | --- |
| 01 | 25 | 7,55 Pixel | 83,0987° / −6,46842° |
| 02 | 27 | 7,00 Pixel | 78,3486° / −6,23133° |
| 03 | 30 | 5,58 Pixel | 73,5797° / −5,98286° |

Die Werte liegen nahe den bisherigen Astrometry.net-Ergebnissen. Die groben
Suchzentren wurden aus diesen Ergebnissen abgeleitet; das ist keine unabhängige
Bestätigung des gesamten Verfahrens. Ein falsches Suchgebiet und ein Satz
zufälliger Bildpunkte wurden in je einem Test zurückgewiesen. Weitere Bilder,
Störungen, ungünstige Dreiecke und unabhängige Referenzen müssen folgen.
Beim ersten Bild wurde außerdem das Suchzentrum jeweils um etwa ein Grad in
RA und DEC verschoben: Auch dabei wurden 25 Sterne zugeordnet. Das ist nur
ein einzelner Test und keine garantierte Grenze für die Suchgenauigkeit.

Quellen: [Astrometry.net-Indexformat](https://astrometry.net/doc/build-index.html),
[HALCON vector_to_similarity](https://www.mvtec.com/doc/halcon/2611/en/vector_to_similarity.html).
