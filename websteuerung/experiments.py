"""Capture the existing JPEG live view to a small, dependency-free MJPEG AVI."""
import json
import os
import struct
import threading
import time


def jpeg_size(data):
    if not data.startswith(b'\xff\xd8'):
        raise ValueError('Kein gueltiges JPEG-Bild')
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 255:
            pos += 1
            continue
        while pos < len(data) and data[pos] == 255:
            pos += 1
        marker = data[pos]; pos += 1
        if marker in (0xd8, 0xd9, 0x01) or 0xd0 <= marker <= 0xd7:
            continue
        if pos + 2 > len(data): break
        length = int.from_bytes(data[pos:pos+2], 'big')
        if length < 2 or pos + length > len(data): break
        if marker in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf):
            return (int.from_bytes(data[pos+5:pos+7], 'big'), int.from_bytes(data[pos+3:pos+5], 'big'))
        pos += length
    raise ValueError('JPEG-Bildgroesse fehlt')


def chunk(name, data):
    return name + struct.pack('<I', len(data)) + data + (b'\0' if len(data) % 2 else b'')


class MjpegAvi:
    def __init__(self, path, width, height):
        self.file = open(path, 'w+b')
        self.width, self.height = width, height
        self.index = []
        self.max_size = 0
        self.file.write(self._header(1.0, 0, 0))
        self.movi_start = self.file.tell() - 4

    def _header(self, fps, count, movi_bytes):
        rate = max(1, round(fps * 1000))
        avih = struct.pack('<14I', round(1000000 / fps), 0, 0, 0x10, count, 0, 1, self.max_size, self.width, self.height, 0, 0, 0, 0)
        strh = struct.pack('<4s4sIHHIIIIIIIIhhhh', b'vids', b'MJPG', 0, 0, 0, 0, 1000, rate, 0, count, self.max_size, 0xffffffff, 0, 0, 0, self.width, self.height)
        strf = struct.pack('<IiiHH4sIiiII', 40, self.width, self.height, 1, 24, b'MJPG', self.width*self.height*3, 0, 0, 0, 0)
        stream = b'strl' + chunk(b'strh', strh) + chunk(b'strf', strf)
        hdrl = b'hdrl' + chunk(b'avih', avih) + chunk(b'LIST', stream)
        return b'RIFF' + struct.pack('<I', 0) + b'AVI ' + chunk(b'LIST', hdrl) + b'LIST' + struct.pack('<I', movi_bytes + 4) + b'movi'

    def add(self, data):
        self.index.append((self.file.tell() - self.movi_start, len(data)))
        self.max_size = max(self.max_size, len(data))
        self.file.write(chunk(b'00dc', data))

    def close(self, fps):
        end = self.file.tell()
        movi_bytes = end - self.movi_start - 4
        idx = b''.join(struct.pack('<4sIII', b'00dc', 0x10, offset, size) for offset, size in self.index)
        self.file.write(chunk(b'idx1', idx))
        size = self.file.tell() - 8
        self.file.seek(0)
        self.file.write(self._header(fps, len(self.index), movi_bytes))
        self.file.seek(4); self.file.write(struct.pack('<I', size))
        self.file.close()


class PreviewRecorder:
    def __init__(self, live, root):
        self.live, self.root = live, root
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.state = {'active': False, 'message': 'Bereit', 'id': '', 'frames': 0, 'duration': 0}

    def status(self):
        with self.lock: return dict(self.state)

    def start(self, seconds):
        if type(seconds) not in (int, float) or not 1 <= seconds <= 600:
            raise ValueError('Aufnahmedauer muss zwischen 1 und 600 Sekunden liegen')
        with self.lock:
            if self.state['active']: raise ValueError('Videoaufnahme laeuft bereits')
            sid = str(time.time_ns())
            self.stop_event.clear()
            self.state.update(active=True, message='Livebild wird gestartet', id=sid, frames=0, duration=0)
            try: threading.Thread(target=self._run, args=(sid, seconds), daemon=True).start()
            except Exception:
                self.state['active'] = False
                raise
        return sid

    def stop(self):
        self.stop_event.set()

    def _run(self, sid, seconds):
        writer = None; stamps = []; error = None; attached = False
        directory = os.path.join(self.root, sid)
        try:
            os.makedirs(directory, exist_ok=False)
            self.live.attach(); attached = True
            start = time.monotonic(); last = -1
            while not self.stop_event.is_set() and time.monotonic()-start < seconds:
                frame, seq = self.live.next_frame(last, timeout=1)
                if frame is None:
                    with self.live.condition: problem = self.live.error or ('Livebild beendet' if self.live.stopping else None)
                    if problem: raise RuntimeError(problem)
                    continue
                if seq == last: continue
                last = seq
                stamp = time.monotonic() - start
                if writer is None:
                    width, height = jpeg_size(frame)
                    writer = MjpegAvi(os.path.join(directory, 'vorschau.avi.part'), width, height)
                writer.add(frame); stamps.append(round(stamp, 6))
                with self.lock: self.state.update(message='Livebild wird aufgenommen', frames=len(stamps), duration=round(stamp, 1))
            if not stamps: raise RuntimeError('Kein Livebild empfangen')
        except Exception as exc:
            error = str(exc)
        finally:
            if attached: self.live.detach()
            try:
                if writer:
                    fps = (len(stamps)-1)/(stamps[-1]-stamps[0]) if len(stamps)>1 and stamps[-1]>stamps[0] else 1.0
                    writer.close(fps)
                    os.replace(os.path.join(directory, 'vorschau.avi.part'), os.path.join(directory, 'vorschau.avi'))
                    with open(os.path.join(directory, 'zeiten.json'), 'w', encoding='utf-8') as f:
                        json.dump({'sekunden_pro_bild': stamps, 'mittlere_fps': fps, 'hinweis': 'AVI nutzt mittlere Bildrate; Einzelbildzeiten sind relativ zum Aufnahmestart.'}, f, ensure_ascii=False)
            except Exception as exc:
                error = 'Video konnte nicht fertiggestellt werden: '+str(exc)
            with self.lock: self.state.update(active=False, message=('Fehler: '+error if error else 'Video gespeichert'))
