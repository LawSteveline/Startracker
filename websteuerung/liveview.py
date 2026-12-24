"""One shared gphoto2 MJPEG producer; camera access is coordinated by caller."""
import subprocess, threading, time

class LiveView:
    def __init__(self,camera_lock):
        self.camera_lock=camera_lock
        self.condition=threading.Condition()
        self.thread=None; self.process=None; self.stopping=False
        self.clients=0; self.frame=None; self.frame_monotonic=None; self.sequence=0; self.error=None

    def attach(self):
        with self.condition:
            self.clients+=1
            if self.thread is None or not self.thread.is_alive():
                self.stopping=False; self.frame=None; self.frame_monotonic=None; self.error=None
                self.thread=threading.Thread(target=self._run,daemon=True)
                self.thread.start()
            self.condition.notify_all()

    def detach(self):
        with self.condition:
            self.clients=max(0,self.clients-1)
            if self.clients==0:
                timer=threading.Timer(2,self._stop_if_unused); timer.daemon=True; timer.start()

    def _stop_if_unused(self):
        self.stop(only_if_unused=True)

    def stop(self,only_if_unused=False):
        with self.condition:
            if only_if_unused and self.clients: return
            self.stopping=True; proc=self.process; thread=self.thread
            self.condition.notify_all()
        if proc and proc.poll() is None:
            try: proc.terminate()
            except OSError: pass
        if thread and thread is not threading.current_thread():
            thread.join(5)
            if thread.is_alive() and proc and proc.poll() is None:
                try: proc.kill()
                except OSError: pass
                thread.join(2)
            if thread.is_alive(): raise RuntimeError('Livebild konnte nicht beendet werden')

    def next_frame(self,last,timeout=8):
        with self.condition:
            self.condition.wait_for(lambda:(self.frame is not None and self.sequence!=last) or self.stopping or self.error,timeout)
            if self.stopping or self.error: return None,last
            return self.frame,self.sequence

    def _run(self):
        proc=None
        try:
            with self.camera_lock:
                with self.condition:
                    if self.stopping: return
                    proc=subprocess.Popen(['gphoto2','--stdout','--capture-movie'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
                    self.process=proc
                buf=bytearray()
                while True:
                    chunk=proc.stdout.read(65536)
                    if not chunk: break
                    buf.extend(chunk)
                    while True:
                        start=buf.find(b'\xff\xd8')
                        if start<0:
                            if len(buf)>2: del buf[:-2]
                            break
                        end=buf.find(b'\xff\xd9',start+2)
                        if end<0:
                            if start: del buf[:start]
                            if len(buf)>8*1024*1024: raise RuntimeError('Ungültiger Livebild-Datenstrom')
                            break
                        frame=bytes(buf[start:end+2]); del buf[:end+2]
                        with self.condition:
                            if self.stopping: return
                            self.frame=frame; self.frame_monotonic=time.monotonic(); self.sequence+=1; self.condition.notify_all()
                with self.condition:
                    if not self.stopping: self.error='Kamera liefert kein Livebild mehr'
        except Exception as exc:
            with self.condition: self.error=str(exc)
        finally:
            if proc:
                if proc.poll() is None:
                    try: proc.terminate(); proc.wait(timeout=2)
                    except (OSError,subprocess.TimeoutExpired): proc.kill(); proc.wait()
                if proc.stdout: proc.stdout.close()
            with self.condition:
                self.process=None; self.condition.notify_all()
