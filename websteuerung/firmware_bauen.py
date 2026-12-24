"""Compile tracker firmware with the locally installed Arduino AVR toolchain."""
from pathlib import Path
import os, subprocess, tempfile
base=Path(os.environ['LOCALAPPDATA'])/'Arduino15/packages/arduino'
core=base/'hardware/avr/1.8.8/cores/arduino'
variant=base/'hardware/avr/1.8.8/variants/standard'
tools=base/'tools/avr-gcc/7.3.0-atmel3.6.1-arduino7/bin'
env=os.environ.copy(); env['PATH']=str(tools)+os.pathsep+env['PATH']
common=['-mmcu=atmega328p','-DF_CPU=16000000L','-DARDUINO=10819','-DARDUINO_AVR_NANO','-DARDUINO_ARCH_AVR','-Os','-ffunction-sections','-fdata-sections','-I'+str(core),'-I'+str(variant)]
root=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as d:
    build=Path(d); objs=[]
    sources=list(core.glob('*.c'))+list(core.glob('*.cpp'))+list(core.glob('*.S'))+[root/'steuerung.ino.cpp']
    for i,src in enumerate(sources):
        obj=build/(str(i)+'.o'); tool='avr-g++' if src.suffix=='.cpp' else 'avr-gcc'
        flags=['-std=gnu++11','-fno-exceptions','-fno-threadsafe-statics'] if tool=='avr-g++' else []
        subprocess.run([str(tools/(tool+'.exe')),*common,*flags,'-c',str(src),'-o',str(obj)],check=True,env=env); objs.append(str(obj))
    elf=build/'firmware.elf'
    subprocess.run([str(tools/'avr-gcc.exe'),'-mmcu=atmega328p','-Os','-Wl,--gc-sections',*objs,'-lm','-o',str(elf)],check=True,env=env)
    out=root/'steuerung_rampe.hex'
    subprocess.run([str(tools/'avr-objcopy.exe'),'-O','ihex','-R','.eeprom',str(elf),str(out)],check=True,env=env)
    subprocess.run([str(tools/'avr-size.exe'),str(elf)],check=True,env=env)
    print('Erzeugt:',out)
