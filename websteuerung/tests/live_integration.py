"""Read MJPEG frames, then verify camera settings can interrupt the stream."""
import threading,time,urllib.request,json
count=0; done=threading.Event(); errors=[]
def read_stream():
    global count
    try:
        with urllib.request.urlopen('http://127.0.0.1:8080/camera/live',timeout=15) as stream:
            data=b''
            while not done.is_set():
                chunk=stream.read(8192)
                if not chunk: break
                data+=chunk
                count+=data.count(b'--frame\r\n')
                data=data[-10:]
    except Exception as e: errors.append(str(e))
thread=threading.Thread(target=read_stream,daemon=True);thread.start()
time.sleep(5)
with urllib.request.urlopen('http://127.0.0.1:8080/camera/settings',timeout=30) as r:
    settings=json.load(r)
done.set();thread.join(10)
print('Frames in 5s:',count,'Kameraeinstellungen:',','.join(settings),'Stream beendet:',not thread.is_alive(),'Fehler:',errors)
if count<5 or 'iso' not in settings or thread.is_alive(): raise SystemExit(1)
