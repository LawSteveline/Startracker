import cv2,numpy as np,time
raw=open('/tmp/startracker-live-test.mjpeg','rb').read(); frames=[]; pos=0
while True:
 start=raw.find(b'\xff\xd8',pos)
 if start<0: break
 end=raw.find(b'\xff\xd9',start+2)
 if end<0: break
 frames.append(raw[start:end+2]);pos=end+2
print('Vollstaendige Livebilder in 8 Sekunden:',len(frames))
if len(frames)>=2:
 a=cv2.imdecode(np.frombuffer(frames[-2],np.uint8),0); b=cv2.imdecode(np.frombuffer(frames[-1],np.uint8),0)
 print('Groesse:',a.shape[::-1], 'Helligkeitsmittel:',round(float(a.mean()),1))
 p=cv2.goodFeaturesToTrack(a,150,.01,8)
 if p is None: print('Keine Merkmale erkennbar')
 else:
  t=time.perf_counter(); q,s,e=cv2.calcOpticalFlowPyrLK(a,b,p,None); print('Punkte:',len(p),'verfolgt:',int(s.sum()),'Berechnung ms:',round((time.perf_counter()-t)*1000,1))
