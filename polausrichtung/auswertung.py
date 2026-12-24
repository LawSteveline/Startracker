"""Drei Sternfelder auswerten. Bilddetektor und Solver sind austauschbar."""
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
import io, os, ctypes, tempfile, shutil
import cv2
import numpy as np
import rawpy
from PIL import Image, ExifTags
from astrometry_net_engine import Solver
from astropy.coordinates import SkyCoord, EarthLocation, AltAz
from astropy.time import Time
from astropy import units as u
from astropy.utils import iers
iers.conf.auto_download = False

@dataclass
class Detections:
    xy: np.ndarray
    flux: np.ndarray
    width: int
    height: int
    image: np.ndarray

def load_image(path):
    path=Path(path)
    if path.suffix.lower() in ('.cr2','.cr3','.nef','.arw','.dng'):
        with rawpy.imread(str(path)) as raw:
            try:
                thumb=raw.extract_thumb()
                if thumb.format==rawpy.ThumbFormat.JPEG:
                    return cv2.imdecode(np.frombuffer(thumb.data,np.uint8),cv2.IMREAD_COLOR)
            except rawpy.LibRawError: pass
            rgb=raw.postprocess(half_size=True, use_camera_wb=True, output_bps=8)
            return cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
    data=np.fromfile(str(path),np.uint8)
    result=cv2.imdecode(data,cv2.IMREAD_COLOR)
    if result is None: raise ValueError(f'Bild nicht lesbar: {path.name}')
    return result

def exif_local_time(path):
    try:
        with Image.open(path) as image:
            exif=image.getexif(); sub=exif.get_ifd(34665)
            return sub.get(36867) or exif.get(306) or ''
    except Exception: return ''

class OpenCVStarDetector:
    def detect(self,path):
        image=load_image(path)
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        # A local background estimate handles gradients and moderately bright skies.
        background=cv2.GaussianBlur(gray,(0,0),12)
        signal=cv2.subtract(gray,background)
        med=float(np.median(signal)); mad=float(np.median(np.abs(signal.astype(np.float32)-med)))
        threshold=max(9.,med+5*max(1.,1.4826*mad))
        binary=(signal>threshold).astype(np.uint8)
        count,labels,stats,_=cv2.connectedComponentsWithStats(binary,8)
        found=[]
        for i in range(1,count):
            x,y,w,h,area=stats[i]
            if area<2 or area>300 or w>35 or h>35: continue
            yy,xx=np.nonzero(labels[y:y+h,x:x+w]==i)
            weights=signal[y:y+h,x:x+w][yy,xx].astype(float)
            total=weights.sum()
            if total<=0: continue
            found.append((x+float(np.dot(xx,weights)/total),y+float(np.dot(yy,weights)/total),total))
        found.sort(key=lambda p:p[2],reverse=True); found=found[:300]
        if len(found)<4: raise ValueError(f'{path.name}: nur {len(found)} Sterne gefunden; Aufnahme und Fokus prüfen')
        arr=np.array(found)
        return Detections(arr[:,:2],arr[:,2],image.shape[1],image.shape[0],image)

def solve_field(d, index_dir, **options):
    # OpenCV is upper-left, Astrometry.net uses FITS bottom-left and 1-based pixels.
    xy=np.column_stack((d.xy[:,0]+1,d.height-d.xy[:,1]))
    index_path=str(Path(index_dir).resolve())
    if os.name=='nt' and not index_path.isascii():
        # The solver expands short names internally and its native code cannot
        # open Unicode paths. Copy the small catalog files to an ASCII temp path.
        dest=Path(tempfile.gettempdir())/'startracker_astrometry_indices'
        if not str(dest).isascii(): raise ValueError('Bitte TEMP auf einen Ordner ohne Sonderzeichen setzen')
        dest.mkdir(parents=True,exist_ok=True)
        for src in Path(index_dir).glob('index-*.fits'):
            target=dest/src.name
            if not target.exists() or target.stat().st_size!=src.stat().st_size: shutil.copy2(src,target)
        index_path=str(dest)
    with Solver(index_path) as solver:
        params={'min_scale':0.1,'max_scale':120.,'max_sources':150}
        params.update(options)
        result=solver.solve(xy,d.flux,width=d.width,height=d.height,**params)
    if not result.solved: raise ValueError('Sternfeld nicht erkannt; Fokus, Sterne, passende Indizes und Brennweite prüfen')
    return result

def solve_stars(d, index_dir):
    result=solve_field(d,index_dir)
    ra,dec=result.wcs.all_pix2world([[(d.width+1)/2,(d.height+1)/2]],1)[0]
    return float(ra%360),float(dec)

def alignment_from_altaz(points, latitude):
    points=np.asarray(points,dtype=float)
    n=np.cross(points[1]-points[0],points[2]-points[0]); size=np.linalg.norm(n)
    if size<1e-5: raise ValueError('Bewegung zu klein oder Bilder ungeeignet; keine belastbare Achse bestimmbar')
    axis=n/size
    target=np.array([np.cos(np.radians(latitude)),0,np.sin(np.radians(latitude))]) if latitude>=0 else np.array([-np.cos(np.radians(latitude)),0,-np.sin(np.radians(latitude))])
    if np.dot(axis,target)<0: axis=-axis
    az=np.degrees(np.arctan2(axis[1],axis[0]))%360
    alt=np.degrees(np.arcsin(np.clip(axis[2],-1,1)))
    target_az=0. if latitude>=0 else 180.; target_alt=abs(latitude)
    az_error=(target_az-az+180)%360-180
    total=np.degrees(np.arccos(np.clip(np.dot(axis,target),-1,1)))
    return {'alt':alt,'az':az,'alt_korrektur':target_alt-alt,'az_korrektur':az_error,'gesamtfehler':total,'geometrie':size}

def camera_basis(wcs,width,height,instant,location):
    """Orthonormal camera image basis in local north/east/up coordinates."""
    center=np.array([(width+1)/2,(height+1)/2])
    points=np.array([center,center+[min(100,width/10),0],center+[0,min(100,height/10)]])
    sky=wcs.all_pix2world(points,1)
    local=SkyCoord(ra=sky[:,0]*u.deg,dec=sky[:,1]*u.deg,frame='icrs').transform_to(AltAz(obstime=instant,location=location,pressure=0*u.hPa))
    alt=local.alt.radian; az=local.az.radian
    vectors=np.column_stack((np.cos(alt)*np.cos(az),np.cos(alt)*np.sin(az),np.sin(alt)))
    c=vectors[0]/np.linalg.norm(vectors[0]); x=vectors[1]-np.dot(vectors[1],c)*c; x=x/np.linalg.norm(x)
    y=vectors[2]-np.dot(vectors[2],c)*c-np.dot(vectors[2],x)*x; y=y/np.linalg.norm(y)
    return np.column_stack((x,y,c))

def axis_correction(axis,latitude):
    axis=np.asarray(axis,dtype=float); axis=axis/np.linalg.norm(axis)
    a,z=np.degrees(np.arcsin(np.clip(axis[2],-1,1))),np.degrees(np.arctan2(axis[1],axis[0]))%360
    target_az=0. if latitude>=0 else 180.; target_alt=abs(latitude)
    target=np.array([np.cos(np.radians(target_alt))*np.cos(np.radians(target_az)),np.cos(np.radians(target_alt))*np.sin(np.radians(target_az)),np.sin(np.radians(target_alt))])
    return {'alt':float(a),'az':float(z),'alt_korrektur':float(target_alt-a),'az_korrektur':float((target_az-z+180)%360-180),'gesamtfehler':float(np.degrees(np.arccos(np.clip(np.dot(axis,target),-1,1))))}

def evaluate(paths,times_utc,latitude,longitude,index_dir,callback=lambda *x:None,detector=None):
    if len(paths)!=3 or len(times_utc)!=3: raise ValueError('Genau drei Bilder und drei Aufnahmezeiten erforderlich')
    if not -90<=latitude<=90 or not -180<=longitude<=180: raise ValueError('Ungültiger Standort')
    if not list(Path(index_dir).glob('index-*.fits')): raise ValueError('Keine Astrometry-Indexdateien vorhanden')
    def parse_time(t):
        if isinstance(t,str):
            try: return Time(datetime.fromisoformat(t.replace('Z','+00:00')),scale='utc')
            except ValueError: pass
        return Time(t,scale='utc')
    instants=[parse_time(t) for t in times_utc]
    if not instants[0]<instants[1]<instants[2]: raise ValueError('Die Aufnahmezeiten müssen aufsteigend und unterschiedlich sein')
    detector=detector or OpenCVStarDetector(); location=EarthLocation.from_geodetic(longitude*u.deg,latitude*u.deg)
    positions=[]; results=[]
    for i,(path,instant) in enumerate(zip(paths,instants),1):
        callback(f'Bild {i}: Sterne suchen …')
        d=detector.detect(path); callback(f'Bild {i}: {len(d.xy)} Sterne, Himmelsabgleich …')
        ra,dec=solve_stars(d,index_dir)
        coord=SkyCoord(ra=ra*u.deg,dec=dec*u.deg,frame='icrs').transform_to(AltAz(obstime=instant,location=location,pressure=0*u.hPa))
        alt=coord.alt.radian; az=coord.az.radian
        positions.append([np.cos(alt)*np.cos(az),np.cos(alt)*np.sin(az),np.sin(alt)])
        results.append({'datei':str(path),'sterne':len(d.xy),'ra':ra,'dec':dec,'alt':float(coord.alt.deg),'az':float(coord.az.deg)})
    return alignment_from_altaz(positions,latitude),results
