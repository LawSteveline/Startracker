"""Estimate the calibrated tracker axis from one new plate-solved image."""
import argparse, html, json, math
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np
from astropy.coordinates import EarthLocation
from astropy.time import Time
from astropy import units as u
from auswertung import OpenCVStarDetector, solve_field, camera_basis, axis_correction

def followup(model_path,image_path,time_utc=None):
    model_path=Path(model_path); image_path=Path(image_path)
    model=json.loads(model_path.read_text(encoding='utf-8')); assumption=model['annahmen']; site=EarthLocation.from_geodetic(assumption['laenge']*u.deg,assumption['breite']*u.deg)
    if time_utc:
        value=datetime.fromisoformat(time_utc.replace('Z','+00:00'))
        if value.tzinfo is None: raise ValueError('UTC-Zeit mit Z oder Zeitzone angeben')
        instant=Time(value.astimezone(timezone.utc),scale='utc'); time_note='vom Benutzer angegeben'
    else:
        meta_path=image_path.with_name(image_path.name[:2]+'_daten.json')
        meta=json.loads(meta_path.read_text(encoding='utf-8'))
        ms=meta.get('handy_referenz',{}).get('zeit_utc_ms')
        if not ms: raise ValueError('Keine Handy-Zeitreferenz: --zeit als UTC mit Z angeben')
        instant=Time(datetime.fromtimestamp(ms/1000,timezone.utc)); time_note='Handyzeit beim Auslöseauftrag; näherungsweise'
    print('Sterne und Orientierung werden ausgewertet …',flush=True)
    d=OpenCVStarDetector().detect(image_path); solved=solve_field(d,Path(__file__).parent/'indizes')
    basis=camera_basis(solved.wcs,d.width,d.height,instant,site)
    camera_axis=np.asarray(model['kameramodell']['achsenvektor_im_kamerabild'],dtype=float)
    correction=axis_correction(basis@camera_axis,assumption['breite'])
    out=image_path.parent/'auswertung_nachkontrolle'; out.mkdir(exist_ok=True)
    lut=np.array([round((v/255)**0.4*255) for v in range(256)],dtype=np.uint8)
    image=cv2.LUT(d.image,lut); scale=min(1500/d.width,1000/d.height,1)
    image=cv2.resize(image,(round(d.width*scale),round(d.height*scale)))
    for x,y in d.xy: cv2.circle(image,(round(x*scale),round(y*scale)),5,(0,100,255),1,cv2.LINE_AA)
    cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,90])[1].tofile(str(out/'sterne.jpg'))
    data={'bild':image_path.name,'zeit_utc':instant.isot+'Z','zeitquelle':time_note,'standort':{'breite':assumption['breite'],'laenge':assumption['laenge']},'korrektur':correction,'referenzmodell':str(model_path),'warnung':'Unabhängig nicht validiert; Kamera-zu-Tracker-Achse muss seit Kalibrierung fest geblieben sein.'}
    (out/'ergebnis.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    h=correction['alt_korrektur']; az=correction['az_korrektur']
    page=f'''<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Startracker – Nachkontrolle</title><style>body{{font:16px/1.5 system-ui;background:#0b1524;color:#ebf3fc;max-width:980px;margin:auto;padding:20px}}.box{{background:#17283c;border:1px solid #36506b;border-radius:16px;padding:20px;margin:18px 0}}.warn{{background:#47391d}}.number{{font-size:28px;color:#8ce5c5}}img{{width:100%;border-radius:8px}}</style><h1>Nachkontrolle aus einem Bild</h1><div class="box warn">Vorläufig: Die Kamera muss seit der Drei-Bilder-Messung fest mit der Trackerachse verbunden geblieben sein. Zeit und Standort müssen stimmen; die Lösung ist noch nicht unabhängig validiert.</div><div class="box"><p>Bild: {html.escape(image_path.name)} · {html.escape(instant.isot)} UTC</p><p>Trackerachse: Höhe {correction['alt']:.2f}°, Azimut {correction['az']:.2f}°</p><p>Höhe <span class="number">{'↑' if h>0 else '↓'} {abs(h):.2f}°</span> · Azimut <span class="number">{'←' if az<0 else '→'} {abs(az):.2f}° {'West' if az<0 else 'Ost'}</span></p><p>Gesamtabweichung: {correction['gesamtfehler']:.2f}°. Die Pfeile sind geografisch, keine Drehrichtungen für Stellschrauben.</p></div><div class="box"><h2>Erkannte Sternkandidaten</h2><img src="sterne.jpg" alt="Sternkandidaten"></div></html>'''
    (out/'nachkontrolle.html').write_text(page,encoding='utf-8')
    print('Nachkontrolle:',out/'nachkontrolle.html',flush=True)
    return data

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('modell'); p.add_argument('bild'); p.add_argument('--zeit',help='UTC, z. B. 2026-12-15T22:07:35Z; sonst Handyzeit aus Gruppen-JSON')
    args=p.parse_args(); followup(args.modell,args.bild,args.zeit)
