"""Illustrate sensitivity to timestamp errors; not a confidence interval."""
import json, sys
from datetime import datetime, timezone
import numpy as np
from astropy.coordinates import SkyCoord,EarthLocation,AltAz
from astropy.time import Time
from astropy import units as u
from astropy.utils import iers
from auswertung import alignment_from_altaz
iers.conf.auto_download=False
def sensitivity(data,seconds=5):
    frames=data['bilder']; site=data['annahmen']
    location=EarthLocation.from_geodetic(site['laenge']*u.deg,site['breite']*u.deg)
    base=np.array([datetime.fromisoformat(x['time_utc'].replace('Z','+00:00')).timestamp() for x in frames])
    rng=np.random.default_rng(42); offsets=rng.uniform(-seconds,seconds,(100,3)); stamps=base[None,:]+offsets
    times=Time(stamps.ravel(),format='unix',scale='utc')
    ra=np.tile([f['ra_deg'] for f in frames],100); dec=np.tile([f['dec_deg'] for f in frames],100)
    sky=SkyCoord(ra=ra*u.deg,dec=dec*u.deg).transform_to(AltAz(obstime=times,location=location,pressure=0*u.hPa))
    a=sky.alt.radian; z=sky.az.radian; vectors=np.column_stack((np.cos(a)*np.cos(z),np.cos(a)*np.sin(z),np.sin(a))).reshape(100,3,3)
    values=[alignment_from_altaz(v,site['breite']) for v in vectors]
    return {key:[float(min(x[key] for x in values)),float(max(x[key] for x in values))] for key in ('alt_korrektur','az_korrektur','gesamtfehler')}
if __name__=='__main__':
    with open(sys.argv[1],encoding='utf-8') as f: data=json.load(f)
    for key,value in sensitivity(data).items(): print(key,'min/max',*value)
