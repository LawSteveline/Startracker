"""Read version and stopped state without starting the motor."""
import time, serial
with serial.Serial('/dev/ttyUSB0',9600,timeout=2) as port:
    time.sleep(2)
    port.reset_input_buffer()
    port.write(b'V\n')
    version=port.readline().decode().strip()
    port.write(b'H\n')
    state=port.readline().decode().strip()
    print('Version:',version,'Zustand:',state)
    if version!='VER,1' or state!='STOP': raise SystemExit('Firmware oder Stoppzustand unerwartet')
