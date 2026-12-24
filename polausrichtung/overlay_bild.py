"""Project named sky targets and provisional alignment marker into a solved photo."""
import json, math, sys, time
from pathlib import Path
import numpy as np
from astropy.coordinates import SkyCoord, EarthLocation, AltAz
from astropy import units as u
from auswertung import OpenCVStarDetector, solve_field, camera_basis, axis_correction
from pi_analyse import utc_from_meta, ROOT

TARGETS={'m31':(10.6847,41.2692),'m42':(83.8221,-5.3911)}
def project(wcs,width,height,ra,dec,center):
    point=SkyCoord(ra=ra*u.deg,dec=dec*u.deg,frame='icrs')
    sep=float(point.separation(center).deg)
    if sep>=89: return {'sichtbar':False,'abstand_grad':sep,'x':None,'y':None}
    approx=False
    try: xy=wcs.all_world2pix([[ra,dec]],1)[0]
    except Exception:
        try: xy=wcs.wcs_world2pix([[ra,dec]],1)[0]; approx=True
        except Exception: return {'sichtbar':False,'abstand_grad':sep,'x':None,'y':None}
    x=float((xy[0]-1)/width); y=float((height-xy[1])/height)
    if not (math.isfinite(x) and math.isfinite(y)): return {'sichtbar':False,'abstand_grad':sep,'x':None,'y':None}
    return {'x':x,'y':y,'sichtbar':not approx and 0<=x<=1 and 0<=y<=1,'abstand_grad':sep,'richtung_ungefaehr':approx}

def correct_vector(v,alt_degrees,az_degrees):
    da=np.radians(alt_degrees); dz=np.radians(az_degrees)
    rz=np.array([[np.cos(dz),-np.sin(dz),0],[np.sin(dz),np.cos(dz),0],[0,0,1]])
    ry=np.array([[np.cos(da),0,-np.sin(da)],[0,1,0],[np.sin(da),0,np.cos(da)]])
    return ry@rz@v

def calculate(path,model_path):
    start=time.monotonic(); model=json.loads(model_path.read_text(encoding='utf-8'));meta=json.loads(path.with_name(path.name[:2]+'_daten.json').read_text(encoding='utf-8'))
    coords=model['standort'];site=EarthLocation.from_geodetic(coords['laenge']*u.deg,coords['breite']*u.deg);instant=utc_from_meta(meta)
    d=OpenCVStarDetector().detect(path); sol=solve_field(d,ROOT/'indizes'); w=sol.wcs
    center_xy=[[(d.width+1)/2,(d.height+1)/2]];ra,dec=w.all_pix2world(center_xy,1)[0]
    center=SkyCoord(ra=ra*u.deg,dec=dec*u.deg,frame='icrs'); altaz=AltAz(obstime=instant,location=site,pressure=0*u.hPa)
    loc=center.transform_to(altaz); a=loc.alt.radian; z=loc.az.radian
    v=np.array([np.cos(a)*np.cos(z),np.cos(a)*np.sin(z),np.sin(a)])
    basis=camera_basis(w,d.width,d.height,instant,site);axis=basis@np.asarray(model['axis_camera']); correction=axis_correction(axis,coords['breite'])
    corrected=correct_vector(v,correction['alt_korrektur'],correction['az_korrektur'])
    alt=np.arcsin(np.clip(corrected[2],-1,1)); az=np.arctan2(corrected[1],corrected[0])
    goal=SkyCoord(alt=alt*u.rad,az=az*u.rad,frame=altaz).icrs
    marks={key:project(w,d.width,d.height,*pos,center) for key,pos in TARGETS.items()}
    marks['polar']=project(w,d.width,d.height,goal.ra.deg,goal.dec.deg,center)
    return {'bild':path.name,'breite':d.width,'hoehe':d.height,'zeit_utc':instant.isot+'Z','korrektur':correction,'punkte':marks,'sekunden':round(time.monotonic()-start,1),'modell_mtime_ns':model_path.stat().st_mtime_ns,'bild_mtime_ns':path.stat().st_mtime_ns,'warnung':'Vorlaeufige Projektion aus gespeicherter Aufnahme; keine Live-Verfolgung. Zeit und Achsmodell sind ungenau.'}
if __name__=='__main__':
    try: print(json.dumps({'result':calculate(Path(sys.argv[1]),Path(sys.argv[2]))}),flush=True)
    except Exception as e: print(json.dumps({'error':str(e)}),flush=True);sys.exit(1)
