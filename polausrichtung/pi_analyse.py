"""Pi worker: astrometric three-point model and single-image recheck."""
import json,sys,time,math,os
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from astropy.coordinates import SkyCoord,EarthLocation,AltAz
from astropy.time import Time
from astropy import units as u
from auswertung import OpenCVStarDetector,solve_field,alignment_from_altaz,camera_basis,axis_correction

ROOT=Path('/home/david/startracker/astro')
def emit(**obj): print(json.dumps(obj,ensure_ascii=False),flush=True)
def utc_from_meta(meta):
    phone=meta.get('handy_referenz') or {}
    ms=phone.get('zeit_utc_ms')
    if not isinstance(ms,(int,float)): raise ValueError('Keine Handy-Zeitreferenz in den Bilddaten')
    return Time(datetime.fromtimestamp(ms/1000,timezone.utc))
def solve(path,meta,site,detector):
    instant=utc_from_meta(meta); start=time.monotonic()
    d=detector.detect(path); s=solve_field(d,ROOT/'indizes')
    ra,dec=s.wcs.all_pix2world([[(d.width+1)/2,(d.height+1)/2]],1)[0]
    coord=SkyCoord(ra=ra*u.deg,dec=dec*u.deg).transform_to(AltAz(obstime=instant,location=site,pressure=0*u.hPa))
    a,z=coord.alt.radian,coord.az.radian
    vector=np.array([np.cos(a)*np.cos(z),np.cos(a)*np.sin(z),np.sin(a)])
    best=s.attempts[-1].best_match
    frame={'datei':path.name,'zeit_utc':instant.isot+'Z','zeitquelle':'Handyzeit beim Auslöseauftrag, nur näherungsweise','ra':float(ra%360),'dec':float(dec),'alt':float(coord.alt.deg),'az':float(coord.az.deg),'sterne':len(d.xy),'matches':best.nmatch if best else None,'sekunden':round(time.monotonic()-start,1)}
    basis=camera_basis(s.wcs,d.width,d.height,instant,site)
    return frame,vector,basis

def group(path,lat,lon):
    files=sorted(path.glob('*.CR2'))
    if len(files)!=3: raise ValueError('Es werden genau drei CR2-Bilder benötigt')
    site=EarthLocation.from_geodetic(lon*u.deg,lat*u.deg); frames=[]; points=[]; bases=[]; detector=OpenCVStarDetector()
    for i,p in enumerate(files,1):
        emit(stage=f'Bild {i} von 3: Sterne und Sternkatalog werden ausgewertet')
        meta=json.loads((path/(p.name[:2]+'_daten.json')).read_text(encoding='utf-8'))
        f,v,b=solve(p,meta,site,detector)
        f.update(sollwinkel_grad=meta.get('sollwinkel_grad'),motorimpulse=meta.get('motorimpulse_seit_start'),winkel_gemessen=False)
        frames.append(f);points.append(v);bases.append(b)
    corr=alignment_from_altaz(points,lat)
    a,z=np.radians([corr['alt'],corr['az']]); axis=np.array([np.cos(a)*np.cos(z),np.cos(a)*np.sin(z),np.sin(a)])
    model={'gruppe':path.name,'standort':{'breite':lat,'laenge':lon},'bilder':frames,'korrektur':{k:float(v) for k,v in corr.items()},'axis_camera':(bases[-1].T@axis).tolist(),'referenz':files[-1].name,'warnung':'Vorläufig: Uhrzeit ist Auslöseauftrag, nicht gemessene Belichtungsmitte; Standort und feste Kameramontage prüfen. Keine Endschalter.'}
    tmp=path/'polmodell.json.tmp'; tmp.write_text(json.dumps(model,ensure_ascii=False,indent=2),encoding='utf-8'); os.replace(tmp,path/'polmodell.json')
    return model

def single(path,model_path):
    model=json.loads(model_path.read_text(encoding='utf-8')); location=model['standort'];site=EarthLocation.from_geodetic(location['laenge']*u.deg,location['breite']*u.deg)
    meta=json.loads(path.with_name(path.name[:2]+'_daten.json').read_text(encoding='utf-8'))
    emit(stage='Einzelbild: Sterne und Sternkatalog werden ausgewertet')
    frame,_,basis=solve(path,meta,site,OpenCVStarDetector())
    corr=axis_correction(basis@np.asarray(model['axis_camera']),location['breite'])
    return {'gruppe':model['gruppe'],'bild':frame,'korrektur':corr,'warnung':'Vorläufig: Kamera muss seit der Kalibrierung fest mit der Trackerachse verbunden und der Standort unverändert sein.'}

if __name__=='__main__':
    try:
        mode=sys.argv[1]
        if mode=='gruppe': result=group(Path(sys.argv[2]),float(sys.argv[3]),float(sys.argv[4]))
        elif mode=='einzel': result=single(Path(sys.argv[2]),Path(sys.argv[3]))
        else: raise ValueError('Unbekannter Modus')
        emit(result=result)
    except Exception as e:
        emit(error=str(e)); sys.exit(1)
