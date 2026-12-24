"""An exposure failure must still stop tracking, without connected hardware."""
import pathlib,sys,types
sys.path.insert(0,str(pathlib.Path(__file__).parent.parent))
serial=types.ModuleType('serial');serial.SerialException=OSError
sys.modules['serial']=serial;sys.modules['gphoto2']=types.ModuleType('gphoto2')
source=(pathlib.Path(__file__).parent.parent/'server.py').read_text(encoding='utf-8').split('\nthreading.Thread(target=worker,daemon=True).start()')[0]
app={'__name__':'capture_test'};exec(compile(source,'server.py','exec'),app)
writes=[]
class Port:
    def write(self,data): writes.append(data)
app['ser']=Port();app['state']['verbindung']='verbunden'
app['cal_session'].update(busy=True,tracking_during_exposure=True,richtung='0')
def camera(*args):
    if args[0]=='--get-config': return b'Current: RAW\n'
    raise RuntimeError('simulated camera failure')
app['camera_command']=camera
assert app['calibration_capture']('test',1,keep_busy=True) is False
assert writes==[b'S\n',b'G00\n',b'S\n'],writes
print('OK: tracking stops after camera error')
