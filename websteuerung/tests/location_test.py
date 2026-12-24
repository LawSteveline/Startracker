"""Validate location updates and persistence on an isolated local server."""
import json, pathlib, sys, tempfile, threading, types, urllib.request
sys.path.insert(0,str(pathlib.Path(__file__).parent.parent))
serial=types.ModuleType('serial'); serial.SerialException=OSError
sys.modules['serial']=serial
sys.modules['gphoto2']=types.ModuleType('gphoto2')
source=(pathlib.Path(__file__).parent.parent/'server.py').read_text(encoding='utf-8')
source=source.split('\nthreading.Thread(target=worker,daemon=True).start()')[0]
app={'__name__':'startracker_location_test'}
exec(compile(source,'server.py','exec'),app)
with tempfile.TemporaryDirectory() as directory:
    app['LOCATION_PATH']=str(pathlib.Path(directory)/'standort.json')
    http=app['http'].server.ThreadingHTTPServer(('127.0.0.1',0),app['Handler'])
    thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
    url='http://127.0.0.1:'+str(http.server_port)+'/context'
    def post(data):
        req=urllib.request.Request(url,json.dumps(data).encode(),{'Content-Type':'application/json'})
        with urllib.request.urlopen(req) as r: return json.load(r)
    try:
        post({'zeit_utc_ms':1797456800000,'breite':51.2,'laenge':7.3,'quelle':'gps','genauigkeit_m':12,'standort_zeit_utc_ms':1797456799000})
        saved=json.loads(pathlib.Path(app['LOCATION_PATH']).read_text())
        assert saved['breite']==51.2 and saved['laenge']==7.3 and saved['quelle']=='gps'
        post({'zeit_utc_ms':1797456801000})
        with urllib.request.urlopen(url) as r: current=json.load(r)
        assert current['standort_zeit_utc_ms']==1797456799000 and current['breite']==51.2
        assert json.loads(pathlib.Path(app['LOCATION_PATH']).read_text())==saved
        print('OK: GPS location persists; time-only updates do not refresh its timestamp')
    finally: http.shutdown(); http.server_close(); thread.join()
