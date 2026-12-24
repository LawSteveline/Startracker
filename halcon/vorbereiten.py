from pathlib import Path
import math,sys,os
import numpy as np
from astropy.io import fits
from astropy.coordinates import SkyCoord
from astropy import units as u
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'polausrichtung'))
from auswertung import OpenCVStarDetector
import cv2
import argparse
p=argparse.ArgumentParser(description='Bereitet Foto-Sternpunkte und lokalen FITS-Sternkatalog fuer den HALCON-Abgleich vor.')
p.add_argument('--bild',type=Path,default=root/'data/pi-import-20261218-171844/kalibrierungen/1797372338944676632/01__X1B1065.CR2')
p.add_argument('--index',type=Path,default=root/'data/pi-import-20261218-171844/astro/indizes/index-4115.fits')
p.add_argument('--ra',type=float,default=83.1,help='Geschaetzte Rektaszension des Bildzentrums in Grad')
p.add_argument('--dec',type=float,default=-6.5,help='Geschaetzte Deklination des Bildzentrums in Grad')
p.add_argument('--radius',type=float,default=9,help='Suchradius in Grad')
p.add_argument('--max-sterne',type=int,default=30)
a=p.parse_args()
if not (0<=a.ra<360 and -90<a.dec<90 and 1<=a.radius<=20 and 8<=a.max_sterne<=150): p.error('Ungueltige Parameter')
temp=Path(os.environ['TEMP'])/'startracker_halcon';temp.mkdir(parents=True,exist_ok=True)
def write_tuple(name,values):
 values=np.asarray(values).ravel();(temp/name).write_text('0'+str(len(values))+'\n'+''.join('2 '+format(float(x),'.17g')+'\n' for x in values),encoding='ascii')
det=OpenCVStarDetector().detect(a.bild); x=det.xy[:a.max_sterne,0];y=det.xy[:a.max_sterne,1]
with fits.open(a.index) as h:
 hd=next(x for x in h if hasattr(x,'columns') and 'kdtree_data_stars' in x.columns.names)
 arr=hd.data.view(np.uint8).reshape(-1,12).copy();xyz=arr.view('<u4').reshape(-1,3).astype(float)/2147483647.5-1
if not np.all(np.abs(np.linalg.norm(xyz,axis=1)-1)<1e-5):
 raise ValueError('Unbekanntes FITS-Sternformat. Dieser Importer unterstuetzt den vorhandenen Index 4115.')
ra=np.arctan2(xyz[:,1],xyz[:,0]);dec=np.arcsin(np.clip(xyz[:,2],-1,1));ra0=math.radians(a.ra);dec0=math.radians(a.dec)
dra=(ra-ra0+math.pi)%(2*math.pi)-math.pi
cosc=math.sin(dec0)*np.sin(dec)+math.cos(dec0)*np.cos(dec)*np.cos(dra)
mask=cosc>=math.cos(math.radians(a.radius));ra=ra[mask];dec=dec[mask];dra=dra[mask];den=cosc[mask]
cx=np.cos(dec)*np.sin(dra)/den*180/math.pi
cy=(math.cos(dec0)*np.sin(dec)-math.sin(dec0)*np.cos(dec)*np.cos(dra))/den*180/math.pi
if len(cx)<3:raise ValueError('Zu wenige Katalogsterne im Suchgebiet; Suchzentrum und Radius pruefen')
if len(cx)>250:raise ValueError('Zu viele Katalogsterne im Suchgebiet; Radius reduzieren')
if not cv2.imwrite(str(temp/'eingabe.jpg'),det.image):
 raise OSError('JPEG-Vorschau konnte nicht gespeichert werden; temporaeren Ordner pruefen')
for name,v in [('bild_x.tup',x),('bild_y.tup',y),('katalog_x.tup',cx),('katalog_y.tup',cy),('katalog_ra.tup',np.degrees(ra)%360),('katalog_dec.tup',np.degrees(dec)),('parameter.tup',[det.width,det.height,a.ra,a.dec])]:write_tuple(name,v)
print(f'Vorbereitet: {len(x)} Bildpunkte, {len(cx)} Katalogsterne, Suchzentrum RA {a.ra}°, DEC {a.dec}°.')
print('HALCON-Dateien:',temp)
