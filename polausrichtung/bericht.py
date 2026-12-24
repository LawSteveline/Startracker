"""Erste lokale Drei-Bilder-Auswertung als HTML-Bericht; keine Kamerasteuerung."""
import argparse, html, json, math
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np
from astropy.coordinates import SkyCoord, EarthLocation, AltAz
from astropy.time import Time
from astropy import units as u
from auswertung import OpenCVStarDetector, solve_field, alignment_from_altaz, camera_basis
from zeit_sensitivitaet import sensitivity

def unit_vector(alt,az):
    a,z=np.radians([alt,az]); return np.array([np.cos(a)*np.cos(z),np.cos(a)*np.sin(z),np.sin(a)])

def report(group, latitude, longitude):
    group=Path(group).resolve(); output=group/'auswertung'; output.mkdir(exist_ok=True)
    paths=sorted(group.glob('*.CR2'))
    if len(paths)!=3: raise ValueError('Die Gruppe muss genau drei CR2-Dateien enthalten')
    site=EarthLocation.from_geodetic(longitude*u.deg,latitude*u.deg)
    index=Path(__file__).resolve().parent/'indizes'; frames=[]; positions=[]; bases=[]
    for i,path in enumerate(paths,1):
        meta=json.loads((group/(path.name[:2]+'_daten.json')).read_text(encoding='utf-8'))
        stamp=meta.get('handy_referenz',{}).get('zeit_utc_ms')
        if not stamp: raise ValueError(f'{path.name}: keine Handyzeit; Aufnahmezeit zuerst prüfen')
        instant=Time(datetime.fromtimestamp(stamp/1000,timezone.utc)); print(f'Bild {i}: Sterne und Katalogabgleich …',flush=True)
        det=OpenCVStarDetector().detect(path); result=solve_field(det,index)
        center=[(det.width+1)/2,(det.height+1)/2]; ra,dec=result.wcs.all_pix2world([center],1)[0]
        sky=SkyCoord(ra=ra*u.deg,dec=dec*u.deg,frame='icrs').transform_to(AltAz(obstime=instant,location=site,pressure=0*u.hPa))
        positions.append(unit_vector(sky.alt.deg,sky.az.deg))
        bases.append(camera_basis(result.wcs,det.width,det.height,instant,site))
        # Candidate marks are detections; the solver does not return individual identifications.
        lut=np.array([round((v/255)**0.4*255) for v in range(256)],dtype=np.uint8)
        img=cv2.LUT(det.image,lut); scale=min(1500/det.width,1000/det.height,1)
        img=cv2.resize(img,(round(det.width*scale),round(det.height*scale)))
        for x,y in det.xy: cv2.circle(img,(round(x*scale),round(y*scale)),5,(0,100,255),1,cv2.LINE_AA)
        cy,cx=img.shape[0]//2,img.shape[1]//2
        cv2.drawMarker(img,(cx,cy),(255,220,80),cv2.MARKER_CROSS,24,2)
        name=f'bild_{i}_sterne.jpg'; cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,90])[1].tofile(str(output/name))
        best=result.attempts[-1].best_match
        frames.append({'file':path.name,'time_utc':instant.isot+'Z','time_source':'Handyzeit beim Auslöseauftrag, näherungsweise', 'candidates':len(det.xy),'catalog_matches':best.nmatch if best else None,'catalog_index':best.indexid if best else None,'ra_deg':float(ra%360),'dec_deg':float(dec),'alt_deg':float(sky.alt.deg),'az_deg':float(sky.az.deg),'commanded_deg':meta.get('sollwinkel_grad'),'pulses':meta.get('motorimpulse_seit_start'),'exif':meta.get('exif',{}),'image':name})
    result=alignment_from_altaz(positions,latitude)
    alt,az=np.radians([result['alt'],result['az']]); axis=np.array([np.cos(alt)*np.cos(az),np.cos(alt)*np.sin(az),np.sin(alt)])
    def angle(p,q):
        p=p-np.dot(p,axis)*axis; q=q-np.dot(q,axis)*axis
        p=p/np.linalg.norm(p); q=q/np.linalg.norm(q)
        return math.degrees(math.atan2(float(np.dot(axis,np.cross(p,q))),float(np.dot(p,q))))
    for i,f in enumerate(frames):
        f['drehung_um_achse_grad']=0.0 if i==0 else angle(positions[0],positions[i])
        f['bildmitte_abstand_grad']=math.degrees(math.acos(float(np.clip(np.dot(positions[0],positions[i]),-1,1))))
    data={'annahmen':{'breite':latitude,'laenge':longitude,'standort_nicht_in_aufnahmen':True,'zeit':'Handy-Zeitreferenz beim Auslöseauftrag; nicht exakter Belichtungsbeginn','refraktion':'nicht berücksichtigt','winkel':'Sollwinkel aus Impulsen, keine Messung'},'bilder':frames,'achse':{k:float(v) for k,v in result.items()},'kameramodell':{'achsenvektor_im_kamerabild':(bases[-1].T@axis).tolist(),'referenz':paths[-1].name,'hinweis':'Gültig nur bei unveränderter Verbindung von Kamera und Trackerachse; vorläufig und nicht unabhängig validiert'}}
    data['zeit_sensitivitaet_plusminus_5s']=sensitivity(data)
    (output/'ergebnis.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    table=''.join(f"<tr><td>{i}</td><td>{html.escape(f['time_utc'])}</td><td>{f['ra_deg']:.3f}° / {f['dec_deg']:+.3f}°</td><td>{f['alt_deg']:.2f}° / {f['az_deg']:.2f}°</td><td>{f['commanded_deg']}°</td><td>{f['drehung_um_achse_grad']:+.2f}°</td><td>{f['catalog_matches']}</td></tr>" for i,f in enumerate(frames,1))
    cards=''.join(f"<article><h3>Bild {i}: {html.escape(f['file'])}</h3><a href='{f['image']}'><img src='{f['image']}' alt='Sternkandidaten Bild {i}'></a><p>{f['candidates']} Sternkandidaten markiert · {f['catalog_matches']} Katalogübereinstimmungen · Index {f['catalog_index']}. Das Fadenkreuz markiert die Bildmitte.</p></article>" for i,f in enumerate(frames,1))
    h=result['alt_korrektur']; z=result['az_korrektur']; e=result['gesamtfehler']; sensitivity_range=data['zeit_sensitivitaet_plusminus_5s']['alt_korrektur']
    text=f'''<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Startracker – erste Auswertung</title><style>body{{font:16px/1.5 system-ui;background:#0b1524;color:#ebf3fc;max-width:1120px;margin:auto;padding:20px}}h1{{font-size:clamp(28px,5vw,44px)}}p,small{{color:#bfd1e2}}article,.box{{background:#17283c;border:1px solid #36506b;border-radius:16px;padding:20px;margin:18px 0}}.warn{{background:#47391d;border-color:#967637}}img{{width:100%;border-radius:8px}}table{{border-collapse:collapse;width:100%;min-width:800px}}th,td{{padding:10px;border-bottom:1px solid #36506b;text-align:left}}.scroll{{overflow-x:auto}}.numbers{{display:flex;gap:12px;flex-wrap:wrap}}.metric{{background:#223a53;padding:16px;border-radius:12px;flex:1;min-width:180px}}.big{{font-size:28px;color:#8ce5c5}}a{{color:#9fe9d0}}</style><h1>Erste Dreipunkt-Auswertung</h1><p>Aufnahmen vom 15. Dezember 2026 · Gruppe {html.escape(group.name)} · Standortannahme {latitude:.5f}° N, {longitude:.5f}° Ost</p><div class="box warn"><strong>Vorläufige Berechnung</strong><p>Der Standort war in den Aufnahmen nicht gespeichert. Verwendet werden die später angegebenen Koordinaten und die Handy-Zeit beim Auslöseauftrag. Die Kamera-Uhr und die Handyzeit weichen erheblich voneinander ab. Kein Achssensor; Winkel und Korrekturen müssen am echten Aufbau geprüft werden. Keine automatische Bewegung.</p></div><div class="box"><h2>Geschätzte Trackerachse</h2><div class="numbers"><div class="metric">Aktuelle Höhe<br><span class="big">{result['alt']:.2f}°</span><br>Ziel: {abs(latitude):.2f}°</div><div class="metric">Aktueller Azimut<br><span class="big">{result['az']:.2f}°</span><br>Ziel: 0° (Norden)</div><div class="metric">Gesamtabweichung<br><span class="big">{e:.2f}°</span></div></div><h3>Rechnerische Korrektur der Montierung</h3><div class="numbers"><div class="metric">Höhe <span class="big">{'↑' if h>0 else '↓'} {abs(h):.2f}°</span><br>{'höher' if h>0 else 'niedriger'}</div><div class="metric">Azimut <span class="big">{'←' if z<0 else '→'} {abs(z):.2f}°</span><br>{'Richtung Westen' if z<0 else 'Richtung Osten'}</div></div><p>Azimut ist geografisch angegeben; wie sich die Stellschrauben am konkreten Aufbau drehen, ist nicht kalibriert. Die Pfeile sind keine Anweisung, eine bestimmte Schraube im Uhrzeigersinn zu drehen.</p></div><div class="box"><h2>Bildpositionen und Drehung</h2><div class="scroll"><table><tr><th>Bild</th><th>Handy-Zeit UTC*</th><th>Bildmitte RA / Deklination</th><th>Bildmitte Höhe / Azimut</th><th>Sollposition</th><th>Bildbasierte Drehung**</th><th>Matches</th></tr>{table}</table></div><p>* Zeit des Auslöseauftrags, nicht der exakt gemessene Belichtungsbeginn. ** Winkeländerung um die aus drei Bildern geschätzte Achse; das Vorzeichen beschreibt nur die gewählte mathematische Achsenrichtung. Ein Sollwert ist keine Messung.</p></div><div class="box"><h2>Sternsuche und Katalogabgleich</h2><p>Orange Kreise markieren mögliche Sterne aus OpenCV. Der Katalogabgleich bestimmt die Himmelskoordinaten des Bildes; die Kreise sind keine einzeln benannten Katalogsterne.</p>{cards}</div><p>Berechnungsdaten: <a href="ergebnis.json">ergebnis.json</a> · Bilder anklicken für eine größere Ansicht.</p></html>'''
    text=text.replace('Kein Achssensor; Winkel und Korrekturen müssen am echten Aufbau geprüft werden.',f'Bei einem beispielhaften Zeitfehler von jeweils ±5 Sekunden schwankt allein die berechnete Höhenkorrektur in 100 Simulationen zwischen {sensitivity_range[0]:+.2f}° und {sensitivity_range[1]:+.2f}°. Das ist keine statistische Konfidenzgrenze. Kein Achssensor; Winkel und Korrekturen müssen am echten Aufbau geprüft werden.')
    span=max(abs(z),abs(h),.1)*1.3; cx=300.;cy=130.; px=cx-z/span*210; py=cy+h/span*95
    graphic=f'''<svg viewBox="0 0 600 260" role="img" aria-label="Abweichung der Trackerachse von Norden und Zielhöhe" style="width:100%;max-width:680px;background:#0d1d30;border-radius:12px"><defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#8ce5c5"/></marker></defs><path d="M 70 130 H 530 M 300 25 V 235" stroke="#66809a" stroke-width="1"/><line x1="{px:.1f}" y1="{py:.1f}" x2="{cx}" y2="{cy}" stroke="#8ce5c5" stroke-width="3" marker-end="url(#arrow)"/><circle cx="{px:.1f}" cy="{py:.1f}" r="7" fill="#ffb967"/><circle cx="{cx}" cy="{cy}" r="5" fill="#8ce5c5"/><text x="{px+10:.1f}" y="{py-10:.1f}" fill="#ffe4b9" font-size="14">Achse</text><text x="310" y="150" fill="#b5f7df" font-size="14">Ziel: Himmelspol</text><text x="450" y="120" fill="#c7d7e8" font-size="13">Osten →</text><text x="310" y="35" fill="#c7d7e8" font-size="13">Höhe ↑</text></svg><p><small>Schematisch: horizontale Achse = Azimut, vertikale Achse = Höhe. Skalierung beider Achsen ist unterschiedlich.</small></p>'''
    text=text.replace('<h3>Rechnerische Korrektur der Montierung</h3>',graphic+'<h3>Rechnerische Korrektur der Montierung</h3>')
    (output/'bericht.html').write_text(text,encoding='utf-8')
    print('Bericht:',output/'bericht.html',flush=True)
    return data

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('gruppe'); parser.add_argument('--breite',type=float,required=True); parser.add_argument('--laenge',type=float,required=True)
    args=parser.parse_args(); report(args.gruppe,args.breite,args.laenge)
