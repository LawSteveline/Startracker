import os,resource,time,sys,cv2
from pathlib import Path
from auswertung import OpenCVStarDetector,solve_field
path=Path('/home/david/startracker/kalibrierungen/1797372338944676632/01__X1B1065.CR2')
if len(sys.argv)>1 and sys.argv[1]=='preview':
    from auswertung import load_image
    image=load_image(path); image=cv2.resize(image,(960,640),interpolation=cv2.INTER_AREA)
    path=Path('/tmp/startracker-benchmark-preview.jpg'); cv2.imwrite(str(path),image); del image
start=time.monotonic(); detection=OpenCVStarDetector().detect(path)
print('Sterne:',len(detection.xy),'Erkennung Sekunden:',round(time.monotonic()-start,2),flush=True)
hint={'ra_hours':83.09438/15,'dec_degs':-6.46838,'radius':5,'min_scale':40,'max_scale':70,'max_sources':80,'retry_lost':False} if len(sys.argv)>2 and sys.argv[2]=='hint' else {}
solution=solve_field(detection,Path('/home/david/startracker/astro/indizes'),**hint)
ra,dec=solution.wcs.all_pix2world([[(detection.width+1)/2,(detection.height+1)/2]],1)[0]
print('Gelöst:',solution.solved,'RA:',ra,'DEC:',dec,'Gesamt Sekunden:',round(time.monotonic()-start,2),'Max MB:',round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024),flush=True)
