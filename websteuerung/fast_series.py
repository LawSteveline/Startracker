import json, os, re, signal, sys, time
sys.path.insert(0, '/home/david/startracker/pythonlibs/usr/lib/python3/dist-packages')
import gphoto2 as gp

count=int(sys.argv[1]); pause=float(sys.argv[2]); exposure=float(sys.argv[3]); stopping=False
def stop(signum, frame):
    global stopping
    stopping=True
signal.signal(signal.SIGUSR1,stop)
def emit(**data): print(json.dumps(data),flush=True)
camera=gp.Camera()
try:
    camera.init()
    last=None
    for i in range(count):
        if stopping: break
        camera.trigger_capture(); deadline=time.monotonic()+exposure+pause; limit=time.monotonic()+exposure+30
        while True:
            kind,data=camera.wait_for_event(200)
            if kind==gp.GP_EVENT_FILE_ADDED:
                last=(data.folder,data.name); emit(done=i+1,message='Aufnahme bestätigt',folder=data.folder,name=data.name); break
            if time.monotonic()>limit: raise RuntimeError('Kamera bestätigte Aufnahme nicht')
        while not stopping and time.monotonic()<deadline: time.sleep(min(.1, max(0,deadline-time.monotonic())))
    if last:
        try:
            image=camera.file_get(last[0],last[1],gp.GP_FILE_TYPE_PREVIEW).get_data_and_size()
            path='/home/david/startracker/last-photo.jpg'
            with open(path+'.tmp','wb') as f: f.write(image)
            os.replace(path+'.tmp',path); emit(preview=time.time_ns())
        except Exception as e: emit(warning='Vorschau nicht verfügbar: '+str(e))
    emit(message='Abgebrochen' if stopping else 'Fertig', finished=True)
except Exception as e:
    emit(error=str(e))
finally:
    try: camera.exit()
    except Exception: pass
