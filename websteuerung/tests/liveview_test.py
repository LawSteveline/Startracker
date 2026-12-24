"""Exercise MJPEG framing, shared producer and camera release without hardware."""
import pathlib,sys,threading,time
sys.path.insert(0,str(pathlib.Path(__file__).parent.parent))
import liveview
original=liveview.subprocess.Popen
created=[]
class Pipe:
    def __init__(self,proc): self.proc=proc; self.parts=[b'garbage\xff',b'\xd8abc\xff',b'\xd9\xff\xd8def\xff\xd9']
    def read(self,n):
        if self.parts: return self.parts.pop(0)
        self.proc.stopped.wait(5); return b''
    def close(self): pass
class Process:
    def __init__(self,*args,**kwargs): self.stopped=threading.Event(); self.stdout=Pipe(self); created.append(self)
    def poll(self): return 0 if self.stopped.is_set() else None
    def terminate(self): self.stopped.set()
    def kill(self): self.stopped.set()
    def wait(self,timeout=None): self.stopped.wait(timeout); return 0
liveview.subprocess.Popen=Process
try:
    lock=threading.Lock(); producer=liveview.LiveView(lock)
    producer.attach(); producer.attach()
    deadline=time.monotonic()+2
    while producer.sequence<2 and time.monotonic()<deadline: time.sleep(.01)
    frame,sequence=producer.next_frame(-1)
    assert len(created)==1 and sequence==2 and frame==b'\xff\xd8def\xff\xd9'
    producer.detach(); assert lock.locked()
    producer.stop(); producer.detach()
    assert not lock.locked() and created[0].poll()==0
    print('OK: fragmented MJPEG frames, shared stream, release camera')
finally: liveview.subprocess.Popen=original
