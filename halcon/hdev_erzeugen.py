"""Erzeugt das HDevelop-XML aus dem kommentierten Quelltext für diesen PC."""
import os
import re
import xml.etree.ElementTree as ET
import argparse
from pathlib import Path

parser = argparse.ArgumentParser(description='HDevelop-Datei aus dem Quelltext erzeugen.')
parser.add_argument('--force', action='store_true', help='Vorhandene abweichende HDevelop-Datei überschreiben')
args = parser.parse_args()
here = Path(__file__).resolve().parent
temp = (Path(os.environ['TEMP']) / 'startracker_halcon').as_posix() + '/'
if "'" in temp:
    raise ValueError('TEMP-Pfad mit einfachem Anführungszeichen wird nicht unterstützt')
source = (here / 'katalog_abgleich.txt').read_text(encoding='utf-8')
source, changed = re.subn(r"(?m)^DataDir := '.*'$", lambda _: "DataDir := '" + temp + "'", source, count=1)
if changed != 1:
    raise ValueError('DataDir-Zeile nicht gefunden')
root = ET.Element('hdevelop', file_version='1.2', halcon_version='26.11.0.0')
procedure = ET.SubElement(root, 'procedure', name='main')
ET.SubElement(procedure, 'interface')
body = ET.SubElement(procedure, 'body')
for line in source.splitlines():
    if line.strip():
        ET.SubElement(body, 'c' if line.lstrip().startswith('*') else 'l').text = line.strip()
ET.SubElement(procedure, 'docu', id='main')
ET.indent(root)
target = here / 'katalog_abgleich.hdev'
data = ET.tostring(root, encoding='UTF-8', xml_declaration=True)
existing = target.read_bytes().replace(b'\r\n', b'\n') if target.exists() else None
if existing is not None and existing != data and not args.force:
    raise SystemExit('HDevelop-Datei enthält abweichende Änderungen. Nicht überschrieben. '
                     'Bitte zuerst sichern; danach bei Bedarf --force verwenden.')
if existing != data:
    target.write_bytes(data)
print('HDevelop-Programm erzeugt; Datenpfad:', temp)
