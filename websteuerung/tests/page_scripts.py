import json, pathlib, sys, types
sys.path.insert(0,str(pathlib.Path(__file__).parent.parent))
from html.parser import HTMLParser
serial=types.ModuleType('serial'); serial.SerialException=OSError
sys.modules['serial']=serial
sys.modules['gphoto2']=types.ModuleType('gphoto2')
source=(pathlib.Path(__file__).parent.parent/'server.py').read_text(encoding='utf-8')
source=source.split('\nthreading.Thread(target=worker,daemon=True).start()')[0]
app={'__name__':'startracker_page_test'}
exec(compile(source,'server.py','exec'),app)
class Scripts(HTMLParser):
    def __init__(self): super().__init__(); self.parts=[]; self.inside=False
    def handle_starttag(self,tag,attrs):
        if tag=='script': self.inside=True; self.parts.append('')
    def handle_endtag(self,tag):
        if tag=='script': self.inside=False
    def handle_data(self,data):
        if self.inside: self.parts[-1]+=data
parser=Scripts();parser.feed(app['PAGE'])
print(json.dumps(parser.parts,ensure_ascii=True))
