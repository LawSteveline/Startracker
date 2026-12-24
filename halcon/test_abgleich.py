"""Integrationstest mit drei Fotos sowie zwei bewusst falschen Eingaben."""
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from astropy.coordinates import SkyCoord
from astropy import units as u

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / 'data/pi-import-20261218-171844/kalibrierungen/1797372338944676632'
TEMP = Path(os.environ['TEMP']) / 'startracker_halcon'
HRUN = Path(os.environ['HALCONROOT']) / 'bin/x64-win64/hrun.exe'


def prepare(image='01__X1B1065.CR2', ra=83.1, dec=-6.5):
    subprocess.run([sys.executable, str(HERE / 'vorbereiten.py'), '--bild', str(DATA / image),
                    '--ra', str(ra), '--dec', str(dec)], check=True)


def solve():
    subprocess.run([str(HRUN), '-b', '-P', str(HERE / 'katalog_abgleich.hdev')],
                   check=True, timeout=120)
    lines = (TEMP / 'ergebnis.tup').read_text(encoding='ascii').splitlines()[1:]
    return [float(line.split()[1]) for line in lines]


def write_random(name, values):
    (TEMP / name).write_text('0' + str(len(values)) + '\n' +
                             ''.join('2 ' + format(float(v), '.17g') + '\n' for v in values),
                             encoding='ascii')


if not (HERE / 'katalog_abgleich.hdev').is_file():
    raise SystemExit('HDevelop-Programm fehlt; bitte zuerst hdev_erzeugen.py ausführen.')
try:
    for image, ra, dec, ref_ra, ref_dec in [
        ('01__X1B1065.CR2', 83.1, -6.5, 83.09438, -6.46838),
        ('02__X1B1066.CR2', 78.4, -6.2, 78.35410, -6.22775),
        ('03__X1B1067.CR2', 73.6, -6.0, 73.57693, -5.98265),
    ]:
        prepare(image, ra, dec)
        result = solve()
        assert result[0] == 1 and result[1] >= 20, (image, result)
        estimated = SkyCoord(ra=result[6]*u.deg, dec=result[7]*u.deg)
        reference = SkyCoord(ra=ref_ra*u.deg, dec=ref_dec*u.deg)
        difference = estimated.separation(reference).arcsec
        assert difference < 108, (image, difference)
        print(f'{image}: {int(result[1])} Treffer, RMS {result[2]:.2f} px, '
              f'Abstand zur bisherigen Referenz {difference:.1f} Bogensekunden', flush=True)

    prepare(ra=180, dec=20)
    assert solve()[0] == 0, 'Falsches Himmelsgebiet nicht zurückgewiesen'
    print('OK: falsches Himmelsgebiet zurückgewiesen', flush=True)

    prepare()
    rng = np.random.default_rng(20261219)
    write_random('bild_x.tup', rng.uniform(0, 5760, 30))
    write_random('bild_y.tup', rng.uniform(0, 3840, 30))
    assert solve()[0] == 0, 'Zufällige Bildpunkte nicht zurückgewiesen'
    print('OK: zufällige Bildpunkte zurückgewiesen', flush=True)
finally:
    # Das erste Beispiel bleibt für den Start in HDevelop vorbereitet.
    prepare()
