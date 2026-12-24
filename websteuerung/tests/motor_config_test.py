"""Check persisted motor settings and generated calibration controls."""
import json, pathlib, sys, tempfile, types
sys.path.insert(0,str(pathlib.Path(__file__).parent.parent))
serial=types.ModuleType('serial'); serial.SerialException=OSError
sys.modules['serial']=serial
sys.modules['gphoto2']=types.ModuleType('gphoto2')
source=(pathlib.Path(__file__).parent.parent/'server.py').read_text(encoding='utf-8')
source=source.split('\nthreading.Thread(target=worker,daemon=True).start()')[0]
app={'__name__':'startracker_config_test'}
exec(compile(source,'server.py','exec'),app)
with tempfile.TemporaryDirectory() as directory:
    app['MOTOR_CONFIG_PATH']=str(pathlib.Path(directory)/'motor_config.json')
    config=app['save_motor_config']({'microsteps':32,'gear_ratio':101.25})
    assert app['pulses_per_axis_turn'](config)==1296000
    assert round(app['pulses_per_axis_turn'](config)*10/360)==36000
    assert json.loads(pathlib.Path(app['MOTOR_CONFIG_PATH']).read_text())==config
    config=app['save_motor_config']({'microsteps':16})
    assert config['gear_ratio']==101.25 and app['pulses_per_axis_turn'](config)==648000
    for bad in (0,-1,float('nan'),float('inf')):
        try: app['save_motor_config']({'gear_ratio':bad})
        except ValueError: pass
        else: raise AssertionError('Ungültige Übersetzung wurde akzeptiert')
    assert json.loads(pathlib.Path(app['MOTOR_CONFIG_PATH']).read_text())==config
page=app['PAGE']
assert 'id="calSteps"' not in page
assert 'id="calGear"' in page and 'konfiguration_version:2' in page
assert 'onchange="saveMotorConfig' in page
print('OK: Mikroschritte, Übersetzung, Persistenz und Kalibrierungsoberfläche')
