import http.server, json, os, serial, threading, time, subprocess, re, sys, signal, selectors, math, ssl
sys.path.insert(0, '/home/david/startracker/pythonlibs/usr/lib/python3/dist-packages')
import gphoto2 as gp
from liveview import LiveView
from experiments import PreviewRecorder

PORT = '/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A5069RR4-if00-port0'
lock = threading.Lock()
maintenance = threading.Event()
if hasattr(signal,'SIGUSR1'):
    signal.signal(signal.SIGUSR1, lambda *_: maintenance.set())
    signal.signal(signal.SIGUSR2, lambda *_: maintenance.clear())
state = {'motor': 'unbekannt', 'verbindung': 'getrennt'}
last_visit = 0
ser = None
phone_context = {'zeit_utc_ms': None, 'empfangen_monotonic': None, 'breite': None, 'laenge': None, 'standort_zeit_utc_ms': None, 'genauigkeit_m': None, 'quelle': None}
phone_lock = threading.Lock()
LOCATION_PATH = '/home/david/startracker/standort.json'
try:
    with open(LOCATION_PATH,encoding='utf-8') as f: saved_location=json.load(f)
    if (type(saved_location.get('breite')) in (int,float) and -90<=saved_location['breite']<=90
            and type(saved_location.get('laenge')) in (int,float) and -180<=saved_location['laenge']<=180):
        phone_context.update({k:saved_location.get(k) for k in ('breite','laenge','standort_zeit_utc_ms','genauigkeit_m','quelle')})
except (OSError,ValueError,TypeError,AttributeError): pass
cal_lock = threading.Lock()
cal_cancel = threading.Event()
cal_session = {'id': '', 'count': 0, 'busy': False, 'winkel': 0, 'brennweite': 0, 'message': 'Noch keine Aufnahmegruppe'}
move_state = {'id': 0, 'state': 'I', 'done': 0, 'target': 0}
motor_test_lock = threading.Lock()
motor_test_cancel = threading.Event()
motor_test = {'busy': False, 'impulse': 0, 'fertig': 0, 'message': 'Bereit'}
astro_lock = threading.Lock()
astro_job = {'busy': False, 'message': 'Noch keine Auswertung', 'result': None}
overlay_lock=threading.Lock()
overlay_job={'busy':False,'message':'Noch kein Bild vermessen','result':None,'gruppe':None,'typ':None,'id':None,'bild':None}
overlay_frame=None
OVERLAY_LAST='/home/david/startracker/overlay_letztes.json'
try:
    with open(OVERLAY_LAST,encoding='utf-8') as f: saved_overlay=json.load(f)
    if saved_overlay.get('typ')=='demo' and isinstance(saved_overlay.get('result'),dict):
        sid=saved_overlay.get('gruppe',''); name=saved_overlay['result'].get('bild','')
        if re.fullmatch(r'\d{19,22}',sid) and re.fullmatch(r'0[1-3]_[A-Za-z0-9_.-]+\.CR2',name,re.I):
            overlay_job.update(busy=False,message='Gespeichertes Bild vermessen',result=saved_overlay['result'],gruppe=sid,typ='demo',id=str(time.monotonic_ns()),bild=name)
except (OSError,ValueError,TypeError): pass
MOTOR_CONFIG_PATH = '/home/david/startracker/motor_config.json'
motor_config_lock = threading.Lock()
motor_config = {'microsteps': 32, 'gear_ratio': 101.25}
motor_config_error = None

def validate_motor_config(config):
    micro=config.get('microsteps'); gear=config.get('gear_ratio')
    if type(micro)!=int or micro not in (16,32,64): raise ValueError('Mikroschritte müssen 1/16, 1/32 oder 1/64 sein')
    if type(gear) not in (int,float) or not math.isfinite(gear) or not 1<=gear<=10000: raise ValueError('Übersetzung muss zwischen 1 und 10000 liegen')
    return {'microsteps':micro,'gear_ratio':gear}

def pulses_per_axis_turn(config):
    config=validate_motor_config(config)
    return 400*config['microsteps']*config['gear_ratio']

try:
    with open(MOTOR_CONFIG_PATH,encoding='utf-8') as f: motor_config=validate_motor_config(json.load(f))
except FileNotFoundError: pass
except (OSError,ValueError,TypeError) as e: motor_config_error=str(e)

def save_motor_config(changes):
    global motor_config, motor_config_error
    if not isinstance(changes,dict) or not changes or set(changes)-{'microsteps','gear_ratio'}: raise ValueError('Ungültige Motoreinstellung')
    with motor_config_lock:
        candidate=validate_motor_config({**motor_config,**changes})
        tmp=MOTOR_CONFIG_PATH+'.tmp'
        with open(tmp,'w',encoding='utf-8') as f: json.dump(candidate,f,ensure_ascii=False)
        os.replace(tmp,MOTOR_CONFIG_PATH)
        motor_config=candidate; motor_config_error=None
        return dict(candidate)
camera_lock = threading.Lock()
live_view = LiveView(camera_lock)
VIDEO_ROOT = '/home/david/startracker/videos'
TEST_ROOT = '/home/david/startracker/testreihen'
recorder = PreviewRecorder(live_view, VIDEO_ROOT)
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
        live_view.stop()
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
    if recorder.status()['active']: raise RuntimeError('Bitte zuerst die Videoaufnahme stoppen')
    live_view.stop()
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

def run_exposure_test(isos, speeds, sid):
    directory=os.path.join(TEST_ROOT,sid)
    manifest={'id':sid,'status':'laeuft','aufnahmen':[],'hinweis':'Aufnahmezeit ist der Ausloesebefehl, nicht die gemessene Belichtungsmitte; Nachfuehrung wird nicht automatisch gesteuert.'}
    original={}; restore_errors=[]
    def save():
        path=os.path.join(directory,'reihe.json')
        with open(path+'.tmp','w',encoding='utf-8') as f: json.dump(manifest,f,ensure_ascii=False,indent=2)
        os.replace(path+'.tmp',path)
    def current(key):
        output=camera_command('--get-config',key).decode('utf-8','replace')
        match=re.search(r'^Current: (.*)$',output,re.M)
        if not match: raise RuntimeError('Kameraeinstellung nicht lesbar: '+key)
        return match.group(1).strip()
    try:
        os.makedirs(directory,exist_ok=False)
        with shot_lock:
            settings=camera_settings()
            if any(value not in settings['iso']['choices'] for value in isos) or any(value not in settings['shutterspeed']['choices'] for value in speeds):
                raise ValueError('Auswahl passt nicht zu den aktuellen Kameraeinstellungen')
            original={'iso':settings['iso']['current'],'shutterspeed':settings['shutterspeed']['current']}
            fmt=current('imageformat')
            if fmt not in ('RAW','mRAW','sRAW'): raise ValueError('An der Kamera bitte ausschliesslich RAW einstellen')
            manifest.update(bildformat=fmt,blende=settings['aperture']['current'],urspruengliche_einstellungen=original)
            save()
            camera_command('--set-config','capturetarget=Memory card')
            for speed in speeds:
                for iso in isos:
                    if series_stop.is_set(): break
                    with series_lock: series['message']=f'ISO {iso}, {speed}: Kamera einstellen …'
                    camera_command('--set-config','iso='+iso,'--set-config','shutterspeed='+speed)
                    actual_iso=current('iso'); actual_speed=current('shutterspeed')
                    if actual_iso!=iso or actual_speed!=speed: raise RuntimeError('Kamera hat die gewaehlten Werte nicht uebernommen')
                    item={'iso':actual_iso,'belichtungszeit':actual_speed,'status':'ausloesen','ausloesebefehl_unix':time.time()}
                    manifest['aufnahmen'].append(item); save()
                    output=camera_command('--capture-image').decode('utf-8','replace')
                    match=re.search(r'New file is in location (.+) on the camera',output)
                    if not match: raise RuntimeError('Kamera hat keine Datei bestaetigt')
                    folder,name=match.group(1).rsplit('/',1)
                    if not name.lower().endswith('.cr2') or not re.fullmatch(r'[A-Za-z0-9_.-]+',name): raise ValueError('Kamera meldet keine CR2-Datei')
                    item.update(kamerapfad=folder+'/'+name,status='kopiere'); save()
                    remember_capture(folder,name)
                    filename=f"{len(manifest['aufnahmen']):03d}_{name}"; path=os.path.join(directory,filename)
                    with series_lock: series['message']=f'ISO {iso}, {speed}: CR2 wird kopiert …'
                    with camera_lock:
                        with open(path+'.part','wb') as out:
                            result=subprocess.run(['gphoto2','--folder',folder,'--get-file',name,'--stdout'],stdout=out,stderr=subprocess.PIPE,timeout=180)
                    if result.returncode or os.path.getsize(path+'.part')<1024: raise RuntimeError('CR2-Kopie fehlgeschlagen: '+result.stderr.decode('utf-8','replace'))
                    os.replace(path+'.part',path)
                    item.update(datei=filename,status='gespeichert',kopie_abgeschlossen_unix=time.time()); save()
                    with series_lock: series.update(done=len(manifest['aufnahmen']),message=f"{len(manifest['aufnahmen'])} von {series['total']} Fotos gespeichert")
                if series_stop.is_set(): break
            manifest['status']='abgebrochen' if series_stop.is_set() else 'fertig'
    except Exception as exc:
        manifest.update(status='fehler',fehler=str(exc))
    finally:
        for key,value in original.items():
            try: camera_command('--set-config',key+'='+value)
            except Exception as exc: restore_errors.append(key+': '+str(exc))
        if restore_errors: manifest['wiederherstellung_fehler']=restore_errors
        try:
            if os.path.isdir(directory): save()
        except OSError as exc: manifest.update(status='fehler',fehler='Metadaten nicht gespeichert: '+str(exc))
        with series_lock:
            series.update(active=False,message=('Fehler: '+manifest.get('fehler','') if manifest['status']=='fehler' else ('Abgebrochen' if manifest['status']=='abgebrochen' else 'Testreihe fertig')) + ('. Kameraeinstellungen pruefen!' if restore_errors else ''))

def calibration_capture(session_id, number, keep_busy=False):
    directory=os.path.join('/home/david/startracker/kalibrierungen',session_id)
    tracking_started=False
    try:
        with shot_lock:
            # Stop the tracker before exposure; there is no position feedback.
            with lock:
                if ser is not None: ser.write(b'S\n')
            config=camera_command('--get-config','imageformat').decode('utf-8','replace')
            match=re.search(r'^Current: (.*)$',config,re.M)
            if not match or match.group(1).strip() not in ('RAW','mRAW','sRAW'):
                raise ValueError('Bitte ein einzelnes RAW-Format an der Kamera einstellen')
            with cal_lock:
                track=bool(keep_busy and cal_session.get('tracking_during_exposure'))
                track_direction=cal_session.get('richtung','0')
            track_started=None
            if track:
                with lock:
                    if ser is None or state['verbindung']!='verbunden': raise RuntimeError('Keine Arduino-Verbindung für die Nachführung')
                    ser.write(('G'+track_direction+'0\n').encode()); tracking_started=True; track_started=time.time()
                time.sleep(.5)
            requested_system=time.time()
            with phone_lock:
                ctx=dict(phone_context)
                if ctx['zeit_utc_ms'] is not None:
                    ctx['zeit_utc_ms']+=int((time.monotonic()-ctx['empfangen_monotonic'])*1000)
                ctx.pop('empfangen_monotonic',None)
            try:
                result=camera_command('--set-config','capturetarget=Memory card','--capture-image').decode('utf-8','replace')
            finally:
                capture_command_end=time.time()
                if track:
                    with lock:
                        if ser is not None:
                            try:
                                ser.write(b'S\n'); tracking_started=False
                            except (serial.SerialException,OSError): pass
            match=re.search(r'New file is in location (.+) on the camera',result)
            if not match: raise RuntimeError('Kamera hat keine Aufnahme bestätigt. Objektiv auf MF stellen, Speicherkarte und Kamera prüfen.')
            folder,name=match.group(1).rsplit('/',1)
            if not name.lower().endswith('.cr2') or not re.fullmatch(r'[A-Za-z0-9_.-]+',name): raise ValueError('Keine CR2-Datei gemeldet')
            remember_capture(folder,name)
            dest=os.path.join(directory,f'{number:02d}_{name}')
            with camera_lock:
                with open(dest+'.part','wb') as out:
                    proc=subprocess.run(['gphoto2','--folder',folder,'--get-file',name,'--stdout'],stdout=out,stderr=subprocess.PIPE,timeout=180)
            if proc.returncode or os.path.getsize(dest+'.part')<1024: raise RuntimeError('CR2-Übertragung fehlgeschlagen: '+proc.stderr.decode('utf-8','replace'))
            os.replace(dest+'.part',dest)
            env=os.environ.copy(); env['PERL5LIB']='/home/david/startracker/exiftool/usr/share/perl5'
            info=subprocess.run(['perl','/home/david/startracker/exiftool/usr/bin/exiftool','-j','-DateTimeOriginal','-OffsetTimeOriginal','-ExposureTime','-FocalLength','-ISO',dest],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,timeout=30)
            try: exif=json.loads(info.stdout)[0] if info.returncode==0 else {}
            except (ValueError,IndexError): exif={}
            with cal_lock:
                meta={'datei':os.path.basename(dest),'kamerapfad':folder+'/'+name,'nummer':number,'sollwinkel_grad':(number-1)*cal_session['winkel'],'winkel_gemessen':False,'brennweite_eingabe_mm':cal_session['brennweite'],'ausloesebefehl_system_unix':requested_system,'handy_referenz':ctx,'exif':exif,'motorimpulse_seit_start':cal_session.get('motorimpulse',None),'impulse_pro_umdrehung':cal_session.get('impulse_pro_umdrehung',None)}
                meta.update(nachfuehrung_angefordert_waehrend_aufnahme=track,nachfuehrung_start_unix=track_started,aufnahmebefehl_ende_unix=capture_command_end,belichtungsbeginn_exakt_gemessen=False)
                if meta['motorimpulse_seit_start'] is not None and meta['impulse_pro_umdrehung']:
                    meta['berechneter_winkel_grad']=360*meta['motorimpulse_seit_start']/meta['impulse_pro_umdrehung']
                    meta['richtung']=cal_session.get('richtung')
                    meta['mikroschritte']=cal_session.get('mikroschritte')
                    meta['uebersetzung']=cal_session.get('uebersetzung')
                with open(os.path.join(directory,f'{number:02d}_daten.json'),'w',encoding='utf-8') as f: json.dump(meta,f,indent=2,ensure_ascii=False)
                cal_session['count']=number
                cal_session['message']='Drei Bilder gespeichert' if number==3 else 'Bild gespeichert. Achse vorsichtig zur nächsten Position drehen; danach nächste Aufnahme starten.'
            return True
    except Exception as e:
        with cal_lock: cal_session['message']='Fehler: '+str(e)
        return False
    finally:
        if tracking_started:
            with lock:
                if ser is not None:
                    try: ser.write(b'S\n')
                    except (serial.SerialException,OSError): pass
        if not keep_busy:
            with cal_lock: cal_session['busy']=False

def calibration_auto(sid, step_count, direction):
    completed=False
    try:
        for number in range(1,4):
            if cal_cancel.is_set(): raise RuntimeError('Vom Benutzer gestoppt')
            if number>1:
                with cal_lock: cal_session['message']=f'Fahre zu Position {number}; dabei beobachten'
                ident=(time.monotonic_ns()//1000)%4000000000+1
                with lock:
                    if ser is None or state['verbindung']!='verbunden' or state['motor']!='aus': raise RuntimeError('Arduino nicht bereit oder Motor läuft')
                    move_state.update(id=0,state='I',done=0,target=0)
                    ser.write(f'M{direction},{step_count},{ident}\n'.encode())
                deadline=time.monotonic()+max(15,step_count/500*1.5+10)
                while True:
                    time.sleep(.2)
                    if cal_cancel.is_set(): raise RuntimeError('Vom Benutzer gestoppt; Achsposition prüfen')
                    with lock:
                        snapshot=dict(move_state); connected=state['verbindung']
                    if connected=='getrennt': raise RuntimeError('Arduino-Verbindung getrennt; Position unbekannt')
                    if snapshot['id']==ident:
                        with cal_lock: cal_session['message']=f"Fahrt {snapshot['done']} / {step_count} Impulse"
                        if snapshot['state']=='D':
                            if snapshot['done']!=step_count: raise RuntimeError('Fahrt unvollständig; Position unbekannt')
                            break
                        if snapshot['state']=='A': raise RuntimeError('Fahrt abgebrochen; Position unbekannt')
                    if time.monotonic()>deadline: raise RuntimeError('Keine vollständige Fahrbestätigung vom Arduino')
                with cal_lock: cal_session['motorimpulse']+=step_count
                time.sleep(2)
            with cal_lock: cal_session['message']=f'Foto {number} wird aufgenommen und kopiert …'
            if not calibration_capture(sid,number,keep_busy=True): return
        with cal_lock: cal_session['message']='Drei Fotos und berechnete Winkel gespeichert'
        completed=True
    except Exception as e:
        with cal_lock: cal_session['message']='Abgebrochen: '+str(e)
    finally:
        with lock:
            if ser is not None:
                try: ser.write(b'S\n')
                except (serial.SerialException,OSError): pass
        with cal_lock: cal_session['busy']=False
        if completed:
            with phone_lock: lat=phone_context['breite']; lon=phone_context['laenge']
            with astro_lock:
                if lat is not None and lon is not None and not astro_job['busy']:
                    astro_job.update(busy=True,message='Automatische Auswertung startet …',result=None)
                    threading.Thread(target=run_astro,args=('gruppe',os.path.join('/home/david/startracker/kalibrierungen',sid),lat,lon),daemon=True).start()
                elif lat is None or lon is None:
                    astro_job.update(message='Bitte Standort speichern und die Gruppe auswerten')

def run_astro(mode,path,latitude=None,longitude=None,model=None):
    try:
        args=['/home/david/startracker/astro-env/bin/python','/home/david/startracker/astro/pi_analyse.py',mode,path]
        if mode=='gruppe': args.extend([str(latitude),str(longitude)])
        else: args.append(model)
        env=os.environ.copy(); env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
        process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1,env=env)
        timeout=threading.Timer(240,lambda:process.kill() if process.poll() is None else None); timeout.daemon=True; timeout.start()
        for line in process.stdout:
            try: msg=json.loads(line)
            except ValueError: continue
            with astro_lock:
                if 'stage' in msg: astro_job['message']=msg['stage']
                if 'result' in msg: astro_job.update(result=msg['result'],message='Auswertung abgeschlossen – vorläufig')
                if 'error' in msg: astro_job['message']='Fehler: '+msg['error']
        code=process.wait()
        timeout.cancel()
        if code:
            with astro_lock:
                if not astro_job['message'].startswith('Fehler:'): astro_job['message']='Auswertung fehlgeschlagen (Code '+str(code)+')'
    except Exception as e:
        with astro_lock: astro_job['message']='Fehler: '+str(e)
    finally:
        with astro_lock: astro_job['busy']=False

def run_demo_overlay(sid,name):
    try:
        folder=os.path.join('/home/david/startracker/kalibrierungen',sid)
        env=os.environ.copy(); env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
        proc=subprocess.run(['/home/david/startracker/astro-env/bin/python','/home/david/startracker/astro/overlay_bild.py',os.path.join(folder,name),os.path.join(folder,'polmodell.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180,env=env)
        data=json.loads(proc.stdout.decode('utf-8'))
        if proc.returncode or 'result' not in data: raise RuntimeError(data.get('error','Bild nicht erkannt'))
        with overlay_lock:
            overlay_job.update(message='Gespeichertes Bild vermessen',result=data['result'])
            saved=dict(overlay_job)
        try:
            tmp=OVERLAY_LAST+'.tmp'
            with open(tmp,'w',encoding='utf-8') as f: json.dump(saved,f,ensure_ascii=False)
            os.replace(tmp,OVERLAY_LAST)
        except OSError: pass
    except subprocess.TimeoutExpired:
        with overlay_lock: overlay_job.update(message='Kein Sternmuster innerhalb von 3 Minuten erkannt. Fokus und ausreichend Sterne pruefen.',result=None)
    except Exception as e:
        with overlay_lock: overlay_job.update(message='Fehler: '+str(e),result=None)
    finally:
        with overlay_lock: overlay_job['busy']=False

def run_live_overlay(sid,frame,phone_ms):
    import tempfile
    try:
        folder=os.path.join('/home/david/startracker/kalibrierungen',sid)
        with tempfile.TemporaryDirectory(prefix='startracker_live_') as td:
            image=os.path.join(td,'01_live.jpg')
            with open(image,'wb') as f: f.write(frame)
            with open(os.path.join(td,'01_daten.json'),'w',encoding='utf-8') as f: json.dump({'handy_referenz':{'zeit_utc_ms':phone_ms}},f)
            env=os.environ.copy(); env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
            proc=subprocess.run(['/home/david/startracker/astro-env/bin/python','/home/david/startracker/astro/overlay_bild.py',image,os.path.join(folder,'polmodell.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180,env=env)
            data=json.loads(proc.stdout.decode('utf-8'))
            if proc.returncode or 'result' not in data: raise RuntimeError(data.get('error','Bild nicht erkannt'))
            with overlay_lock: overlay_job.update(message='Live-Momentaufnahme vermessen; nicht fortlaufend',result=data['result'])
    except subprocess.TimeoutExpired:
        with overlay_lock: overlay_job.update(message='Kein Sternmuster innerhalb von 3 Minuten erkannt. Fokus und ausreichend Sterne pruefen.',result=None)
    except Exception as e:
        with overlay_lock: overlay_job.update(message='Fehler: '+str(e),result=None)
    finally:
        with overlay_lock: overlay_job['busy']=False

def capture_astro_check(sid,model):
    try:
        if not calibration_capture(sid,1,keep_busy=True):
            with cal_lock: message=cal_session['message']
            with astro_lock: astro_job.update(busy=False,message=message)
            return
        folder=os.path.join('/home/david/startracker/kalibrierungen',sid)
        files=[f for f in os.listdir(folder) if re.fullmatch(r'01_[A-Za-z0-9_.-]+\.CR2',f,re.I)]
        if len(files)!=1: raise RuntimeError('Nachkontrollbild nicht eindeutig gefunden')
        with astro_lock: astro_job['message']='Nachkontrollbild gespeichert; Auswertung startet …'
        run_astro('einzel',os.path.join(folder,files[0]),model=model)
    except Exception as e:
        with astro_lock: astro_job.update(busy=False,message='Fehler: '+str(e))
    finally:
        with cal_lock: cal_session['busy']=False

def run_motor_test(steps, direction):
    try:
        ident=(time.monotonic_ns()//1000)%4000000000+1
        with lock:
            if ser is None or state['verbindung']!='verbunden' or state['motor']!='aus':
                raise RuntimeError('Arduino nicht bereit; Motor muss stehen')
            ser.reset_input_buffer(); ser.write(b'V\n')
            if ser.readline().strip()!=b'VER,1': raise RuntimeError('Arduino-Firmware unterstützt den Test nicht')
            move_state.update(id=0,state='I',done=0,target=0)
            ser.write(f'M{direction},{steps},{ident}\n'.encode())
        deadline=time.monotonic()+max(15,steps/500*1.5+10)
        while True:
            time.sleep(.2)
            if motor_test_cancel.is_set(): raise RuntimeError('Vom Benutzer gestoppt')
            with lock:
                snapshot=dict(move_state); connected=state['verbindung']
            if connected=='getrennt': raise RuntimeError('Arduino-Verbindung getrennt')
            if snapshot['id']==ident:
                with motor_test_lock:
                    motor_test.update(fertig=snapshot['done'],message=f"{snapshot['done']} / {steps} Impulse")
                if snapshot['state']=='D':
                    if snapshot['done']!=steps: raise RuntimeError('Fahrt unvollständig')
                    with motor_test_lock: motor_test['message']='Test beendet. Motorumdrehungen ablesen.'
                    return
                if snapshot['state']=='A': raise RuntimeError('Fahrt abgebrochen')
            if time.monotonic()>deadline: raise RuntimeError('Keine vollständige Bestätigung vom Arduino')
    except Exception as e:
        with motor_test_lock: motor_test['message']='Abgebrochen: '+str(e)
    finally:
        with lock:
            if ser is not None:
                try: ser.write(b'S\n')
                except (serial.SerialException,OSError): pass
        with motor_test_lock: motor_test['busy']=False
        with cal_lock: cal_session['busy']=False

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
            if maintenance.is_set():
                with lock:
                    if ser is not None: ser.close(); ser=None
                    state.update(motor='unbekannt',verbindung='Wartung')
                time.sleep(.1)
                continue
            if ser is None:
                ser = serial.Serial(PORT, 9600, timeout=0.3, write_timeout=1)
                time.sleep(2)
                ser.reset_input_buffer()
                ser.write(b'S\n')
            with lock:
                # The Pi, not a browser tab, maintains the Arduino watchdog.
                ser.write(b'H\n')
                result = ser.readline().decode('ascii', 'ignore').strip()
                match=re.fullmatch(r'([MDA]),(\d+),(\d+),(\d+)',result)
                if match:
                    mode,mid,done,target=match.groups()
                    move_state.update(state=mode,id=int(mid),done=int(done),target=int(target))
                    state.update(motor='läuft' if mode=='M' else 'aus',verbindung='verbunden')
                elif result in ('RUN', 'STOP'):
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
PAGE = PAGE.replace('<hr><h2>📷 Kamera</h2>', '''<hr><h2>Standort und Uhrzeit</h2><p id="contextmsg">Handyzeit wird übertragen …</p><p><label>Breitengrad <input id="lat" type="number" step="any" style="width:120px"></label></p><p><label>Längengrad <input id="lon" type="number" step="any" style="width:120px"></label></p><button onclick="sendLocation()">Standort übernehmen</button><button onclick="getLocation()">Handy-Standort abfragen</button><p>Die automatische Standortabfrage benötigt HTTPS und eine Standortfreigabe. Bei diesem WLAN ohne HTTPS bitte die Koordinaten von Hand eingeben. Die Handyzeit wird als Referenz für die Anwendung übertragen; die Systemuhr wird nicht verändert.</p><script>async function syncPhone(data){let r=await fetch('/context',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.assign({zeit_utc_ms:Date.now()},data||{}))});if(!r.ok)throw Error('Übertragung fehlgeschlagen');document.getElementById('contextmsg').textContent='Handyzeit übertragen'+(data?' · Standort übernommen':'')}function sendLocation(){let a=document.getElementById('lat').value,b=document.getElementById('lon').value;if(a===''||b===''){document.getElementById('contextmsg').textContent='Bitte beide Koordinaten eingeben';return}syncPhone({breite:Number(a),laenge:Number(b)}).catch(e=>document.getElementById('contextmsg').textContent=e.message)}function getLocation(){if(!window.isSecureContext||!navigator.geolocation){document.getElementById('contextmsg').textContent='Standortzugriff erfordert HTTPS; bitte Koordinaten eingeben';return}navigator.geolocation.getCurrentPosition(p=>{document.getElementById('lat').value=p.coords.latitude;document.getElementById('lon').value=p.coords.longitude;sendLocation()},e=>document.getElementById('contextmsg').textContent=e.message)}syncPhone().catch(e=>document.getElementById('contextmsg').textContent=e.message);</script><hr><h2>📷 Kamera</h2>''')
PAGE = PAGE.replace('<h3>Fotoserie</h3>', '''<h3>Drei Bilder für Polausrichtung</h3><p>Test: Achse zwischen den Bildern selbst verstellen und stoppen. Die Gradangabe ist nur ein Plan; die Bewegung wird weder automatisch gefahren noch gemessen.</p><p><label>Geplanter Abstand <select id="calAngle"><option value="10">10°</option><option value="20">20°</option><option value="5">5°</option><option value="15">15°</option></select></label></p><p><label>Brennweite in mm <input id="calFocal" type="number" min="1" max="2000" value="150"></label></p><button onclick="calAction('new')">Neue Gruppe</button><button class="start" onclick="calAction('capture')">Nächstes Foto aufnehmen</button><p id="calStatus">Lade …</p><p id="calFiles"></p><script>async function calAction(action){try{if(previewOn)togglePreview();let r=await fetch('/calibration/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({winkel:Number(document.getElementById('calAngle').value),brennweite:Number(document.getElementById('calFocal').value)})});let d=await r.json();if(!r.ok)throw Error(d.error);calUpdate()}catch(e){document.getElementById('calStatus').textContent=e.message}}async function calUpdate(){try{let r=await fetch('/calibration/status'),d=await r.json();document.getElementById('calStatus').textContent=d.count+' / 3 · '+d.message;let p=document.getElementById('calFiles');p.replaceChildren();for(let x of d.files){let a=document.createElement('a');a.textContent=x;a.href='/calibration/file?id='+encodeURIComponent(d.id)+'&name='+encodeURIComponent(x);a.style.color='#a8e8d1';p.append(a,document.createElement('br'))}}catch(e){}}setInterval(calUpdate,2000);calUpdate();</script><h3>Fotoserie</h3>''')
PAGE = PAGE.replace('Test: Achse zwischen den Bildern selbst verstellen und stoppen. Die Gradangabe ist nur ein Plan; die Bewegung wird weder automatisch gefahren noch gemessen.', 'Manuell: Achse zwischen den Bildern selbst verstellen und stoppen. Für die automatische Serie unten sind gemessene Impulse pro Umdrehung erforderlich.')
PAGE = PAGE.replace('<p id="calStatus">', '''<h4>Automatische Serie</h4><p>Trage die gemessene Zahl der Schrittimpulse für eine vollständige Umdrehung der Trackerachse ein. Die Position wird nicht gemessen; die Achse hat keine bekannten Endschalter.</p><p><label>Impulse pro Achsumdrehung <input id="calSteps" type="number" min="1000" max="7000000" style="width:140px" placeholder="erforderlich"></label></p><p><label><input id="calConfirm" type="checkbox" style="width:auto"> Impulse und freien Weg für beide Fahrten geprüft</label></p><button class="start" onclick="calAuto()">3 Fotos automatisch</button><button class="stop" onclick="calStop()">Serie stoppen</button><script>async function calAuto(){try{if(previewOn)togglePreview();let v=document.getElementById('calSteps').value;let r=await fetch('/calibration/auto',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({impulse:Number(v),bestaetigt:document.getElementById('calConfirm').checked,richtung:document.getElementById('dir').value})});let d=await r.json();if(!r.ok)throw Error(d.error);calUpdate()}catch(e){document.getElementById('calStatus').textContent=e.message}}async function calStop(){await fetch('/calibration/stop',{method:'POST'});calUpdate()}</script><p id="calStatus">''')
PAGE = PAGE.replace('<hr><h2>Standort und Uhrzeit</h2>', '''<hr><h2>Motor: eine Umdrehung testen</h2><p>Beim 0,9°-Motor ergeben 400 Vollschritte eine Umdrehung der <strong>Motorwelle</strong>. Vergleiche die Bewegung mit einer Markierung an der Motorwelle.</p><table><tr><th>Test</th><th>Impulse</th><th>Erwartung</th></tr><tr><td>1/16</td><td>6.400</td><td>1 Motorumdrehung</td></tr><tr><td>1/32</td><td>12.800</td><td>1 Motorumdrehung</td></tr><tr><td>1/64</td><td>25.600</td><td>1 Motorumdrehung</td></tr></table><p>Die Auswahl sendet nur die Impulszahl. Sie ändert keine Jumper und misst die Bewegung nicht. Dreht der Motor mehr oder weniger als einmal, stimmt die tatsächliche Mikroschritt-Einstellung nicht mit dem ausgewählten Test überein.</p><p><label>Test <select id="motorMicro"><option value="16">1/16 · 6.400</option><option value="32">1/32 · 12.800</option><option value="64">1/64 · 25.600</option></select></label></p><button class="start" onclick="motorTest('start')">Eine Motorumdrehung testen</button><button class="stop" onclick="motorTest('stop')">Test stoppen</button><p id="motorTestStatus">Test bereit</p><p>Jumper nur bei getrennter 12-V- und USB-Versorgung umstecken. Während des Tests freien Weg überwachen und diese Seite geöffnet lassen.</p><script>async function motorTest(action){try{let r=await fetch('/motor-test/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({micro:Number(document.getElementById('motorMicro').value),richtung:document.getElementById('dir').value})});let d=await r.json();if(!r.ok)throw Error(d.error);motorTestUpdate()}catch(e){document.getElementById('motorTestStatus').textContent=e.message}}async function motorTestUpdate(){try{let r=await fetch('/motor-test/status',{cache:'no-store'}),d=await r.json();document.getElementById('motorTestStatus').textContent=d.message}catch(e){}}setInterval(motorTestUpdate,1000);motorTestUpdate();</script><hr><h2>Standort und Uhrzeit</h2>''')
PAGE = PAGE.replace('<select id="motorMicro">', '<select id="motorMicro" disabled onchange="saveMotorConfig({microsteps:Number(this.value)}).catch(showMotorConfigError)">')
PAGE = PAGE.replace('Trage die gemessene Zahl der Schrittimpulse für eine vollständige Umdrehung der Trackerachse ein. Die Position wird nicht gemessen; die Achse hat keine bekannten Endschalter.', 'Die Impulse werden aus der oben gespeicherten Mikroschritt-Einstellung und der Tracker-Übersetzung berechnet. Die Position wird nicht gemessen; die Achse hat keine bekannten Endschalter.')
PAGE = PAGE.replace('<label>Impulse pro Achsumdrehung <input id="calSteps" type="number" min="1000" max="7000000" style="width:140px" placeholder="erforderlich"></label>', '<label>Tracker-Übersetzung <input id="calGear" type="number" min="1" max="10000" step="any" value="101.25" style="width:140px" disabled onchange="saveMotorConfig({gear_ratio:Number(this.value)}).catch(showMotorConfigError)"> : 1</label><br><small>101,25:1 ist die bisherige Annahme – bitte prüfen.</small><br><span id="motorConfigStatus">Einstellung wird geladen …</span>')
PAGE = PAGE.replace('Impulse und freien Weg für beide Fahrten geprüft', 'Mikroschritte, Übersetzung und freien Weg für beide Fahrten geprüft')
PAGE = PAGE.replace("let v=document.getElementById('calSteps').value;let r=await fetch('/calibration/auto'", "let c=await saveMotorConfig({microsteps:Number(document.getElementById('motorMicro').value),gear_ratio:Number(document.getElementById('calGear').value)});let r=await fetch('/calibration/auto'")
PAGE = PAGE.replace("impulse:Number(v),bestaetigt:", "konfiguration_version:2,microsteps:c.microsteps,gear_ratio:c.gear_ratio,bestaetigt:")
PAGE = PAGE.replace("async function motorTest(action){try{", "async function motorTest(action){try{if(action==='start'&&!window.motorConfigReady)throw Error('Motoreinstellungen werden noch geladen');")
PAGE = PAGE.replace('</html>', '''<script>window.motorConfigReady=false;function showMotorConfigError(e){document.getElementById('motorConfigStatus').textContent='Einstellung: '+e.message}function showMotorConfig(c){document.getElementById('motorMicro').value=String(c.microsteps);document.getElementById('calGear').value=c.gear_ratio;document.getElementById('motorConfigStatus').textContent='Gespeichert: 1/'+c.microsteps+' · '+(400*c.microsteps*c.gear_ratio).toLocaleString('de-DE')+' Impulse pro Trackerumdrehung'}async function saveMotorConfig(changes){if(!window.motorConfigReady)throw Error('Motoreinstellungen werden noch geladen');let r=await fetch('/motor-config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(changes)}),d=await r.json();if(!r.ok)throw Error(d.error);showMotorConfig(d);return d}async function loadMotorConfig(){try{let r=await fetch('/motor-config',{cache:'no-store'}),d=await r.json();if(!r.ok||d.error)throw Error(d.error||'Nicht verfügbar');showMotorConfig(d);window.motorConfigReady=true;document.getElementById('motorMicro').disabled=false;document.getElementById('calGear').disabled=false}catch(e){showMotorConfigError(e)}}loadMotorConfig();</script></html>''')
PAGE = PAGE.replace('Der Motor stoppt, wenn diese Seite nicht mehr regelmäßig verbunden ist.', 'Motor und Aufnahmen laufen weiter, wenn das Handy getrennt wird. Zum Stoppen erneut verbinden und Motor stoppen wählen.')
PAGE = PAGE.replace('Der Motor stoppt, wenn diese Seite nicht mehr regelmäßig verbunden ist', 'Motor und Aufnahmen laufen auch ohne Handyverbindung weiter')
PAGE = PAGE.replace('Während des Tests freien Weg überwachen und diese Seite geöffnet lassen.', 'Während des Tests den freien Weg überwachen. Zum Stoppen erneut verbinden.')
PAGE = PAGE.replace('</html>', '''<style>
:root{color-scheme:dark;--bg:#08111f;--panel:#111f32;--line:#30445d;--text:#e9f1fb;--muted:#aec0d2;--mint:#83e5c4;--red:#ff8c91}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{max-width:760px;margin:0 auto;padding:24px 18px 80px;background:radial-gradient(ellipse at 75% 0%,#1d3556 0%,var(--bg) 48%) fixed;color:var(--text);font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
h1{font-size:clamp(28px,6vw,42px);letter-spacing:-.04em;margin:8px 0 16px}h2{font-size:23px;margin:0 0 16px;letter-spacing:-.02em}h3{font-size:19px;margin:30px 0 10px;color:#c5f7e6}h4{font-size:16px;margin:24px 0 8px}p{color:var(--muted);margin:12px 0;line-height:1.55}strong,label{color:var(--text)}small{color:var(--muted)}
.st-nav{display:flex;gap:8px;overflow-x:auto;padding:2px 0 18px;scrollbar-width:none}.st-nav a{color:#d5e7f6;text-decoration:none;background:#1a2c41;border:1px solid var(--line);border-radius:999px;padding:8px 14px;white-space:nowrap;font-size:14px}.st-section{background:rgba(17,31,50,.92);border:1px solid var(--line);border-radius:20px;padding:20px;margin:16px 0;box-shadow:0 12px 36px #0003;scroll-margin-top:16px}.st-section hr{display:none}
button{font:600 15px/1.2 system-ui;min-height:48px;padding:13px 17px;margin:4px 5px 4px 0;background:#263d56;color:var(--text);border:1px solid #48627c;border-radius:12px;cursor:pointer}button.start{background:var(--mint);border-color:var(--mint);color:#08251d}button.stop{background:#522c39;border-color:#a75766;color:#ffd9dc}button:active{transform:scale(.97)}button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid #a7e9ff;outline-offset:2px}
select,input{font:inherit;color:var(--text);background:#0b192a;border:1px solid #48627c;border-radius:10px;padding:10px;max-width:100%;min-height:44px}input[type=checkbox]{min-height:0;width:20px!important;height:20px;vertical-align:middle;accent-color:var(--mint)}table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:9px 5px;border-bottom:1px solid var(--line)}th{color:var(--muted)}img{max-width:100%;border-radius:14px}#status,#cammsg,#seriesStatus,#calStatus,#motorTestStatus,#contextmsg{background:#1b334d;border:1px solid #395c78;border-radius:12px;padding:11px 14px;color:#e5f5ff}a{color:#a7e8d1}hr{border:0;border-top:1px solid var(--line);margin:28px 0}
@media(max-width:480px){body{padding:18px 12px 70px}.st-section{padding:16px}button{font-size:14px}table{font-size:12px}th,td{padding:8px 3px}}
</style><script>document.addEventListener('DOMContentLoaded',()=>{const title=document.querySelector('h1');if(!title)return;const nav=document.createElement('nav');nav.className='st-nav';nav.setAttribute('aria-label','Bereiche');const motor=document.createElement('section');motor.className='st-section';motor.id='motor';title.after(motor);while(motor.nextSibling&&!(motor.nextSibling.nodeType===1&&motor.nextSibling.tagName==='HR'))motor.append(motor.nextSibling);const headings=Array.from(document.querySelectorAll('body > hr + h2'));headings.forEach((h,i)=>{const hr=h.previousElementSibling;const section=document.createElement('section');section.className='st-section';section.id='bereich-'+i;hr.replaceWith(section);section.append(h);while(section.nextSibling&&!(section.nextSibling.nodeType===1&&section.nextSibling.tagName==='HR'))section.append(section.nextSibling)});const sections=[motor,...document.querySelectorAll('body > .st-section:not(#motor)')];sections.forEach(s=>{const a=document.createElement('a');a.href='#'+s.id;a.textContent=s===motor?'Motor':(s.querySelector('h2')?.textContent||'Bereich');nav.append(a)});title.after(nav)});</script></html>''')
PAGE = PAGE.replace('</html>', '<style>.st-nav{position:sticky;top:0;z-index:50;margin:0 -8px;padding:10px 8px;background:rgba(8,17,31,.96);border-bottom:1px solid #30445d;backdrop-filter:blur(8px)}</style></html>')
PAGE = re.sub(r'<h2>Standort und Uhrzeit</h2>.*?<hr><h2>📷 Kamera</h2>', '''<h2>Standort und Uhrzeit</h2><p id="contextmsg">Handyzeit wird übertragen …</p><p id="locationStatus">Standort wird geprüft …</p><p><label>Breitengrad <input id="lat" type="number" step="any" style="width:140px"></label></p><p><label>Längengrad <input id="lon" type="number" step="any" style="width:140px"></label></p><button onclick="getLocation()">Handy-Standort abfragen</button><button onclick="sendLocation()">Koordinaten speichern</button><p>Beim Öffnen fragt die Seite den Standort automatisch ab, wenn der Browser einen sicheren Zugriff und die Standortfreigabe erlaubt. Der zuletzt gespeicherte Standort bleibt auf dem Pi und muss nach einem Ortswechsel überprüft werden. Die Handyzeit wird als Referenz übertragen, nicht als Pi-Systemzeit gesetzt.</p><script>
async function syncPhone(data){let r=await fetch('/context',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.assign({zeit_utc_ms:Date.now()},data||{}))});if(!r.ok)throw Error('Übertragung an den Pi fehlgeschlagen');document.getElementById('contextmsg').textContent='Handyzeit übertragen'}
async function sendLocation(){let a=document.getElementById('lat').value,b=document.getElementById('lon').value;if(a===''||b===''){document.getElementById('locationStatus').textContent='Bitte beide Koordinaten eingeben';return}try{await syncPhone({breite:Number(a),laenge:Number(b),quelle:'manuell',standort_zeit_utc_ms:Date.now()});document.getElementById('locationStatus').textContent='Manuell eingegebener Standort gespeichert'}catch(e){document.getElementById('locationStatus').textContent=e.message}}
function getLocation(){let s=document.getElementById('locationStatus');if(!window.isSecureContext||!navigator.geolocation){s.textContent='Automatischer Standort benötigt vertrauenswürdiges HTTPS. Koordinaten manuell eingeben oder den gespeicherten Standort prüfen.';return}s.textContent='Handy-Standort wird abgefragt …';navigator.geolocation.getCurrentPosition(async p=>{try{let c=p.coords;await syncPhone({breite:c.latitude,laenge:c.longitude,quelle:'gps',genauigkeit_m:c.accuracy,standort_zeit_utc_ms:p.timestamp});document.getElementById('lat').value=c.latitude.toFixed(6);document.getElementById('lon').value=c.longitude.toFixed(6);s.textContent='Handy-Standort gespeichert · Genauigkeit ca. '+Math.round(c.accuracy)+' m'}catch(e){s.textContent=e.message}},e=>{s.textContent='Standort nicht erhalten: '+e.message+'. Gespeicherte oder manuelle Koordinaten prüfen.'},{enableHighAccuracy:true,timeout:20000,maximumAge:0})}
async function initLocation(){try{await syncPhone();let r=await fetch('/context',{cache:'no-store'}),d=await r.json();if(d.breite!==null&&d.laenge!==null){document.getElementById('lat').value=d.breite;document.getElementById('lon').value=d.laenge;let when=d.standort_zeit_utc_ms?new Date(d.standort_zeit_utc_ms).toLocaleString('de-DE'):'Zeit unbekannt';document.getElementById('locationStatus').textContent='Zuletzt gespeichert: '+when+' · Standort prüfen'}else document.getElementById('locationStatus').textContent='Noch kein Standort gespeichert';if(window.isSecureContext&&navigator.geolocation)getLocation();else document.getElementById('locationStatus').textContent+=(d.breite!==null?' · ':'')+'Automatischer Standort benötigt HTTPS; Koordinaten bitte prüfen oder eingeben.'}catch(e){document.getElementById('contextmsg').textContent=e.message}}
initLocation();</script><hr><h2>📷 Kamera</h2>''', PAGE, count=1, flags=re.DOTALL)
PAGE = PAGE.replace('<p><label>Breitengrad <input id="lat"', '''<p><label for="combinedCoords">Koordinaten zusammen einfügen</label><br><input id="combinedCoords" type="text" style="width:100%;max-width:380px" placeholder="48,91181° N, 9,62102° O" autocomplete="off"></p><button onclick="useCombinedCoords()">Koordinaten übernehmen</button><p><label>Breitengrad <input id="lat"''')
PAGE = PAGE.replace('</html>', r'''<script>
function parseCombinedCoords(value){
  const m=value.trim().match(/^([+-]?\d+(?:[.,]\d+)?)\s*°?\s*([NS])\s*[,;]\s*([+-]?\d+(?:[.,]\d+)?)\s*°?\s*([EOW])$/i);
  if(!m)throw Error('Bitte z. B. 48,91181° N, 9,62102° O eingeben');
  const lat=Number(m[1].replace(',','.')),lon=Number(m[3].replace(',','.'));
  if(lat<0||lon<0||lat>90||lon>180)throw Error('Bitte positive Werte und die passende Himmelsrichtung eingeben');
  return {lat:m[2].toUpperCase()==='S'?-lat:lat,lon:m[4].toUpperCase()==='W'?-lon:lon};
}
function useCombinedCoords(){try{const p=parseCombinedCoords(document.getElementById('combinedCoords').value);document.getElementById('lat').value=p.lat;document.getElementById('lon').value=p.lon;sendLocation()}catch(e){document.getElementById('locationStatus').textContent=e.message}}
</script></html>''')
PAGE = PAGE.replace('Vorschau starten','Livebild starten').replace('Vorschau stoppen','Livebild stoppen')
PAGE = PAGE.replace('</html>', '''<script>
togglePreview=function(){const img=document.getElementById('preview'),button=document.getElementById('previewButton');if(previewOn){previewOn=false;try{if(img.naturalWidth){let c=document.createElement('canvas');c.width=img.naturalWidth;c.height=img.naturalHeight;c.getContext('2d').drawImage(img,0,0);img.src=c.toDataURL('image/jpeg',.9)}else img.removeAttribute('src')}catch(e){img.removeAttribute('src')}button.textContent='Livebild starten';document.getElementById('cammsg').textContent='Livebild gestoppt'}else{previewOn=true;button.textContent='Livebild stoppen';img.style.display='block';img.onerror=()=>{if(previewOn){previewOn=false;button.textContent='Livebild starten';document.getElementById('cammsg').textContent='Livebild unterbrochen; Kamera prüfen und erneut starten'}};img.src='/camera/live?t='+Date.now();document.getElementById('cammsg').textContent='Livebild wird gestartet …'}};
const cameraActionBeforeLive=cameraAction;cameraAction=async function(...args){const resume=previewOn;if(resume)togglePreview();try{return await cameraActionBeforeLive(...args)}finally{if(resume&&!previewOn)togglePreview()}};
const rawBeforeLive=downloadRaw;downloadRaw=async function(...args){if(previewOn)togglePreview();return rawBeforeLive(...args)};
</script></html>''')
PAGE = PAGE.replace('<button class="start" onclick="calAuto()">3 Fotos automatisch</button>', '<p><label><input id="calTracking" type="checkbox" checked> Während der Fotos nachführen (feste Firmware-Geschwindigkeit: 1/32 und 101,25:1; Richtung oben)</label></p><button class="start" onclick="calAuto()">3 Fotos automatisch</button>')
PAGE = PAGE.replace('konfiguration_version:2,microsteps:c.microsteps,gear_ratio:c.gear_ratio,bestaetigt:', 'konfiguration_version:2,microsteps:c.microsteps,gear_ratio:c.gear_ratio,nachfuehren:document.getElementById("calTracking").checked,bestaetigt:')
PAGE = PAGE.replace('<h3>Fotoserie</h3>', '''<h3>Polausrichtung auswerten</h3><p>Die Auswertung berücksichtigt für jedes Bild den gespeicherten Aufnahmezeitpunkt und damit die Erdrotation zwischen den Aufnahmen. Die Zeit bezieht sich auf den Auslöseauftrag, nicht exakt auf die Belichtungsmitte.</p><p><label>Kalibriergruppe <select id="astroGroup"></select></label> <button onclick="astroGroups()">Gruppen laden</button></p><button class="start" onclick="astroRun('gruppe')">Drei Bilder auswerten</button><p><label>Nachkontrollbild <select id="astroImage"></select></label></p><button onclick="astroRun('einzel')">Einzelbild nachkontrollieren</button><button onclick="astroRun('capture')">Neues Foto aufnehmen und nachkontrollieren</button><p id="astroStatus">Noch keine Auswertung</p><div id="astroResult"></div><p>Das Ergebnis ist vorläufig: korrekten Standort, Zeit und feste Verbindung zwischen Kamera und Trackerachse prüfen. Ein neues Ergebnis benötigt eine neue Aufnahme und den Sternabgleich; das Livebild selbst ist keine Messung.</p><h4>Ziel finden</h4><p>Mit einer motorisierten Achse ist keine vollständige automatische Zielanfahrt möglich. Das Ziel kann anhand der letzten Bildposition verglichen und die zweite Richtung von Hand eingestellt werden.</p><p><label>Ziel <select id="astroTarget" onchange="astroShow()"><option value="m31">Andromedagalaxie M31</option><option value="m42">Orionnebel M42</option></select></label></p><p id="astroTargetStatus">Zuerst ein Bild auswerten.</p><script>
let astroData=null;async function astroGroups(){try{let r=await fetch('/astro/groups'),d=await r.json(),g=document.getElementById('astroGroup'),p=document.getElementById('astroImage');g.replaceChildren();p.replaceChildren();for(const x of d.groups){if(x.files.length===3){let o=document.createElement('option');o.value=x.id;o.textContent=x.id+' · '+x.files.length+' Bilder';g.append(o)}for(const f of x.files){let o=document.createElement('option');o.value=x.id+'/'+f;o.textContent=x.id+' · '+f;p.append(o)}}}catch(e){document.getElementById('astroStatus').textContent=e.message}}
async function astroRun(mode){try{if(mode==='capture'&&previewOn)togglePreview();let r=await fetch('/astro/'+mode,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({gruppe:document.getElementById('astroGroup').value,bild:document.getElementById('astroImage').value,richtung:document.getElementById('dir').value,nachfuehren:document.getElementById('calTracking').checked})}),d=await r.json();if(!r.ok)throw Error(d.error);astroUpdate()}catch(e){document.getElementById('astroStatus').textContent=e.message}}
function astroShow(){if(!astroData)return;let r=astroData.korrektur,box=document.getElementById('astroResult');box.replaceChildren();let p=document.createElement('p');p.textContent='Achse: Höhe '+r.alt.toFixed(2)+'°, Azimut '+r.az.toFixed(2)+'°. Korrektur: Höhe '+r.alt_korrektur.toFixed(2)+'°, Azimut '+r.az_korrektur.toFixed(2)+'° (positiv nach Osten). Gesamtabweichung '+r.gesamtfehler.toFixed(2)+'°.';box.append(p);let w=document.createElement('p');w.textContent=astroData.warnung;box.append(w);let f=astroData.bild||(astroData.bilder&&astroData.bilder[astroData.bilder.length-1]);if(!f)return;let target=document.getElementById('astroTarget').value==='m31'?{ra:10.6847,dec:41.2692,name:'M31'}:{ra:83.8221,dec:-5.3911,name:'M42'};let rad=Math.PI/180,sep=Math.acos(Math.max(-1,Math.min(1,Math.sin(f.dec*rad)*Math.sin(target.dec*rad)+Math.cos(f.dec*rad)*Math.cos(target.dec*rad)*Math.cos((f.ra-target.ra)*rad))))/rad;document.getElementById('astroTargetStatus').textContent=target.name+' · Abstand zur letzten ausgewerteten Bildmitte: '+sep.toFixed(1)+'°. Bildzeit UTC: '+f.zeit_utc+'. Keine automatische Fahrt.'}
async function astroUpdate(){try{let r=await fetch('/astro/status',{cache:'no-store'}),d=await r.json();document.getElementById('astroStatus').textContent=d.message;if(d.result){astroData=d.result;astroShow()}}catch(e){}}setInterval(astroUpdate,1500);astroGroups();astroUpdate();</script><h3>Fotoserie</h3>''')
PAGE = PAGE.replace('</html>', '<style>\n#alignDock{position:sticky;top:57px;z-index:45;background:#0b192a;border:1px solid #395c78;border-radius:12px;padding:8px;margin:6px 0;box-shadow:0 6px 18px #0008}\n#alignDock[hidden]{display:none} #dockFrame{position:relative;text-align:center;line-height:0} #dockFrame img{display:block;width:auto;max-height:30vh;max-width:100%;margin:auto} #dockBadge{font-size:13px;color:#ffdc81;line-height:1.3} #dockClose{float:right;padding:3px 8px;min-height:0} #demoPlot{display:block;width:100%;max-width:320px;height:auto;margin:8px auto;background:#102239;border-radius:12px} .demoButtons{display:flex;flex-wrap:wrap;gap:6px} .demoButtons button{flex:1 1 43%} #syncDetail{white-space:pre-line;background:#1b334d;border-radius:12px;padding:12px}\n</style>\n<script>\ndocument.addEventListener(\'DOMContentLoaded\',()=>{\n let nav=document.querySelector(\'.st-nav\');let dock=document.createElement(\'div\');dock.id=\'alignDock\';dock.hidden=true;dock.innerHTML=\'<button id="dockClose" type="button">Bild einklappen</button><div id="dockBadge">Bild</div><div id="dockFrame"><img id="demoPhoto" alt="Demo: gespeicherte Sternaufnahme" style="display:none"></div>\';nav.after(dock);document.getElementById(\'dockFrame\').append(document.getElementById(\'preview\'));document.getElementById(\'dockClose\').onclick=()=>dock.hidden=true;\n let oldToggle=togglePreview;togglePreview=function(){if(!previewOn){dock.hidden=false;document.getElementById(\'demoPhoto\').style.display=\'none\';document.getElementById(\'dockBadge\').textContent=\'LIVE · Vorschau ohne Ausrichtungspfeile\'}oldToggle()};\n});\nasync function syncDetails(){let box=document.getElementById(\'syncDetail\');try{let r=await fetch(\'/context\',{cache:\'no-store\'});if(!r.ok)throw Error(\'Pi nicht erreichbar\');let d=await r.json();let time=d.zeit_utc_ms===null?\'Keine Zeitreferenz – Seite erneut öffnen\':new Date(d.zeit_utc_ms).toLocaleString(\'de-DE\')+\' · letzter Empfang vor \'+Math.round(d.referenz_alter_s)+\' s\';let loc=d.breite===null?\'Kein Standort gespeichert\':d.breite.toFixed(5)+\'°, \'+d.laenge.toFixed(5)+\'° · Quelle: \'+(d.quelle||\'unbekannt\')+(d.genauigkeit_m!=null?\' · ca. \'+Math.round(d.genauigkeit_m)+\' m\':\'\')+(d.standort_zeit_utc_ms?\' · erfasst \'+new Date(d.standort_zeit_utc_ms).toLocaleString(\'de-DE\'):\'\');box.textContent=\'Pi erreichbar\\nZeitreferenz: \'+time+\'\\nStandort: \'+loc+\'\\nBrowser: \'+(window.isSecureContext?\'HTTPS / sicher\':\'kein sicherer Kontext – GPS-Abfrage nicht verfügbar\')+\'\\nDie Zeit stammt vom zuletzt verbundenen Gerät und läuft auf dem Pi weiter.\'}catch(e){box.textContent=\'Verbindung zum Pi fehlgeschlagen: \'+e.message}}\nlet demoBase=null,demoAlt=0,demoAz=0,demoFiles=[];\nasync function demoGroups(){let r=await fetch(\'/astro/groups\'),d=await r.json(),s=document.getElementById(\'demoGroup\');s.replaceChildren();for(const g of d.groups.filter(x=>x.modell&&x.files.length===3)){let o=document.createElement(\'option\');o.value=g.id;o.textContent=g.id+\' · \'+g.files.length+\' Bilder\';o.dataset.files=JSON.stringify(g.files);s.append(o)}if(!s.options.length)throw Error(\'Keine ausgewertete Dreiergruppe vorhanden.\');}\nasync function demoLoad(open=false){try{await demoGroups();await demoSelect(open)}catch(e){document.getElementById(\'demoText\').textContent=e.message}}\nasync function demoSelect(open=true){try{let g=document.getElementById(\'demoGroup\'),o=g.selectedOptions[0];if(!o)throw Error(\'Bitte ausgewertete Gruppe wählen\');demoFiles=JSON.parse(o.dataset.files);let r=await fetch(\'/demo/model?id=\'+encodeURIComponent(g.value));if(!r.ok)throw Error(\'Modell konnte nicht geladen werden\');demoBase=await r.json();demoAlt=0;demoAz=0;let images=document.getElementById(\'demoImage\');images.replaceChildren();demoFiles.forEach((f,i)=>{let x=document.createElement(\'option\');x.value=f;x.textContent=\'Foto \'+(i+1)+\' · \'+f;images.append(x)});images.selectedIndex=2;if(open)demoPhoto();demoDraw()}catch(e){document.getElementById(\'demoText\').textContent=e.message}}\nfunction demoPhoto(){if(previewOn)togglePreview();let image=document.getElementById(\'demoPhoto\');image.src=\'/demo/image?id=\'+encodeURIComponent(document.getElementById(\'demoGroup\').value)+\'&name=\'+encodeURIComponent(document.getElementById(\'demoImage\').value);image.style.display=\'block\';document.getElementById(\'preview\').style.display=\'none\';document.getElementById(\'alignDock\').hidden=false;document.getElementById(\'dockBadge\').textContent=\'DEMO · Gespeichertes Foto · Keine Live-Messung\'}\nfunction demoMove(axis,value){if(!demoBase)return;if(axis===\'alt\')demoAlt+=value;else demoAz+=value;demoDraw()}\nfunction demoDraw(){if(!demoBase)return;let a=demoBase.korrektur.alt_korrektur-demoAlt,z=demoBase.korrektur.az_korrektur-demoAz;document.getElementById(\'demoText\').textContent=\'Verbleibend (Simulation): Höhe \'+a.toFixed(2)+\'° · Azimut \'+z.toFixed(2)+\'° (positiv Osten). Ausgangswert: Höhe \'+demoBase.korrektur.alt_korrektur.toFixed(2)+\'° · Azimut \'+demoBase.korrektur.az_korrektur.toFixed(2)+\'°. Die Werte sind vorläufig.\';let scale=65/Math.max(1,Math.abs(a),Math.abs(z));let x=160+z*scale,y=95-a*scale;document.getElementById(\'demoArrow\').setAttribute(\'x2\',x);document.getElementById(\'demoArrow\').setAttribute(\'y2\',y);document.getElementById(\'demoDot\').setAttribute(\'cx\',x);document.getElementById(\'demoDot\').setAttribute(\'cy\',y)}\ndocument.addEventListener(\'DOMContentLoaded\',()=>{syncDetails();setInterval(syncDetails,3000);demoLoad()});\n</script>\n'+'</html>')
PAGE = PAGE.replace('<h3>Polausrichtung auswerten</h3>', '<p id="syncDetail">Pi-Status wird geladen ?</p><h3>Demo: Polausrichtung</h3><p><strong>Simulation:</strong> Foto und Startwerte stammen aus einer gespeicherten Auswertung. Die Tasten simulieren das Verstellen von H?he und Azimut. Die Grafik ist schematisch und zeigt keine Richtung im Kamerabild; der Motor wird nicht bewegt.</p><p><select id="demoGroup" onchange="demoSelect()"></select> <button onclick="demoLoad(true)">Gruppen laden</button></p><p><select id="demoImage" onchange="demoPhoto()"></select> <button onclick="demoPhoto()">Bild einblenden</button></p><svg id="demoPlot" viewBox="0 0 320 190" role="img" aria-label="Schematische H?hen- und Azimutkorrektur"><defs><marker id="demoHead" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#ffd36e"/></marker></defs><path d="M30 95 H290 M160 15 V175" stroke="#617b96"/><text x="240" y="87" fill="white" font-size="12">Osten ?</text><text x="167" y="25" fill="white" font-size="12">H?he ?</text><circle cx="160" cy="95" r="5" fill="white"/><line id="demoArrow" x1="160" y1="95" x2="160" y2="95" stroke="#ffd36e" stroke-width="3" marker-end="url(#demoHead)"/><circle id="demoDot" cx="160" cy="95" r="5" fill="#ffd36e"/></svg><p id="demoText">Demo wird geladen ?</p><p>Pro Klick 0,25? simulieren:</p><div class="demoButtons"><button onclick="demoMove(\'alt\',.25)">H?he +</button><button onclick="demoMove(\'alt\',-.25)">H?he ?</button><button onclick="demoMove(\'az\',.25)">Azimut Ost +</button><button onclick="demoMove(\'az\',-.25)">Azimut West ?</button></div><button onclick="demoSelect()">Demo zur?cksetzen</button>'+'<h3>Polausrichtung auswerten</h3>')
PAGE = PAGE.replace('</html>', '<style>\n.st-nav{gap:7px;overscroll-behavior-x:contain;scrollbar-width:thin}\n.st-nav button{flex:0 0 auto;margin:0;padding:9px 13px;min-height:42px;border:1px solid #395c78;border-radius:11px;color:#cfe2f3;background:#15273d;font-size:14px;white-space:nowrap}\n.st-nav button[aria-selected="true"]{background:#a2e8cc;color:#10273a;border-color:#a2e8cc;font-weight:700}\n.st-section[hidden]{display:none!important}.st-section{scroll-margin-top:135px}.st-section h2{margin-top:0}\n#dockClose{float:right;min-height:38px;margin:0 0 0 6px;padding:7px 10px;font-size:13px}\n#dockFrame[hidden]{display:none}#dockBadge{padding:9px 0;min-height:20px}\n</style>\n<script>\ndocument.addEventListener(\'DOMContentLoaded\',()=>{\n const nav=document.querySelector(\'.st-nav\');const sections=Array.from(document.querySelectorAll(\'body > .st-section\'));\n const byHeading=text=>sections.find(s=>s.querySelector(\'h2\')?.textContent.includes(text));\n const motor=document.getElementById(\'motor\'), motorTest=byHeading(\'Motor:\'), location=byHeading(\'Standort und Uhrzeit\'), camera=byHeading(\'Kamera\');\n if(!nav||!motor||!motorTest||!location||!camera)return;\n const status=document.getElementById(\'syncDetail\');if(status)location.append(status);\n const panels=[];\n function panel(key,label,element){element.dataset.tab=key;element.setAttribute(\'role\',\'tabpanel\');panels.push({key,label,element});return element}\n panel(\'motor\',\'Motor\',motor);panel(\'camera\',\'Kamera\',camera);\n const groups=[[\'Letzte Aufnahme\',\'photos\',\'Aufnahmen\'],[\'RAW in voller\',\'raw\',\'RAW-Dateien\'],[\'Drei Bilder\',\'calibration\',\'Kalibrierung\'],[\'Demo: Polausrichtung\',\'demo\',\'Demo-Kalibrierung\'],[\'Polausrichtung auswerten\',\'analysis\',\'Auswertung\'],[\'Fotoserie\',\'series\',\'Fotoserie\']];\n const heads=Array.from(camera.children).filter(n=>n.tagName===\'H3\');\n for(const [heading,key,label] of groups){\n   const start=heads.find(h=>h.textContent.startsWith(heading));if(!start)continue;\n   const section=document.createElement(\'section\');section.className=\'st-section\';\n   let node=start;while(node&&!(node!==start&&node.nodeType===1&&node.tagName===\'H3\')){const next=node.nextSibling;section.append(node);node=next}\n   camera.after(section);panel(key,label,section);\n }\n const analysis=panels.find(p=>p.key===\'analysis\')?.element;const targetHeading=analysis&&Array.from(analysis.children).find(n=>n.tagName===\'H4\'&&n.textContent.includes(\'Ziel finden\'));\n if(targetHeading){const target=document.createElement(\'section\');target.className=\'st-section\';let node=targetHeading;while(node){const next=node.nextSibling;target.append(node);node=next}analysis.after(target);panel(\'targets\',\'Ziele\',target)}\n panel(\'location\',\'Standort & Zeit\',location);panel(\'motor-test\',\'Motortest\',motorTest);\n nav.replaceChildren();nav.setAttribute(\'role\',\'tablist\');nav.setAttribute(\'aria-label\',\'Startracker Bereiche\');\n function activate(key,updateUrl){const current=panels.find(p=>p.key===key)||panels[0];for(const p of panels){const selected=p===current;p.element.hidden=!selected;p.button.setAttribute(\'aria-selected\',String(selected));p.button.tabIndex=selected?0:-1}current.button.scrollIntoView({block:\'nearest\',inline:\'nearest\'});if(updateUrl){history.replaceState(null,\'\',\'#\'+current.key);window.scrollTo({top:0,behavior:\'auto\'})}}\n for(const p of panels){const button=document.createElement(\'button\');button.type=\'button\';button.textContent=p.label;button.setAttribute(\'role\',\'tab\');button.addEventListener(\'click\',()=>activate(p.key,true));nav.append(button);p.button=button}\n activate(locationHash(),false);window.addEventListener(\'hashchange\',()=>activate(locationHash(),false));\n function locationHash(){return decodeURIComponent(window.location.hash.slice(1))}\n const dock=document.getElementById(\'alignDock\'),frame=document.getElementById(\'dockFrame\'),close=document.getElementById(\'dockClose\');\n if(dock&&frame&&close){close.setAttribute(\'aria-expanded\',\'true\');close.onclick=()=>{frame.hidden=!frame.hidden;close.textContent=frame.hidden?\'Bild ausklappen\':\'Bild einklappen\';close.setAttribute(\'aria-expanded\',String(!frame.hidden))}}\n});\n</script>\n'+'</html>')
a=PAGE.find('<h3>Demo: Polausrichtung</h3>'); b=PAGE.find('<h3>Polausrichtung auswerten</h3>',a)
if a>=0 and b>a:
    demo=PAGE[a:b].replace('>H?he ?</button>','>H&ouml;he &minus;</button>')
    for wrong,correct in [('H?he','H&ouml;he'),('H?hen','H&ouml;hen'),('zur?cksetzen','zur&uuml;cksetzen'),('0,25?','0,25&deg;'),('geladen ?','geladen &hellip;'),('Osten ?','Osten &rarr;'),('H&ouml;he ?','H&ouml;he &uarr;'),('Azimut West ?','Azimut West &minus;')]: demo=demo.replace(wrong,correct)
    PAGE=PAGE[:a]+demo+PAGE[b:]
PAGE = PAGE.replace('Pi-Status wird geladen ?', 'Pi-Status wird geladen &hellip;')
PAGE = PAGE.replace('</html>', '<style>\n#syncResult,#overlayStatus{padding:10px 12px;border-radius:10px;background:#1b334d;border:1px solid #395c78;white-space:pre-line;font-size:14px}\n#overlaySvg{position:absolute;z-index:10;pointer-events:none;overflow:visible}#overlayTools{padding:6px 0;line-height:1.4;font-size:13px}#overlayTools select{min-height:36px;padding:4px;font-size:13px}#overlayTools button{min-height:36px;padding:5px 8px;font-size:13px;margin:2px}\n#demoPlot,.demoButtons,#demoText,button[onclick="demoSelect()"]{display:none!important}\n</style>\n<script>\nasync function manualPhoneSync(){const b=document.getElementById(\'timeSyncButton\'),s=document.getElementById(\'syncResult\');b.disabled=true;b.textContent=\'Wird übertragen …\';try{await syncPhone();let r=await fetch(\'/context\',{cache:\'no-store\'});if(!r.ok)throw Error(\'Keine Bestätigung vom Pi\');let d=await r.json();if(d.zeit_utc_ms===null||d.referenz_alter_s===null||d.referenz_alter_s>10)throw Error(\'Zeitreferenz nicht bestätigt\');s.textContent=\'Zeit am Pi angekommen: \'+new Date(d.zeit_utc_ms).toLocaleTimeString(\'de-DE\')+\' · der Pi zählt selbst weiter.\';b.textContent=\'✓ Zeit übertragen\'}catch(e){b.textContent=\'Zeit erneut übertragen\';s.textContent=\'Übertragung fehlgeschlagen: \'+e.message}finally{b.disabled=false}}\nlet overlayResult=null,overlayGroup=null,overlayType=null,overlayJobId=null,overlayPending=false,overlayStarting=false,overlayEpoch=0,overlayImage=null;\nfunction overlayCancel(){overlayPending=false;overlayEpoch++}\nfunction overlayWatch(group,type,id){overlayCancel();overlayGroup=group;overlayType=type;overlayJobId=id;overlayImage=type===\'demo\'?document.getElementById(\'demoImage\').value:null;overlayPending=true;overlayPoll(overlayEpoch)}\nasync function overlayStart(type,mode=\'polar\'){\n const dock=document.getElementById(\'alignDock\'),frame=document.getElementById(\'dockFrame\'),status=document.getElementById(\'overlayStatus\');\n dock.hidden=false;frame.hidden=false;document.getElementById(\'dockClose\').textContent=\'Bild einklappen\';document.getElementById(\'dockClose\').setAttribute(\'aria-expanded\',\'true\');document.getElementById(\'overlayMode\').value=mode;\n if(overlayStarting){status.textContent=\'Die Anfrage wird bereits gestartet …\';return}\n if(overlayPending){status.textContent=\'Die Auswertung läuft bereits. Das Ergebnis erscheint automatisch im Bild.\';return}\n overlayStarting=true;\n try{\n  const group=type===\'demo\'?document.getElementById(\'demoGroup\').value:document.getElementById(\'astroGroup\').value;\n  const image=document.getElementById(\'demoImage\').value;\n  if(!group)throw Error(\'Zuerst eine ausgewertete Kalibriergruppe auswählen\');\n  if(type===\'demo\'){\n   demoPhoto();\n   const current=await (await fetch(\'/overlay/status\',{cache:\'no-store\'})).json();\n   if(current.typ===\'demo\'&&current.gruppe===group&&current.bild===image&&(current.busy||current.result)){\n    status.textContent=current.busy?\'Auswertung läuft bereits …\':\'Vorhandenes Ergebnis wird angezeigt …\';overlayWatch(group,type,current.id);return;\n   }\n  }\n  overlayResult=null;document.getElementById(\'overlaySvg\').style.display=\'none\';status.textContent=\'Bild wird vermessen …\';\n  const r=await fetch(\'/overlay/\'+type,{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify({gruppe:group,bild:image})});\n  const d=await r.json();if(!r.ok)throw Error(d.error||\'Start fehlgeschlagen\');overlayWatch(group,type,d.id);\n }catch(e){status.textContent=e.message}finally{overlayStarting=false}\n}\nasync function overlayPoll(epoch){\n if(!overlayPending||epoch!==overlayEpoch)return;\n try{\n  const r=await fetch(\'/overlay/status\',{cache:\'no-store\'}),d=await r.json();if(!overlayPending||epoch!==overlayEpoch)return;\n  const status=document.getElementById(\'overlayStatus\');status.textContent=d.message;\n  if(d.gruppe!==overlayGroup||d.typ!==overlayType||d.id!==overlayJobId){overlayCancel();status.textContent=\'Die Bildauswertung wurde durch eine andere Anfrage ersetzt.\';return}\n  if(d.busy){setTimeout(()=>overlayPoll(epoch),1500);return}\n  overlayPending=false;if(!d.result)return;\n  if(d.typ===\'demo\'&&(document.getElementById(\'demoGroup\').value!==d.gruppe||document.getElementById(\'demoImage\').value!==d.result.bild)){status.textContent=\'Bild wurde gewechselt – bitte das gewünschte Bild erneut auswählen.\';return}\n  overlayResult=d.result;\n  if(d.typ===\'live\'){\n   const img=document.getElementById(\'overlaySnapshot\');img.onload=overlayDraw;img.src=\'/overlay/live-image?id=\'+encodeURIComponent(d.id);img.style.display=\'block\';document.getElementById(\'preview\').style.display=\'none\';document.getElementById(\'demoPhoto\').style.display=\'none\';document.getElementById(\'alignDock\').hidden=false;document.getElementById(\'dockFrame\').hidden=false;document.getElementById(\'dockBadge\').textContent=\'AUSGEWERTETES LIVE-EINZELBILD · eingefroren\';\n  }\n  document.getElementById(\'overlayTools\').hidden=false;overlayDraw();\n }catch(e){if(!overlayPending||epoch!==overlayEpoch)return;document.getElementById(\'overlayStatus\').textContent=\'Verbindung unterbrochen – erneuter Versuch …\';setTimeout(()=>overlayPoll(epoch),3000)}\n}\nfunction overlayDraw(){let svg=document.getElementById(\'overlaySvg\');if(!overlayResult){svg.style.display=\'none\';return}let img=document.getElementById(overlayType===\'live\'?\'overlaySnapshot\':\'demoPhoto\');if(!img.complete||!img.naturalWidth){document.getElementById(\'overlayStatus\').textContent=\'Ergebnis bereit – Bild wird geladen …\';return}let choice=document.getElementById(\'overlayMode\').value,p=overlayResult.punkte[choice],status=document.getElementById(\'overlayStatus\');if(!p||p.x===null||p.y===null||p.richtung_ungefaehr){svg.style.display=\'none\';status.textContent=\'Ziel zu weit außerhalb des Bildfelds; keine verlässliche Bildrichtung.\';return}let rect=img.getBoundingClientRect(),parent=document.getElementById(\'dockFrame\').getBoundingClientRect();Object.assign(svg.style,{left:(rect.left-parent.left)+\'px\',top:(rect.top-parent.top)+\'px\',width:rect.width+\'px\',height:rect.height+\'px\',display:\'block\'});let dx=p.x-.5,dy=p.y-.5,t=1;if(Math.abs(dx)>0)t=Math.min(t,.46/Math.abs(dx));if(Math.abs(dy)>0)t=Math.min(t,.46/Math.abs(dy));let x=500+1000*dx*t,y=500+1000*dy*t;document.getElementById(\'overlayLine\').setAttribute(\'x2\',x);document.getElementById(\'overlayLine\').setAttribute(\'y2\',y);document.getElementById(\'overlayPoint\').setAttribute(\'cx\',x);document.getElementById(\'overlayPoint\').setAttribute(\'cy\',y);status.textContent=(overlayType===\'live\'?\'Ausgewertete Momentaufnahme, nicht fortlaufend. \':\'Gespeichertes Demobild. \')+(p.sichtbar?\'Punkt im Bild.\':\'Pfeil zum Bildrand: Ziel außerhalb des Bildes.\')+\' Abstand von der Bildmitte: \'+p.abstand_grad.toFixed(2)+\'°. Polkorrektur vorläufig; keine validierte Live-Verfolgung.\'}\nfunction overlayTargetLive(){overlayStart(\'live\',document.getElementById(\'astroTarget\').value)}\nfunction overlayTargetChanged(value){let select=document.getElementById(\'overlayMode\');if(select){select.value=value;overlayDraw()}}\nfunction overlayLiveReturn(){overlayCancel();overlayResult=null;document.getElementById(\'overlaySvg\').style.display=\'none\';document.getElementById(\'overlaySnapshot\').style.display=\'none\';document.getElementById(\'demoPhoto\').style.display=\'none\';document.getElementById(\'preview\').style.display=\'block\';document.getElementById(\'dockBadge\').textContent=\'LIVE · ohne Ausrichtungspfeile\';if(!previewOn)togglePreview()}\ndocument.addEventListener(\'DOMContentLoaded\',()=>{manualPhoneSync();let frame=document.getElementById(\'dockFrame\');let snap=document.createElement(\'img\');snap.id=\'overlaySnapshot\';snap.style.display=\'none\';snap.alt=\'Vermessene Momentaufnahme\';frame.append(snap);let svg=document.createElementNS(\'http://www.w3.org/2000/svg\',\'svg\');svg.id=\'overlaySvg\';svg.setAttribute(\'viewBox\',\'0 0 1000 1000\');svg.setAttribute(\'preserveAspectRatio\',\'none\');svg.innerHTML=\'<defs><marker id="markTip" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0 0 L0 6 L9 3 Z" fill="#ffdf62"/></marker></defs><circle cx="500" cy="500" r="18" fill="none" stroke="white" stroke-width="8"/><line id="overlayLine" x1="500" y1="500" x2="500" y2="500" stroke="#ffdf62" stroke-width="9" marker-end="url(#markTip)"/><circle id="overlayPoint" cx="500" cy="500" r="22" fill="none" stroke="#ffdf62" stroke-width="9"/>\';svg.style.display=\'none\';frame.append(svg);let tools=document.createElement(\'div\');tools.id=\'overlayTools\';tools.hidden=true;tools.innerHTML=\'<label>Anzeige <select id="overlayMode" onchange="overlayDraw()"><option value="polar">Polausrichtung</option><option value="m42">Orionnebel M42</option><option value="m31">Andromeda M31</option></select></label> <button type="button" onclick="overlayLiveReturn()">Zurück zum Livebild</button>\';frame.after(tools);tools.after(document.getElementById(\'overlayStatus\'));document.getElementById(\'demoPhoto\').addEventListener(\'load\',overlayDraw);const original=demoPhoto;demoPhoto=function(){const same=overlayType===\'demo\'&&overlayGroup===document.getElementById(\'demoGroup\').value&&overlayImage===document.getElementById(\'demoImage\').value;if(!same){overlayCancel();overlayResult=null;svg.style.display=\'none\'}snap.style.display=\'none\';original()};let live=togglePreview;togglePreview=function(){overlayCancel();overlayResult=null;svg.style.display=\'none\';snap.style.display=\'none\';return live()};window.addEventListener(\'resize\',overlayDraw)});\n</script>\n'+'</html>')
PAGE = PAGE.replace('<p id="contextmsg">', '<button id="timeSyncButton" onclick="manualPhoneSync()">Uhrzeit jetzt &uuml;bertragen</button><p id="syncResult">Uhrzeit noch nicht manuell best&auml;tigt.</p><p id="contextmsg">')
PAGE = PAGE.replace('<h3>Demo: Polausrichtung</h3>', '<h3>Demo: Polausrichtung</h3><button onclick="overlayStart(\'demo\')">Demobild vermessen und Markierung zeigen</button><p id="overlayStatus">Noch kein Bild vermessen</p>')
PAGE = PAGE.replace('<h3>Polausrichtung auswerten</h3>', '<h3>Polausrichtung auswerten</h3><button onclick="overlayStart(\'live\')">Live-Momentaufnahme vermessen</button><p>Vorher Livebild starten und Kalibriergruppe w&auml;hlen. Das Ergebnis zeigt das vermessene Einzelbild, keine fortlaufende Messung.</p>')
PAGE = PAGE.replace('<p>Pro Klick 0,25&deg; simulieren:</p>','')
PAGE = PAGE.replace('Die Tasten simulieren das Verstellen von H&ouml;he und Azimut. Die Grafik ist schematisch und zeigt keine Richtung im Kamerabild; der Motor wird nicht bewegt.', 'Die Markierung wird aus der gespeicherten Aufnahme und dem Kalibriermodell berechnet. Der Motor wird nicht bewegt; die Polkorrektur ist vorl&auml;ufig.')
PAGE = PAGE.replace('<h4>Ziel finden</h4>', '<h4>Ziel finden</h4><button onclick="overlayTargetLive()">Ziel in Live-Momentaufnahme suchen</button>')
PAGE = PAGE.replace('onchange="astroShow()"','onchange="astroShow();overlayTargetChanged(this.value)"')
with open(os.path.join(os.path.dirname(os.path.abspath(globals().get('__file__','websteuerung/server.py'))),'experiments_ui.html'),encoding='utf-8') as experiment_ui_file:
    PAGE=PAGE.replace('</html>',experiment_ui_file.read()+'</html>')

class Handler(http.server.BaseHTTPRequestHandler):
    def send(self, code, data, typ):
        self.send_response(code); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path=='/startracker-ca.cer':
            try:
                with open('/home/david/startracker/tls/startracker-ca.cer','rb') as f: data=f.read()
                return self.send(200,data,'application/x-x509-ca-cert')
            except OSError: return self.send(404,b'', 'text/plain')
        global last_visit
        if self.path=='/': self.send(200,PAGE.encode(),'text/html; charset=utf-8')
        elif self.path=='/context':
            with phone_lock:
                result=dict(phone_context)
                if result['zeit_utc_ms'] is not None:
                    result['referenz_alter_s']=round(time.monotonic()-result['empfangen_monotonic'],1)
                    result['zeit_utc_ms']+=int((time.monotonic()-result['empfangen_monotonic'])*1000)
                else: result['referenz_alter_s']=None
                result.pop('empfangen_monotonic',None)
            self.send(200,json.dumps(result).encode(),'application/json')
        elif self.path=='/series/status':
            with series_lock: data=json.dumps(series).encode()
            self.send(200,data,'application/json')
        elif self.path=='/experiments/status':
            with series_lock: result=dict(series)
            self.send(200,json.dumps({'series':result,'video':recorder.status()},ensure_ascii=False).encode(),'application/json; charset=utf-8')
        elif self.path=='/experiments/files':
            result={}
            for kind,root in (('testreihen',TEST_ROOT),('videos',VIDEO_ROOT)):
                result[kind]=[]
                if os.path.isdir(root):
                    for sid in sorted(os.listdir(root),reverse=True)[:50]:
                        if not re.fullmatch(r'\d{19,22}',sid): continue
                        folder=os.path.join(root,sid)
                        if os.path.isdir(folder):
                            result[kind].append({'id':sid,'files':sorted(n for n in os.listdir(folder) if re.fullmatch(r'(?:\d{3}_[A-Za-z0-9_.-]+\.CR2|reihe\.json|vorschau\.avi|zeiten\.json)',n,re.I) and os.path.isfile(os.path.join(folder,n)))})
            self.send(200,json.dumps(result).encode(),'application/json')
        elif self.path.startswith('/experiments/file?'):
            from urllib.parse import urlparse,parse_qs
            query=parse_qs(urlparse(self.path).query); kind=query.get('kind',[''])[0]; sid=query.get('id',[''])[0]; name=query.get('name',[''])[0]
            root={'testreihen':TEST_ROOT,'videos':VIDEO_ROOT}.get(kind)
            if not root or not re.fullmatch(r'\d{19,22}',sid) or not re.fullmatch(r'(?:\d{3}_[A-Za-z0-9_.-]+\.CR2|reihe\.json|vorschau\.avi|zeiten\.json)',name,re.I): return self.send(400,b'', 'text/plain')
            path=os.path.join(root,sid,name)
            try:
                size=os.path.getsize(path)
                self.send_response(200); self.send_header('Content-Type','application/octet-stream'); self.send_header('Content-Length',str(size)); self.send_header('Content-Disposition','attachment; filename="'+name+'"'); self.end_headers()
                with open(path,'rb') as f:
                    while True:
                        part=f.read(256*1024)
                        if not part: break
                        self.wfile.write(part)
            except OSError: pass
        elif self.path=='/motor-test/status':
            with motor_test_lock: data=json.dumps(motor_test).encode()
            self.send(200,data,'application/json')
        elif self.path.startswith('/overlay/live-image?'):
            from urllib.parse import urlparse,parse_qs
            image_id=parse_qs(urlparse(self.path).query).get('id',[''])[0]
            with overlay_lock: frame=overlay_frame if overlay_job['typ']=='live' and overlay_job['id']==image_id else None
            if frame is None: return self.send(404,b'', 'text/plain')
            return self.send(200,frame,'image/jpeg')
        elif self.path=='/overlay/status':
            with overlay_lock: result=dict(overlay_job)
            if result['typ']=='demo' and result['result']:
                try:
                    folder=os.path.join('/home/david/startracker/kalibrierungen',result['gruppe'])
                    model=os.path.join(folder,'polmodell.json')
                    picture=os.path.join(folder,result['bild'])
                    if (os.stat(model).st_mtime_ns!=result['result']['modell_mtime_ns'] or
                            os.stat(picture).st_mtime_ns!=result['result']['bild_mtime_ns']):
                        raise ValueError('Bild oder Kalibrierung wurde geändert')
                except (OSError,ValueError,KeyError,TypeError):
                    result.update(result=None,message='Bild oder Kalibriermodell geändert – bitte neu vermessen')
            data=json.dumps(result,ensure_ascii=False).encode()
            self.send(200,data,'application/json; charset=utf-8')
        elif self.path=='/astro/status':
            with astro_lock: data=json.dumps(astro_job,ensure_ascii=False).encode()
            self.send(200,data,'application/json; charset=utf-8')
        elif self.path=='/astro/groups':
            root='/home/david/startracker/kalibrierungen'; groups=[]
            if os.path.isdir(root):
                for sid in sorted(os.listdir(root),reverse=True):
                    path=os.path.join(root,sid)
                    if re.fullmatch(r'\d{19,22}',sid) and os.path.isdir(path):
                        files=sorted(f for f in os.listdir(path) if re.fullmatch(r'0[1-3]_[A-Za-z0-9_.-]+\.CR2',f,re.I))
                        if files: groups.append({'id':sid,'files':files,'modell':os.path.isfile(os.path.join(path,'polmodell.json'))})
            self.send(200,json.dumps({'groups':groups}).encode(),'application/json')
        elif self.path.startswith('/demo/'):
            from urllib.parse import urlparse,parse_qs
            parsed=urlparse(self.path); q=parse_qs(parsed.query); sid=q.get('id',[''])[0]
            if not re.fullmatch(r'\d{19,22}',sid): return self.send(400,b'Ungueltige Gruppe','text/plain')
            root=os.path.join('/home/david/startracker/kalibrierungen',sid)
            if parsed.path=='/demo/model':
                try:
                    with open(os.path.join(root,'polmodell.json'),'rb') as f: data=f.read(200000)
                    return self.send(200,data,'application/json; charset=utf-8')
                except OSError: return self.send(404,b'Kein ausgewertetes Modell','text/plain')
            if parsed.path=='/demo/image':
                name=q.get('name',[''])[0]
                if not re.fullmatch(r'0[1-3]_[A-Za-z0-9_.-]+\.CR2',name,re.I): return self.send(400,b'Ungueltiges Bild','text/plain')
                path=os.path.join(root,name)
                if not os.path.isfile(path): return self.send(404,b'Bild fehlt','text/plain')
                try:
                    env=os.environ.copy(); env['PERL5LIB']='/home/david/startracker/exiftool/usr/share/perl5'
                    result=subprocess.run(['perl','/home/david/startracker/exiftool/usr/bin/exiftool','-b','-PreviewImage',path],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,env=env)
                    if result.returncode or not result.stdout.startswith(b'\xff\xd8'): raise ValueError('Keine JPEG-Vorschau')
                    return self.send(200,result.stdout,'image/jpeg')
                except (OSError,ValueError,subprocess.TimeoutExpired): return self.send(503,b'JPEG-Vorschau nicht verfuegbar','text/plain')
            return self.send(404,b'', 'text/plain')
        elif self.path=='/motor-config':
            with motor_config_lock:
                result={**motor_config,'error':motor_config_error}
                if not motor_config_error: result['pulses_per_axis_turn']=pulses_per_axis_turn(motor_config)
            self.send(200,json.dumps(result).encode(),'application/json')
        elif self.path=='/calibration/status':
            with cal_lock:
                result=dict(cal_session)
                directory=os.path.join('/home/david/startracker/kalibrierungen',result['id'])
                result['files']=sorted(x for x in os.listdir(directory) if x.lower().endswith('.cr2')) if result['id'] and os.path.isdir(directory) else []
            self.send(200,json.dumps(result).encode(),'application/json')
        elif self.path.startswith('/calibration/file?'):
            from urllib.parse import urlparse,parse_qs
            query=parse_qs(urlparse(self.path).query); sid=query.get('id',[''])[0]; name=query.get('name',[''])[0]
            if not re.fullmatch(r'\d{19,22}',sid) or not re.fullmatch(r'0[1-3]_[A-Za-z0-9_.-]+\.CR2',name,re.I): return self.send(400,b'','text/plain')
            path=os.path.join('/home/david/startracker/kalibrierungen',sid,name)
            try:
                self.send_response(200); self.send_header('Content-Type','application/octet-stream'); self.send_header('Content-Length',str(os.path.getsize(path))); self.send_header('Content-Disposition','attachment; filename="'+name+'"'); self.end_headers()
                with open(path,'rb') as f:
                    while True:
                        chunk=f.read(256*1024)
                        if not chunk: break
                        self.wfile.write(chunk)
            except OSError: pass
        elif self.path=='/camera/settings':
            try:
                with series_lock:
                    if series['active']: raise RuntimeError('Fotoserie laeuft')
                self.send(200,json.dumps(camera_settings()).encode(),'application/json')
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
        elif self.path.startswith('/camera/live'):
            with series_lock: series_active=series['active']
            with cal_lock: cal_active=cal_session['busy']
            with raw_lock: downloading=raw_job['state']=='läuft'
            if series_active or cal_active or downloading: return self.send(409,b'Kamera beschaeftigt','text/plain')
            live_view.attach()
            try:
                self.send_response(200)
                self.send_header('Content-Type','multipart/x-mixed-replace; boundary=frame')
                self.send_header('Cache-Control','no-store, no-cache, must-revalidate')
                self.end_headers(); self.connection.settimeout(8); last=-1
                while True:
                    frame,seq=live_view.next_frame(last)
                    if frame is None: break
                    if seq==last: continue
                    self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(frame)).encode()+b'\r\n\r\n'+frame+b'\r\n')
                    self.wfile.flush(); last=seq
            except (BrokenPipeError,ConnectionResetError,TimeoutError,OSError): pass
            finally: live_view.detach()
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
        if self.path in ('/experiments/video/start','/experiments/video/stop','/experiments/test/start','/experiments/test/stop'):
            try:
                length=int(self.headers.get('Content-Length','0'))
                if length>4096: raise ValueError('Anfrage zu gross')
                data=json.loads(self.rfile.read(length) or b'{}')
                if self.path=='/experiments/video/stop': recorder.stop()
                elif self.path=='/experiments/test/stop':
                    with series_lock:
                        if not series['active'] or not series.get('test_id'): raise ValueError('Keine Testreihe aktiv')
                        series_stop.set()
                else:
                    with cal_lock:
                        if cal_session['busy']: raise ValueError('Kalibrierung laeuft')
                    with raw_lock:
                        if raw_job['state']=='läuft': raise ValueError('RAW-Download laeuft')
                    with series_lock:
                        if series['active']: raise ValueError('Eine Fotoserie laeuft bereits')
                        if self.path=='/experiments/video/start':
                            recorder.start(data.get('seconds',60))
                        else:
                            if recorder.status()['active']: raise ValueError('Bitte zuerst die Videoaufnahme stoppen')
                            isos=data.get('isos'); speeds=data.get('speeds')
                            if not isinstance(isos,list) or not isinstance(speeds,list) or not isos or not speeds or len(isos)*len(speeds)>40 or any(not isinstance(x,str) or not 1<=len(x)<=30 for x in isos+speeds) or len(set(isos))!=len(isos) or len(set(speeds))!=len(speeds): raise ValueError('ISO und Belichtungszeiten waehlen; hoechstens 40 Kombinationen')
                            sid=str(time.time_ns()); series_stop.clear(); series.update(active=True,done=0,total=len(isos)*len(speeds),message='Testreihe startet',test_id=sid)
                            threading.Thread(target=run_exposure_test,args=(isos,speeds,sid),daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)},ensure_ascii=False).encode(),'application/json; charset=utf-8')
            return
        if recorder.status()['active'] and (self.path.startswith('/camera/') or (self.path.startswith('/calibration/') and self.path!='/calibration/stop') or self.path in ('/series/start','/astro/capture')):
            return self.send(409,json.dumps({'error':'Bitte zuerst die Videoaufnahme stoppen'}).encode(),'application/json')
        if self.path=='/overlay/live':
            global overlay_frame
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512: raise ValueError('Ungueltige Anfrage')
                data=json.loads(self.rfile.read(length)); sid=data.get('gruppe','')
                if not re.fullmatch(r'\d{19,22}',sid): raise ValueError('Kalibriergruppe waehlen')
                model=os.path.join('/home/david/startracker/kalibrierungen',sid,'polmodell.json')
                if not os.path.isfile(model): raise ValueError('Gruppe zuerst kalibrieren')
                with live_view.condition:
                    if live_view.stopping or live_view.error or live_view.frame is None or live_view.thread is None or not live_view.thread.is_alive(): raise ValueError('Bitte zuerst Livebild starten')
                    frame=bytes(live_view.frame); frame_time=live_view.frame_monotonic
                    if frame_time is None or time.monotonic()-frame_time>2: raise ValueError('Livebild ist veraltet; bitte neu starten')
                with phone_lock:
                    if phone_context['zeit_utc_ms'] is None: raise ValueError('Bitte zuerst Handyzeit uebertragen')
                    phone_ms=phone_context['zeit_utc_ms']+int((frame_time-phone_context['empfangen_monotonic'])*1000)
                with overlay_lock:
                    if overlay_job['busy']: raise ValueError('Bildauswertung laeuft bereits')
                    overlay_frame=frame
                    job_id=str(time.monotonic_ns())
                    overlay_job.update(busy=True,message='Live-Momentaufnahme wird vermessen',result=None,gruppe=sid,typ='live',id=job_id,bild='01_live.jpg')
                    threading.Thread(target=run_live_overlay,args=(sid,frame,phone_ms),daemon=True).start()
                return self.send(200,json.dumps({'id':job_id}).encode(),'application/json')
            except Exception as e: return self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
        if self.path=='/overlay/demo':
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512: raise ValueError('Ungueltige Anfrage')
                data=json.loads(self.rfile.read(length)); sid=data.get('gruppe',''); name=data.get('bild','')
                if not re.fullmatch(r'\d{19,22}',sid) or not re.fullmatch(r'0[1-3]_[A-Za-z0-9_.-]+\.CR2',name,re.I): raise ValueError('Ungueltiges Bild')
                folder=os.path.join('/home/david/startracker/kalibrierungen',sid)
                if not os.path.isfile(os.path.join(folder,name)) or not os.path.isfile(os.path.join(folder,'polmodell.json')): raise ValueError('Foto oder Kalibriermodell fehlt')
                with overlay_lock:
                    if overlay_job['busy']: raise ValueError('Bildauswertung laeuft bereits')
                    job_id=str(time.monotonic_ns())
                    overlay_job.update(busy=True,message='Sternbild wird vermessen (etwa 30 Sekunden)',result=None,gruppe=sid,typ='demo',id=job_id,bild=name)
                    threading.Thread(target=run_demo_overlay,args=(sid,name),daemon=True).start()
                return self.send(200,json.dumps({'id':job_id}).encode(),'application/json')
            except Exception as e: return self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
        if self.path in ('/astro/gruppe','/astro/einzel','/astro/capture'):
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512: raise ValueError('Ungültige Anfrage')
                data=json.loads(self.rfile.read(length)); sid=data.get('gruppe','')
                if not re.fullmatch(r'\d{19,22}',sid): raise ValueError('Bitte eine Kalibriergruppe auswählen')
                root='/home/david/startracker/kalibrierungen'; group=os.path.join(root,sid)
                if not os.path.isdir(group): raise ValueError('Gruppe nicht gefunden')
                with series_lock:
                    if series['active']: raise ValueError('Bitte zuerst die Fotoserie beenden')
                with cal_lock:
                    if cal_session['busy']: raise ValueError('Bitte zuerst die Aufnahmegruppe abschließen')
                with astro_lock:
                    if astro_job['busy']: raise ValueError('Auswertung läuft bereits')
                    if self.path=='/astro/gruppe':
                        if len([f for f in os.listdir(group) if re.fullmatch(r'0[1-3]_[A-Za-z0-9_.-]+\.CR2',f,re.I)])!=3: raise ValueError('Gruppe benötigt drei CR2-Bilder')
                        with phone_lock: lat=phone_context['breite']; lon=phone_context['laenge']
                        if lat is None or lon is None: raise ValueError('Bitte zuerst den Standort eingeben und speichern')
                        args=('gruppe',group,lat,lon)
                    elif self.path=='/astro/einzel':
                        model=os.path.join(group,'polmodell.json'); image=data.get('bild',''); parts=image.split('/')
                        if not os.path.isfile(model): raise ValueError('Kalibriergruppe zuerst auswerten')
                        if len(parts)!=2 or not re.fullmatch(r'\d{19,22}',parts[0]) or not re.fullmatch(r'0[1-3]_[A-Za-z0-9_.-]+\.CR2',parts[1],re.I): raise ValueError('Bitte ein Nachkontrollbild wählen')
                        image_path=os.path.join(root,*parts)
                        if not os.path.isfile(image_path): raise ValueError('Bild nicht gefunden')
                        args=('einzel',image_path,None,None,model)
                    else:
                        model=os.path.join(group,'polmodell.json')
                        if not os.path.isfile(model): raise ValueError('Kalibriergruppe zuerst auswerten')
                        direction=data.get('richtung'); tracking=data.get('nachfuehren',False)
                        if direction not in ('0','1') or type(tracking)!=bool: raise ValueError('Ungültige Nachführeinstellung')
                        with motor_config_lock: config=dict(motor_config)
                        if tracking and (motor_config_error or config['microsteps']!=32 or config['gear_ratio']!=101.25): raise ValueError('Nachführung während der Fotos unterstützt derzeit nur 1/32 und 101,25:1')
                        with cal_lock:
                            if cal_session['busy']: raise ValueError('Eine Aufnahme läuft bereits')
                            new_id=str(time.time_ns()); os.makedirs(os.path.join(root,new_id),exist_ok=False)
                            cal_session.update(id=new_id,count=0,winkel=0,brennweite=None,busy=True,richtung=direction,tracking_during_exposure=tracking,impulse_pro_umdrehung=None,motorimpulse=None,mikroschritte=None,uebersetzung=None,message='Nachkontrollbild wird aufgenommen …')
                        astro_job.update(busy=True,message='Nachkontrollbild wird aufgenommen …',result=None)
                        threading.Thread(target=capture_astro_check,args=(new_id,model),daemon=True).start()
                        self.send(200,b'{}','application/json'); return
                    astro_job.update(busy=True,message='Auswertung startet …',result=None)
                    threading.Thread(target=run_astro,args=args,daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path=='/motor-config':
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512: raise ValueError('Ungültige Anfrage')
                changes=json.loads(self.rfile.read(length))
                with cal_lock:
                    if cal_session['busy']: raise ValueError('Während einer Fahrt oder Aufnahme keine Änderung möglich')
                    result=save_motor_config(changes)
                self.send(200,json.dumps(result).encode(),'application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path=='/motor-test/stop':
            motor_test_cancel.set()
            with lock:
                if ser is not None:
                    try: ser.write(b'S\n')
                    except (serial.SerialException,OSError): pass
            self.send(200,b'{}','application/json'); return
        if self.path=='/motor-test/start':
            reserved=False
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512: raise ValueError('Ungültige Anfrage')
                data=json.loads(self.rfile.read(length)); micro=data.get('micro'); direction=data.get('richtung')
                if type(micro)!=int or micro not in (16,32,64) or direction not in ('0','1'): raise ValueError('Ungültiger Test')
                with series_lock:
                    if series['active']: raise ValueError('Fotoserie läuft')
                with cal_lock:
                    if cal_session['busy']: raise ValueError('Eine andere Fahrt oder Aufnahme läuft')
                    with lock:
                        if ser is None or state['verbindung']!='verbunden' or state['motor']!='aus': raise ValueError('Arduino nicht bereit; Motor muss stehen')
                    save_motor_config({'microsteps':micro})
                    cal_session['busy']=True; reserved=True
                motor_test_cancel.clear()
                with motor_test_lock: motor_test.update(busy=True,impulse=400*micro,fertig=0,message='Test startet …')
                threading.Thread(target=run_motor_test,args=(400*micro,direction),daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e:
                if reserved:
                    with cal_lock: cal_session['busy']=False
                    with motor_test_lock: motor_test['busy']=False
                self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path=='/calibration/stop':
            cal_cancel.set()
            with lock:
                if ser is not None:
                    try: ser.write(b'S\n')
                    except (serial.SerialException,OSError): pass
            self.send(200,b'{}','application/json'); return
        if self.path=='/calibration/auto':
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512: raise ValueError('Ungültige Anfrage')
                data=json.loads(self.rfile.read(length)); direction=data.get('richtung')
                if direction not in ('0','1') or data.get('bestaetigt') is not True: raise ValueError('Mikroschritte, Übersetzung und freien Weg bestätigen')
                if data.get('konfiguration_version')!=2: raise ValueError('Bitte die Seite neu laden')
                with series_lock:
                    if series['active']: raise ValueError('Andere Fotoserie läuft')
                with cal_lock:
                    if cal_session['busy'] or not cal_session['id'] or cal_session['count']!=0: raise ValueError('Bitte zuerst eine neue Gruppe anlegen')
                    with motor_config_lock:
                        if motor_config_error: raise ValueError('Motoreinstellungen erneut speichern: '+motor_config_error)
                        config=dict(motor_config)
                    if data.get('microsteps')!=config['microsteps'] or data.get('gear_ratio')!=config['gear_ratio']: raise ValueError('Motoreinstellungen wurden geändert; Seite aktualisieren')
                    tracking=data.get('nachfuehren',False)
                    if type(tracking)!=bool: raise ValueError('Ungültige Nachführeinstellung')
                    if tracking and (config['microsteps']!=32 or config['gear_ratio']!=101.25): raise ValueError('Nachführung während der Fotos unterstützt derzeit nur 1/32 und 101,25:1')
                    pulses=pulses_per_axis_turn(config)
                    step_count=round(pulses*cal_session['winkel']/360)
                    if not 1<=step_count<=200000: raise ValueError('Zu viele Impulse pro Fahrt; Einstellungen prüfen')
                    with lock:
                        if ser is None or state['verbindung']!='verbunden' or state['motor']!='aus': raise ValueError('Arduino nicht bereit oder Motor läuft')
                        ser.reset_input_buffer(); ser.write(b'V\n')
                        if ser.readline().strip()!=b'VER,1': raise ValueError('Arduino-Firmware unterstützt die Winkelfahrt noch nicht')
                    cal_cancel.clear(); cal_session.update(busy=True,impulse_pro_umdrehung=pulses,motorimpulse=0,richtung=direction,mikroschritte=config['microsteps'],uebersetzung=config['gear_ratio'],tracking_during_exposure=tracking,message=f'Automatik startet: {step_count} Impulse pro Fahrt')
                    sid=cal_session['id']; threading.Thread(target=calibration_auto,args=(sid,step_count,direction),daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path in ('/calibration/new','/calibration/capture'):
            try:
                length=int(self.headers.get('Content-Length','0'))
                if length>512: raise ValueError('Anfrage zu groß')
                data=json.loads(self.rfile.read(length) or b'{}')
                with series_lock:
                    if series['active']: raise ValueError('Bitte zuerst die Fotoserie beenden')
                with cal_lock:
                    if cal_session['busy']: raise ValueError('Aufnahme läuft bereits')
                    if self.path=='/calibration/new':
                        angle=data.get('winkel'); focal=data.get('brennweite')
                        if type(angle) not in (int,float) or not 1<=angle<=30 or type(focal) not in (int,float) or not 1<=focal<=2000: raise ValueError('Winkel und Brennweite prüfen')
                        sid=str(time.time_ns()); os.makedirs(os.path.join('/home/david/startracker/kalibrierungen',sid),exist_ok=False)
                        cal_session.update(id=sid,count=0,winkel=angle,brennweite=focal,impulse_pro_umdrehung=None,motorimpulse=None,message='Bereit für Bild 1; Montierung und Achse fixieren')
                    else:
                        if not cal_session['id'] or cal_session['count']>=3: raise ValueError('Bitte zuerst eine neue Gruppe anlegen')
                        sid=cal_session['id']; number=cal_session['count']+1
                        cal_session.update(busy=True,message=f'Bild {number} wird aufgenommen und auf den Pi kopiert …')
                        threading.Thread(target=calibration_capture,args=(sid,number),daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path=='/context':
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512: raise ValueError('Ungültige Anfrage')
                data=json.loads(self.rfile.read(length)); ms=data.get('zeit_utc_ms')
                if type(ms) not in (int,float) or not 946684800000 <= ms <= 4102444800000: raise ValueError('Ungültige Uhrzeit')
                has_location='breite' in data or 'laenge' in data
                if has_location and (type(data.get('breite')) not in (int,float) or type(data.get('laenge')) not in (int,float) or not -90<=data['breite']<=90 or not -180<=data['laenge']<=180): raise ValueError('Ungültiger Standort')
                if has_location:
                    source=data.get('quelle','manuell'); accuracy=data.get('genauigkeit_m'); stamp=data.get('standort_zeit_utc_ms',ms)
                    if source not in ('gps','manuell') or (accuracy is not None and (type(accuracy) not in (int,float) or not 0<=accuracy<=10000000)) or type(stamp) not in (int,float) or not 946684800000<=stamp<=4102444800000: raise ValueError('Ungültige Standortangaben')
                    location={'breite':data['breite'],'laenge':data['laenge'],'quelle':source,'genauigkeit_m':accuracy,'standort_zeit_utc_ms':stamp}
                with phone_lock:
                    if has_location:
                        tmp=LOCATION_PATH+'.tmp'
                        with open(tmp,'w',encoding='utf-8') as f: json.dump(location,f,ensure_ascii=False)
                        os.replace(tmp,LOCATION_PATH)
                        phone_context.update(location)
                    phone_context.update(zeit_utc_ms=ms,empfangen_monotonic=time.monotonic())
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path=='/camera/raw-download':
            try:
                with cal_lock:
                    if cal_session['busy']: raise ValueError('Kalibrierungsaufnahme läuft')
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
                    with cal_lock:
                        if cal_session['busy']: raise ValueError('Kalibrierungsaufnahme läuft')
                    count=data.get('count'); delay=data.get('delay')
                    if type(count)!=int or not 1<=count<=1000 or type(delay) not in (int,float) or not 0<=delay<=3600: raise ValueError('Anzahl 1–1000 und Pause 0–3600 Sekunden eingeben')
                    with series_lock:
                        if series['active']: raise ValueError('Eine Serie läuft bereits')
                        series_stop.clear(); series.update(active=True,done=0,total=count,message='Startet',test_id=None)
                    threading.Thread(target=run_series,args=(count,delay),daemon=True).start()
                self.send(200,b'{}','application/json')
            except Exception as e: self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
            return
        if self.path.startswith('/camera/'):
            try:
                with cal_lock:
                    if cal_session['busy']: raise RuntimeError('Kalibrierungsaufnahme läuft')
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
        if self.path=='/start':
            with cal_lock:
                if cal_session['busy']: return self.send(409,b'Kameraaufnahme laeuft','text/plain')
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
def start_https():
    cert='/home/david/startracker/tls/server.crt'; key='/home/david/startracker/tls/server.key'
    if not (os.path.isfile(cert) and os.path.isfile(key)): return
    try:
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(cert,key)
        server=http.server.ThreadingHTTPServer(('0.0.0.0',8443),Handler)
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
    except (OSError,ssl.SSLError) as exc: print('HTTPS konnte nicht gestartet werden:',exc,flush=True)
start_https()
http.server.ThreadingHTTPServer(('0.0.0.0',8080),Handler).serve_forever()
