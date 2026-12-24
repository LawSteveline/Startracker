import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'polausrichtung'))
import numpy as np
from astropy.coordinates import SkyCoord
from astropy import units as u
from astropy.wcs import WCS
from overlay_bild import project,correct_vector
w=WCS(naxis=2);w.wcs.crpix=[500,400];w.wcs.cdelt=[-.01,.01];w.wcs.crval=[83,-5];w.wcs.ctype=['RA---TAN','DEC--TAN']
c=SkyCoord(ra=83*u.deg,dec=-5*u.deg)
p=project(w,1000,800,83,-5,c)
assert p['sichtbar'] and abs(p['x']-.499)<1e-5 and abs(p['y']-.5)<1e-5,p
p2=project(w,1000,800,83.5,-5,c);assert p2['sichtbar'] and p2['x']<p['x'],p2
p3=project(w,1000,800,263,5,c);assert not p3['sichtbar'] and p3['x'] is None
alt,az=np.radians([47,4]);axis=np.array([np.cos(alt)*np.cos(az),np.cos(alt)*np.sin(az),np.sin(alt)])
out=correct_vector(axis,2,-4); assert np.allclose(out,[np.cos(np.radians(49)),0,np.sin(np.radians(49))])
print('OK: WCS center, image orientation, behind-image target, alignment rotation')
