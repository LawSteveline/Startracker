import http.server, json, os, serial, threading, time, subprocess, re, sys, signal, selectors
sys.path.insert(0, '/home/david/startracker/pythonlibs/usr/lib/python3/dist-packages')
import gphoto2 as gp

PORT = '/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A5069RR4-if00-port0'
lock = threading.Lock()
state = {'motor': 'unbekannt', 'verbindung': 'getrennt'}
last_visit = 0
ser = None
camera_lock = threading.Lock()
shot_lock = threading.Lock()
last_photo = {'version': 0, 'warning': ''}
last_capture = {'folder': '', 'name': ''}
raw_job = {'state': 'bereit', 'message': '', 'name': '', 'preview': False}
raw_lock = threading.Lock()
CAPTURE_META = '/home/david/startracker/last-capture.json'
try:
    with open(CAPTURE_META, encoding='utf-8') as f: last_capture.update(json.load(f))
except (OSError,ValueError): pass

def remember_capture(folder,name):
    if not folder.startswith('/store_') or not re.fullmatch(r'[A-Za-z0-9_.-]+',name): return
    last_capture.update(folder=folder,name=name)
    tmp=CAPTURE_META+'.tmp'
    with open(tmp,'w',encoding='utf-8') as f: json.dump(last_capture,f)
    os.replace(tmp,CAPTURE_META)

def download_raw(folder,name):
    try:
        if not name.lower().endswith('.cr2'): raise ValueError('Die letzte Aufnahme ist keine CR2-Datei')
        base=str(time.time_ns())+'_'+name
        directory='/home/david/startracker/aufnahmen'; os.makedirs(directory,exist_ok=True)
        path=os.path.join(directory,base)
        with raw_lock: raw_job.update(state='läuft',message='RAW wird von der Kamera kopiert …',name='',preview=False)
        with camera_lock:
            with open(path+'.part','wb') as out:
                result=subprocess.run(['gphoto2','--folder',folder,'--get-file',name,'--stdout'],stdout=out,stderr=subprocess.PIPE,timeout=180)
        if result.returncode: raise RuntimeError(result.stderr.decode('utf-8','replace'))
        if os.path.getsize(path+'.part')<1024: raise RuntimeError('RAW-Download ist unvollständig')
        os.replace(path+'.part',path)
        with raw_lock: raw_job.update(message='RAW gespeichert; JPEG-Vorschau wird erzeugt …',name=base)
        env=os.environ.copy(); env['PERL5LIB']='/home/david/startracker/exiftool/usr/share/perl5'
        preview=path+'.jpg'
        with open(preview+'.part','wb') as out:
            result=subprocess.run(['perl','/home/david/startracker/exiftool/usr/bin/exiftool','-b','-PreviewImage',path],stdout=out,stderr=subprocess.PIPE,env=env,timeout=60)
        if result.returncode or os.path.getsize(preview+'.part')<1024: raise RuntimeError('RAW gespeichert, aber eingebettete JPEG-Vorschau nicht verfügbar')
        os.replace(preview+'.part',preview)
        with raw_lock: raw_job.update(state='fertig',message='RAW und JPEG-Ansicht sind bereit',preview=True)
    except Exception as e:
        with raw_lock: raw_job.update(state='fehler',message=str(e))
series_lock = threading.Lock()
series_stop = threading.Event()
series = {'active': False, 'done': 0, 'total': 0, 'message': 'Bereit'}
CAMERA_FIELDS = {'iso': 'ISO', 'aperture': 'Blende', 'shutterspeed': 'Belichtungszeit', 'whitebalance': 'Weißabgleich'}

def camera_command(*args):
    with camera_lock:
        result = subprocess.run(['gphoto2', *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', 'replace').strip() or 'Kamerabefehl fehlgeschlagen')
    return result.stdout

def take_photo():
    if not shot_lock.acquire(blocking=False): raise RuntimeError('Eine Aufnahme läuft bereits')
    try:
        output = camera_command('--set-config', 'capturetarget=Memory card', '--capture-image').decode('utf-8', 'replace')
        match = re.search(r'New file is in location (.+) on the camera', output)
        if not match:
            last_photo['warning'] = 'Aufnahme abgeschlossen, aber keine Bilddatei für die Vorschau gemeldet'
            return
        folder, name = match.group(1).rsplit('/', 1)
        remember_capture(folder,name)
        try:
            thumb = camera_command('--folder', folder, '--get-thumbnail', name, '--stdout')
            if not thumb.startswith(b'\xff\xd8'): raise RuntimeError('Keine JPEG-Vorschau vorhanden')
            path = '/home/david/startracker/last-photo.jpg'
            with open(path + '.tmp', 'wb') as f: f.write(thumb)
            os.replace(path + '.tmp', path)
            last_photo.update(version=time.time_ns(), warning='')
        except Exception as e:
            last_photo['warning'] = 'Aufnahme gespeichert, Vorschau nicht verfügbar: ' + str(e)
    finally:
        shot_lock.release()

def run_series(count, delay):
    camera = None
    try:
        camera_command('--set-config', 'capturetarget=Memory card')
        output = camera_command('--get-config', 'shutterspeed').decode('utf-8', 'replace')
        match = re.search(r'^Current: (.*)$', output, re.M)
        speed = match.group(1).strip() if match else ''
        if re.fullmatch(r'\d+/\d+',speed):
            a,b=map(int,speed.split('/')); exposure=a/b
        elif re.fullmatch(r'\d+(?:\.\d+)?',speed): exposure=float(speed)
        else: raise RuntimeError('Für Serien bitte eine feste Belichtungszeit an der Kamera einstellen (kein Auto oder Bulb)')
        last_file = None
        with camera_lock:
            camera=gp.Camera(); camera.init()
            try:
                for i in range(count):
                    if series_stop.is_set(): break
                    while True:
                        event, _ = camera.wait_for_event(10)
                        if event == gp.GP_EVENT_TIMEOUT: break
                    camera.trigger_capture()
                    deadline=time.monotonic()+exposure+delay
                    wait_limit=time.monotonic()+exposure+30
                    found=None
                    while time.monotonic()<wait_limit:
                        event,data=camera.wait_for_event(200)
                        if event==gp.GP_EVENT_FILE_ADDED:
                            found=(data.folder,data.name); break
                    if not found: raise RuntimeError('Kamera bestätigte die Aufnahme nicht; Serie angehalten')
                    last_file=found
                    with series_lock: series.update(done=i+1, message='Aufnahme auf Kamerakarte bestätigt')
                    if i+1<count and series_stop.wait(max(0,deadline-time.monotonic())): break
                if last_file:
                    try:
                        image=camera.file_get(last_file[0],last_file[1],gp.GP_FILE_TYPE_PREVIEW).get_data_and_size()
                        path='/home/david/startracker/last-photo.jpg'
                        with open(path+'.tmp','wb') as f: f.write(image)
                        os.replace(path+'.tmp',path); last_photo.update(version=time.time_ns(),warning='')
                    except Exception as e: last_photo['warning']='Serie gespeichert, Vorschau nicht verfügbar: '+str(e)
            finally:
                camera.exit(); camera=None
        with series_lock: series['message'] = 'Abgebrochen' if series_stop.is_set() else 'Fertig'
    except Exception as e:
        with series_lock: series['message'] = 'Fehler: ' + str(e)
    finally:
        with series_lock: series['active'] = False

def camera_settings():
    result = {}
    for key, label in CAMERA_FIELDS.items():
        output = camera_command('--get-config', key).decode('utf-8', 'replace')
        current = re.search(r'^Current: (.*)$', output, re.M)
        result[key] = {'label': label, 'current': current.group(1) if current else '', 'choices': re.findall(r'^Choice: \d+ (.*)$', output, re.M)}
    return result

def run_series(count, delay):
    process=None
    try:
        camera_command('--set-config','capturetarget=Memory card')
        image_config=camera_command('--get-config','imageformat').decode('utf-8','replace')
        image_match=re.search(r'^Current: (.*)$',image_config,re.M)
        if image_match and '+' in image_match.group(1):
            raise ValueError('Für schnelle Serien bitte RAW oder JPEG einzeln wählen, nicht RAW + JPEG')
        output=camera_command('--get-config','shutterspeed').decode('utf-8','replace')
        match=re.search(r'^Current: (.*)$',output,re.M)
        speed=match.group(1).strip() if match else ''
        if re.fullmatch(r'\d+/\d+',speed):
            a,b=map(int,speed.split('/')); exposure=a/b
        elif re.fullmatch(r'\d+(?:\.\d+)?',speed): exposure=float(speed)
        else: raise ValueError('Feste Belichtungszeit wählen; Auto und Bulb sind für Serien nicht unterstützt')
        with camera_lock:
            process=subprocess.Popen(['/usr/bin/python3','/home/david/startracker/fast_series.py',str(count),str(delay),str(exposure)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
            selector=selectors.DefaultSelector(); selector.register(process.stdout,selectors.EVENT_READ)
            pending=b''; sent=False; finished=False
            while process.poll() is None or selector.get_map():
                if series_stop.is_set() and not sent and process.poll() is None:
                    process.send_signal(signal.SIGUSR1); sent=True
                events=selector.select(.2)
                for key,_ in events:
                    chunk=os.read(key.fd,4096)
                    if not chunk: selector.unregister(key.fileobj); continue
                    pending+=chunk
                    while b'\n' in pending:
                        line,pending=pending.split(b'\n',1)
                        data=json.loads(line)
                        with series_lock:
                            if 'done' in data: series['done']=data['done']
                            if 'message' in data: series['message']=data['message']
                            if 'error' in data: series['message']='Fehler: '+data['error']
                        if 'preview' in data: last_photo.update(version=data['preview'],warning='')
                        if 'folder' in data and 'name' in data: remember_capture(data['folder'],data['name'])
                        if 'warning' in data: last_photo['warning']=data['warning']
                        if 'finished' in data: finished=True
            rc=process.wait()
            if rc and not finished:
                with series_lock: series['message']='Kameraprozess beendet (Code '+str(rc)+'); keine weiteren Aufnahmen'
    except Exception as e:
        with series_lock: series['message']='Fehler: '+str(e)
    finally:
        if process and process.poll() is None: process.terminate()
        with series_lock: series['active']=False

def worker():
    global ser
    while True:
        try:
            if ser is None:
                ser = serial.Serial(PORT, 9600, timeout=0.3, write_timeout=1)
                time.sleep(2)
                ser.reset_input_buffer()
                ser.write(b'S\n')
            with lock:
                active = time.monotonic() - last_visit < 2
                ser.write(b'H\n' if active else b'S\n')
                result = ser.readline().decode('ascii', 'ignore').strip()
                if result in ('RUN', 'STOP'):
                    state.update(motor='läuft' if result == 'RUN' else 'aus', verbindung='verbunden')
                else:
                    state.update(motor='unbekannt', verbindung='keine Antwort')
            time.sleep(0.5)
        except (serial.SerialException, OSError):
            with lock: state.update(motor='unbekannt', verbindung='getrennt')
            if ser:
                try: ser.close()
                except Exception: pass
            ser = None
            time.sleep(1)

PAGE = '''<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Startracker</title><style>body{font:18px system-ui;background:#101b2c;color:#fff;max-width:480px;margin:2em auto;padding:0 20px}button{font-size:20px;padding:18px;margin:8px 4px;border:0;border-radius:10px} .stop{background:#ff726e} .start{background:#8ee4bf} select{font-size:18px;padding:8px} p{line-height:1.5}</style><h1>⭐ Startracker</h1><p id="status">Verbinde …</p><p><label>Richtung <select id="dir"><option value="0">1</option><option value="1">2</option></select></label></p><p><label>Geschwindigkeit <select id="speed"><option value="0">Langsam</option><option value="1">Schneller Test</option></select></label></p><p><button class="start" onclick="cmd('start')">Motor starten</button><button class="stop" onclick="cmd('stop')">Motor stoppen</button></p><p>Änderungen an Richtung oder Geschwindigkeit werden beim nächsten Start übernommen. Der Motor stoppt, wenn diese Seite nicht mehr regelmäßig verbunden ist.</p><script>async function update(){try{let r=await fetch('/status',{cache:'no-store'}),s=await r.json();document.querySelector('#status').textContent='Arduino: '+s.verbindung+' · Motor: '+s.motor}catch(e){document.querySelector('#status').textContent='Verbindung zum Raspberry Pi unterbrochen'}} async function cmd(c){await fetch('/'+c,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({richtung:document.querySelector('#dir').value, speed:document.querySelector('#speed').value})});update()} setInterval(update,700);update();</script></html>'''
PAGE = PAGE.replace('</html>', '''<hr><h2>📷 Kamera</h2><p id="cammsg">Kamera wird geprüft …</p><button onclick="loadCamera()">Einstellungen laden</button><div id="settings"></div><p><button onclick="togglePreview()" id="previewButton">Vorschau starten</button></p><img id="preview" style="width:100%;display:none" alt="Kameravorschau"><p><button onclick="cameraAction('focus','Near 1')">Fokus näher</button><button onclick="cameraAction('focus','Far 1')">Fokus weiter</button><button onclick="cameraAction('autofocus','1')">Autofokus</button></p><p><button class="start" onclick="cameraAction('capture','')">Foto auslösen</button></p><p>Das Foto wird auf der Speicherkarte der Kamera gespeichert. Fokussteuerung hängt vom Objektiv und dessen AF-Einstellung ab.</p><script>
let previewOn=false, previewBusy=false;
async function loadCamera(){let msg=document.getElementById('cammsg'); msg.textContent='Kamera wird gelesen …'; try {let r=await fetch('/camera/settings'),data=await r.json();if(!r.ok)throw Error(data.error);let root=document.getElementById('settings');root.replaceChildren(); for(let [key,item] of Object.entries(data)){let p=document.createElement('p'),label=document.createElement('label'),select=document.createElement('select');label.textContent=item.label+' ';for(let value of item.choices){let o=document.createElement('option');o.textContent=value;o.value=value;o.selected=value===item.current;select.append(o)}select.onchange=()=>cameraAction('setting',select.value,key);label.append(select);p.append(label);root.append(p)}msg.textContent='Kamera verbunden'}catch(e){msg.textContent='Kamera: '+e.message}}
async function cameraAction(action,value,key=''){let msg=document.getElementById('cammsg');msg.textContent='Kamera arbeitet …';try{let r=await fetch('/camera/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({value,key})});let d=await r.json();if(!r.ok)throw Error(d.error);msg.textContent=action==='capture'?'Foto ausgelöst – auf der Kamerakarte gespeichert':'Kamera bereit'}catch(e){msg.textContent='Kamera: '+e.message}}
function togglePreview(){previewOn=!previewOn;document.getElementById('previewButton').textContent=previewOn?'Vorschau stoppen':'Vorschau starten';document.getElementById('preview').style.display=previewOn?'block':'none';if(previewOn)nextPreview()}
async function nextPreview(){if(!previewOn||previewBusy)return;previewBusy=true;try{let r=await fetch('/camera/preview',{cache:'no-store'});if(!r.ok)throw Error('Vorschau nicht verfügbar');let b=await r.blob();let img=document.getElementById('preview'),old=img.src;img.src=URL.createObjectURL(b);if(old.startsWith('blob:'))URL.revokeObjectURL(old)}catch(e){document.getElementById('cammsg').textContent=e.message}finally{previewBusy=false;if(previewOn)setTimeout(nextPreview,1200)}}
loadCamera();</script></html>''')
PAGE = PAGE.replace("document.getElementById('preview').style.display=previewOn?'block':'none';", "if(previewOn)document.getElementById('preview').style.display='block';")
PAGE = PAGE.replace('<hr><h2>📷 Kamera</h2>', '''<hr><h2>📷 Kamera</h2>''')
PAGE = PAGE.replace('<p><button class="start" onclick="cameraAction(\'capture\',\'\')">Foto auslösen</button></p>', '''<p><button class="start" onclick="cameraAction('capture','')">Foto auslösen</button></p><p>Ohne automatisches Scharfstellen: Objektiv auf <strong>MF</strong> stellen und manuell fokussieren.</p><h3>Fotoserie</h3><p><label>Anzahl <input id="count" type="number" min="1" max="1000" value="10"></label> <label>Pause (Sek.) <input id="delay" type="number" min="0" max="3600" value="2"></label></p><button class="start" onclick="seriesCommand('start')">Serie starten</button><button class="stop" onclick="seriesCommand('stop')">Serie stoppen</button><p id="seriesStatus">Serie bereit</p>''')
PAGE = PAGE.replace('loadCamera();</script></html>', '''async function seriesCommand(action){try{let r=await fetch('/series/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({count:Number(document.getElementById('count').value),delay:Number(document.getElementById('delay').value)})});let d=await r.json();if(!r.ok)throw Error(d.error);seriesUpdate()}catch(e){document.getElementById('seriesStatus').textContent=e.message}}
async function seriesUpdate(){try{let r=await fetch('/series/status',{cache:'no-store'}),s=await r.json();document.getElementById('seriesStatus').textContent=(s.active?'Läuft: ':'')+s.done+' / '+s.total+' · '+s.message}catch(e){document.getElementById('seriesStatus').textContent='Verbindung unterbrochen'}}
setInterval(seriesUpdate,1500);seriesUpdate();loadCamera();</script></html>''')
PAGE = PAGE.replace('</style>', '''input{font-size:18px;padding:8px;width:75px;border-radius:8px;border:1px solid #71869b} h1,h2,h3{letter-spacing:.02em} body{background:linear-gradient(150deg,#0c1728,#1b3150);min-height:100vh} button{cursor:pointer;background:#dce8f4;color:#14243a} button:active{transform:scale(.97)} hr{border:0;border-top:1px solid #526781;margin:30px 0} #status,#cammsg,#seriesStatus{background:#263e59;border-radius:10px;padding:12px} #preview{border-radius:12px}</style>''')
PAGE = PAGE.replace("async function seriesCommand(action){try{", "async function seriesCommand(action){if(action==='start' && previewOn)togglePreview();try{")
PAGE = PAGE.replace('<h3>Fotoserie</h3>', '<h3>Letzte Aufnahme</h3><img id="lastPhoto" style="width:100%;display:none;image-rendering:auto;border-radius:12px" alt="Vorschau der letzten Aufnahme"><p>Die Vorschau der RAW-Datei ist niedrig aufgelöst. Das Original bleibt auf der Speicherkarte.</p><h3>Fotoserie</h3>')
PAGE = PAGE.replace('Pause (Sek.)', 'Pause nach Aufnahme (Sek.)')
PAGE = PAGE.replace('setInterval(seriesUpdate,1500);seriesUpdate();loadCamera();', '''let lastVersion=0;async function lastPhotoUpdate(){try{let r=await fetch('/camera/last-status',{cache:'no-store'}),s=await r.json();if(s.version && s.version!==lastVersion){lastVersion=s.version;let img=document.getElementById('lastPhoto');img.src='/camera/last-photo?v='+s.version;img.style.display='block'}if(s.warning)document.getElementById('cammsg').textContent=s.warning}catch(e){}}setInterval(lastPhotoUpdate,2000);lastPhotoUpdate();setInterval(seriesUpdate,1500);seriesUpdate();loadCamera();''')
PAGE = PAGE.replace("async function cameraAction(action,value,key=''){let msg=", "let cameraActionBusy=false;async function cameraAction(action,value,key=''){if(cameraActionBusy)return;cameraActionBusy=true;let msg=")
PAGE = PAGE.replace("msg.textContent='Kamera: '+e.message}}\nfunction togglePreview", "msg.textContent='Kamera: '+e.message}finally{cameraActionBusy=false}}\nfunction togglePreview")
PAGE = PAGE.replace('<h3>Fotoserie</h3>', '''<h3>RAW in voller Auflösung</h3><p>Die letzte Aufnahme von der Kamerakarte auf den Pi kopieren und eine große JPEG-Ansicht bereitstellen.</p><button onclick="downloadRaw()">Letzte CR2 laden</button><p id="rawStatus"></p><p><a id="rawLink" style="display:none;color:#a8e8d1">CR2 herunterladen</a></p><p><a id="largeLink" target="_blank" style="display:none;color:#a8e8d1">Große JPEG-Ansicht öffnen und zoomen</a></p><h3>Fotoserie</h3>''')
PAGE = PAGE.replace('setInterval(seriesUpdate,1500);seriesUpdate();loadCamera();', '''async function downloadRaw(){try{let r=await fetch('/camera/raw-download',{method:'POST'}),d=await r.json();if(!r.ok)throw Error(d.error);rawUpdate()}catch(e){document.getElementById('rawStatus').textContent=e.message}} async function rawUpdate(){try{let r=await fetch('/camera/raw-status',{cache:'no-store'}),d=await r.json();document.getElementById('rawStatus').textContent=d.message;if(d.name){let a=document.getElementById('rawLink');a.href='/camera/raw-file?name='+encodeURIComponent(d.name);a.download=d.name;a.style.display='inline'}if(d.name&&d.preview){let a=document.getElementById('largeLink');a.href='/camera/raw-preview?name='+encodeURIComponent(d.name);a.style.display='inline'}}catch(e){}}setInterval(rawUpdate,2000);rawUpdate();setInterval(seriesUpdate,1500);seriesUpdate();loadCamera();''')
class Handler(http.server.BaseHTTPRequestHandler):
    def send(self, code, data, typ):
        self.send_response(code); self.send_header('Content-Type',typ); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        global last_visit
        if self.path=='/': self.send(200,PAGE.encode(),'text/html; charset=utf-8')
        elif self.path=='/series/status':
            with series_lock: data=json.dumps(series).encode()
            self.send(200,data,'application/json')
        elif self.path=='/camera/settings':
            try: self.send(200,json.dumps(camera_settings()).encode(),'application/json')
            except Exception as e: self.send(503,json.dumps({'error':str(e)}).encode(),'application/json')
        elif self.path=='/camera/last-status': self.send(200,json.dumps(last_photo).encode(),'application/json')
        elif self.path=='/camera/raw-status':
            with raw_lock: data=json.dumps(raw_job).encode()
            self.send(200,data,'application/json')
        elif self.path.startswith('/camera/raw-file?') or self.path.startswith('/camera/raw-preview?'):
            from urllib.parse import urlparse, parse_qs
            name=parse_qs(urlparse(self.path).query).get('name',[''])[0]
            if not re.fullmatch(r'[0-9]+_[A-Za-z0-9_.-]+\.CR2',name,re.I): return self.send(400,b'','text/plain')
            is_preview=self.path.startswith('/camera/raw-preview?')
            path=os.path.join('/home/david/startracker/aufnahmen',name+('.jpg' if is_preview else ''))
            try:
                self.send_response(200); self.send_header('Content-Type','image/jpeg' if is_preview else 'application/octet-stream'); self.send_header('Content-Length',str(os.path.getsize(path)))
                if not is_preview: self.send_header('Content-Disposition','attachment; filename="'+name+'"')
                self.end_headers()
                with open(path,'rb') as f:
                    while True:
                        chunk=f.read(256*1024)
                        if not chunk: break
                        self.wfile.write(chunk)
            except OSError: pass
        elif self.path.startswith('/camera/last-photo'):
            try:
                with open('/home/david/startracker/last-photo.jpg','rb') as f: self.send(200,f.read(),'image/jpeg')
            except OSError: self.send(404,b'','text/plain')
        elif self.path=='/camera/preview':
            try:
                with series_lock:
                    if series['active']: raise RuntimeError('Vorschau während Fotoserie pausiert')
                data=camera_command('--capture-preview','--stdout')
                if not data.startswith(b'\xff\xd8'): raise RuntimeError('Kein Vorschaubild empfangen')
                self.send(200,data,'image/jpeg')
            except Exception as e: self.send(503,json.dumps({'error':str(e)}).encode(),'application/json')
        elif self.path=='/status':
            with lock: last_visit=time.monotonic(); data=json.dumps(state).encode()
            self.send(200,data,'application/json')
        else: self.send(404,b'', 'text/plain')
    def do_POST(self):
        global last_visit
        if self.path=='/camera/raw-download':
            try:
                with series_lock:
                    if series['active']: raise ValueError('Fotoserie läuft; bitte zuerst beenden')
                with raw_lock:
                    if raw_job['state']=='läuft': raise ValueError('Ein Download läuft bereits')
                    folder,name=last_capture['folder'],last_capture['name']
                    if not folder or not name: raise ValueError('Bitte zuerst ein Foto über die Oberfläche auslösen')
                    raw_job.update(state='läuft',message='Download startet …',name='',preview=False)
                threading.Thread(target=download_raw,args=(folder,name),daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path in ('/series/start','/series/stop'):
            try:
                length=int(self.headers.get('Content-Length','0'))
                if length>512: raise ValueError('Anfrage zu groß')
                data=json.loads(self.rfile.read(length) or b'{}')
                if self.path=='/series/stop': series_stop.set()
                else:
                    count=data.get('count'); delay=data.get('delay')
                    if type(count)!=int or not 1<=count<=1000 or type(delay) not in (int,float) or not 0<=delay<=3600: raise ValueError('Anzahl 1–1000 und Pause 0–3600 Sekunden eingeben')
                    with series_lock:
                        if series['active']: raise ValueError('Eine Serie läuft bereits')
                        series_stop.clear(); series.update(active=True,done=0,total=count,message='Startet')
                    threading.Thread(target=run_series,args=(count,delay),daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path.startswith('/camera/'):
            try:
                with series_lock:
                    if series['active']: raise RuntimeError('Fotoserie läuft; zuerst stoppen')
                length=int(self.headers.get('Content-Length','0'))
                if length>512: raise ValueError('Anfrage zu groß')
                data=json.loads(self.rfile.read(length) or b'{}'); value=data.get('value',''); key=data.get('key','')
                if self.path=='/camera/setting' and key in CAMERA_FIELDS and isinstance(value,str) and len(value)<100: camera_command('--set-config',key+'='+value)
                elif self.path=='/camera/focus' and value in ('Near 1','Far 1'): camera_command('--set-config','viewfinder=1','--set-config','manualfocusdrive='+value)
                elif self.path=='/camera/autofocus': camera_command('--set-config','viewfinder=1','--set-config','autofocusdrive=1')
                elif self.path=='/camera/capture': take_photo()
                else: raise ValueError('Unbekannter Befehl')
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(503,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path not in ('/start','/stop'): return self.send(404,b'','text/plain')
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length>100: return self.send(400,b'','text/plain')
            data=json.loads(self.rfile.read(length) or b'{}'); direction=data.get('richtung','0'); speed=data.get('speed','0')
            if direction not in ('0','1') or speed not in ('0','1'): raise ValueError()
            with lock:
                if ser is None or state['verbindung'] != 'verbunden': return self.send(503,b'Arduino nicht verbunden','text/plain')
                last_visit=time.monotonic(); ser.write(('G'+direction+speed+'\n' if self.path=='/start' else 'S\n').encode())
            self.send(200,b'OK','text/plain')
        except (ValueError,serial.SerialException,OSError): self.send(400,b'Fehler','text/plain')
threading.Thread(target=worker,daemon=True).start()
http.server.ThreadingHTTPServer(('0.0.0.0',8080),Handler).serve_forever()
