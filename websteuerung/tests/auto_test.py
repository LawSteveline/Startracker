"""Exercise the automatic sequence without a camera or a physical motor."""
import sys, types, pathlib, threading, time
sys.path.insert(0,str(pathlib.Path(__file__).parent.parent))
serial=types.ModuleType('serial'); serial.SerialException=OSError
sys.modules['serial']=serial
sys.modules['gphoto2']=types.ModuleType('gphoto2')
source=(pathlib.Path(__file__).parent.parent/'server.py').read_text(encoding='utf-8')
source=source.split('\nthreading.Thread(target=worker,daemon=True).start()')[0]
app={'__name__':'startracker_test'}
exec(compile(source,'server.py','exec'),app)
events=[]
class FakeSerial:
    def reset_input_buffer(self): pass
    def readline(self): return b'VER,1\n'
    def write(self, data):
        value=data.decode().strip()
        if value.startswith('M'):
            direction,count,ident=value[1:].split(',')
            events.append(('move',direction,int(count)))
            app['move_state'].update(state='D',id=int(ident),done=int(count),target=int(count))
        return len(data)
app['ser']=FakeSerial()
app['state'].update(motor='aus',verbindung='verbunden')
app['cal_session'].update(id='test',count=0,busy=True,winkel=10,brennweite=150,impulse_pro_umdrehung=36000,motorimpulse=0)
def capture(sid,number,keep_busy=False):
    events.append(('photo',number,app['cal_session']['motorimpulse']))
    app['cal_session']['count']=number
    return True
app['calibration_capture']=capture
app['last_visit']=0  # Simulate a closed phone page for the entire sequence.
app['calibration_auto']('test',1000,'0')
assert events == [('photo',1,0),('move','0',1000),('photo',2,1000),('move','0',1000),('photo',3,2000)], events
assert app['cal_session']['busy'] is False
print('OK: photo, move, photo, move, photo; cumulative pulses')
events.clear(); app['cal_session']['busy']=True
app['motor_test'].update(busy=True,impulse=12800,fertig=0,message='Start')
app['last_visit']=0
app['run_motor_test'](12800,'1')
assert events == [('move','1',12800)], events
assert app['motor_test']['fertig']==12800 and app['motor_test']['busy'] is False
assert app['cal_session']['busy'] is False
print('OK: motor rotation test counts 12800 pulses')
heartbeat=[]
class WorkerSerial:
    def write(self,data): heartbeat.append(data)
    def readline(self): return b'RUN\n'
class StopWorker(BaseException): pass
class SimulatedTime:
    def monotonic(self): return 10000
    def sleep(self,seconds): raise StopWorker()
app['time']=SimulatedTime(); app['ser']=WorkerSerial(); app['last_visit']=0
try: app['worker']()
except StopWorker: pass
assert heartbeat==[b'H\n'], heartbeat
assert app['state']['motor']=='läuft'
print('OK: watchdog heartbeat continues with no browser')
