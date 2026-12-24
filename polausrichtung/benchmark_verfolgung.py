"""Benchmark relative image tracking on the Pi; synthetic motion is not a field test."""
import time, cv2, numpy as np
from pathlib import Path
from auswertung import load_image
p=Path('/home/david/startracker/kalibrierungen/1797372338944676632/01__X1B1065.CR2')
gray=cv2.cvtColor(cv2.resize(load_image(p),(960,640)),cv2.COLOR_BGR2GRAY)
m=np.float32([[1,0,4],[0,1,-3]])
shifted=cv2.warpAffine(gray,m,(960,640))
p0=cv2.goodFeaturesToTrack(gray,maxCorners=150,qualityLevel=.01,minDistance=8)
if p0 is None or len(p0)<8: raise RuntimeError('Zu wenige Punkte')
for _ in range(2): cv2.calcOpticalFlowPyrLK(gray,shifted,p0,None)
times=[]
for _ in range(20):
    start=time.perf_counter(); p1,status,err=cv2.calcOpticalFlowPyrLK(gray,shifted,p0,None);times.append(time.perf_counter()-start)
valid=status.ravel().astype(bool); delta=np.median((p1-p0)[valid].reshape(-1,2),axis=0)
print('Bild 960x640; Punkte',len(p0),'verfolgt',int(valid.sum()),'Verschiebung',delta,'Soll [4,-3]')
print('20 Laeufe Median ms',round(float(np.median(times))*1000,1),'Maximum ms',round(max(times)*1000,1))
