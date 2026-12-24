import os, threading, traceback
from datetime import datetime, timezone, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
import cv2
import numpy as np
from auswertung import OpenCVStarDetector, evaluate, exif_local_time, solve_stars

ROOT=Path(__file__).resolve().parent
root=tk.Tk(); root.title('Startracker – Dreipunkt-Ausrichtung'); root.geometry('1050x780')
paths=[tk.StringVar() for _ in range(3)]; times=[tk.StringVar() for _ in range(3)]
sample=ROOT.parent/'data'/'5DM46621.CR2'
if sample.is_file():
    paths[0].set(str(sample))
    sample_time=exif_local_time(sample)
    if sample_time:
        try: times[0].set(datetime.strptime(sample_time,'%Y:%m:%d %H:%M:%S').strftime('%Y-%m-%d %H:%M:%S'))
        except ValueError: pass
lat=tk.StringVar(); lon=tk.StringVar(); offset=tk.StringVar(value=str(datetime.now().astimezone().utcoffset().total_seconds()/3600))
frame=ttk.Frame(root,padding=12); frame.pack(fill='both',expand=True)
ttk.Label(frame,text='Dreipunkt-Polausrichtung – PC-Test',font=('Segoe UI',16,'bold')).pack(anchor='w')
ttk.Label(frame,text='Drei Sternbilder in zeitlicher Reihenfolge; Zeiten sind Aufnahmebeginn in Kamerazeit.').pack(anchor='w',pady=(0,8))
rows=ttk.Frame(frame); rows.pack(fill='x')
def browse(i):
    p=filedialog.askopenfilename(filetypes=[('Aufnahmen','*.cr2 *.CR2 *.jpg *.jpeg *.png *.tif *.tiff'),('Alle','*.*')])
    if p:
        paths[i].set(p); t=exif_local_time(p)
        if t:
            try: times[i].set(datetime.strptime(t,'%Y:%m:%d %H:%M:%S').strftime('%Y-%m-%d %H:%M:%S'))
            except ValueError: pass
for i in range(3):
    ttk.Label(rows,text=f'Bild {i+1}').grid(row=i,column=0,sticky='w',pady=3)
    ttk.Entry(rows,textvariable=paths[i],width=65).grid(row=i,column=1,sticky='ew',padx=4)
    ttk.Button(rows,text='Öffnen',command=lambda i=i:browse(i)).grid(row=i,column=2)
    ttk.Entry(rows,textvariable=times[i],width=21).grid(row=i,column=3,padx=4)
rows.columnconfigure(1,weight=1)
params=ttk.Frame(frame); params.pack(fill='x',pady=10)
for col,(label,var) in enumerate([('Breite °',lat),('Länge °',lon),('UTC-Versatz der Kamera in Stunden',offset)]):
    ttk.Label(params,text=label).grid(row=0,column=2*col); ttk.Entry(params,textvariable=var,width=12).grid(row=0,column=2*col+1,padx=(3,14))
ttk.Label(frame,text='Zeiten z. B. 2026-12-13 20:30:00; UTC-Versatz +1 im Winter, +2 im Sommer (Deutschland).').pack(anchor='w')
buttons=ttk.Frame(frame); buttons.pack(fill='x',pady=8)
log=tk.Text(frame,height=11,wrap='word'); log.pack(fill='x')
image_label=ttk.Label(frame); image_label.pack(fill='both',expand=True)
def output(s): root.after(0,lambda: (log.insert('end',str(s)+'\n'),log.see('end')))
def show_stars():
    def task():
        try:
            p=paths[0].get()
            if not p: raise ValueError('Bitte zuerst Bild 1 auswählen')
            output('Suche Sterne …'); d=OpenCVStarDetector().detect(p)
            # Brighten only the display, not the pixels used to find stars.
            lut=np.array([round((i/255)**0.4*255) for i in range(256)],dtype=np.uint8)
            img=cv2.LUT(d.image,lut)
            for x,y in d.xy: cv2.circle(img,(round(x),round(y)),12,(0,0,255),2)
            h,w=img.shape[:2]; scale=min(900/w,360/h,1)
            img=cv2.resize(img,(int(w*scale),int(h*scale)))
            photo=ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img,cv2.COLOR_BGR2RGB)))
            def display(): image_label.configure(image=photo); image_label.image=photo
            root.after(0,display); output(f'{len(d.xy)} mögliche Sterne markiert. Nicht jede Markierung muss ein Stern sein.')
        except Exception as e: output('Fehler: '+str(e))
    threading.Thread(target=task,daemon=True).start()
def solve_one():
    def task():
        try:
            p=paths[0].get()
            if not Path(p).is_file(): raise ValueError('Bitte zuerst Bild 1 auswählen')
            output('Bild 1: Sterne suchen und Sternkatalog abgleichen …')
            detected=OpenCVStarDetector().detect(p)
            ra,dec=solve_stars(detected,ROOT/'indizes')
            output(f'Bildmitte: RA {ra:.5f}° ({ra/15:.5f} h), Deklination {dec:+.5f}°; {len(detected.xy)} Sternkandidaten.')
        except Exception as e: output('Sternabgleich fehlgeschlagen: '+str(e))
    threading.Thread(target=task,daemon=True).start()
def run():
    try:
        files=[v.get() for v in paths]
        if any(not Path(p).is_file() for p in files): raise ValueError('Bitte alle drei Bilder auswählen')
        latitude=float(lat.get().replace(',','.')); longitude=float(lon.get().replace(',','.'))
        tz=timezone(timedelta(hours=float(offset.get().replace(',','.'))))
        utc=[datetime.strptime(v.get(),'%Y-%m-%d %H:%M:%S').replace(tzinfo=tz).astimezone(timezone.utc).isoformat() for v in times]
    except Exception as e: messagebox.showerror('Eingaben prüfen',str(e)); return
    solve_btn.config(state='disabled'); output('Auswertung gestartet. Je nach Bildfeld kann der Sternabgleich dauern …')
    def task():
        try:
            correction,fields=evaluate(files,utc,latitude,longitude,ROOT/'indizes',output)
            for i,f in enumerate(fields,1): output(f"Bild {i}: {f['sterne']} Sterne · RA {f['ra']:.4f}° · Deklination {f['dec']:.4f}°")
            output(f"Achse: Höhe {correction['alt']:.3f}°, Azimut {correction['az']:.3f}°")
            output(f"Korrektur: Höhe {correction['alt_korrektur']:+.3f}°, Azimut {correction['az_korrektur']:+.3f}° (Azimut positiv Richtung Osten)")
            output(f"Gesamtabweichung: {correction['gesamtfehler']:.3f}°. Vor mechanischer Verstellung mit bekannten Testdaten überprüfen!")
        except Exception as e: output('Auswertung fehlgeschlagen: '+str(e))
        finally: root.after(0,lambda:solve_btn.config(state='normal'))
    threading.Thread(target=task,daemon=True).start()
def make_report():
    try:
        files=[Path(v.get()).resolve() for v in paths]
        if any(not p.is_file() for p in files) or len({p.parent for p in files})!=1: raise ValueError('Bitte drei Bilder aus derselben Aufnahmegruppe wählen')
        latitude=float(lat.get().replace(',','.')); longitude=float(lon.get().replace(',','.'))
    except Exception as e: messagebox.showerror('Eingaben prüfen',str(e)); return
    output('Grafischer Bericht wird erstellt …')
    def task():
        try:
            from bericht import report
            report(files[0].parent,latitude,longitude)
            path=files[0].parent/'auswertung'/'bericht.html'; output('Bericht: '+str(path)); os.startfile(path)
        except Exception as e: output('Bericht fehlgeschlagen: '+str(e))
    threading.Thread(target=task,daemon=True).start()
def run_followup():
    image=Path(paths[0].get())
    if not image.is_file(): messagebox.showerror('Eingaben prüfen','Bitte das Nachkontrollbild als Bild 1 wählen'); return
    model=filedialog.askopenfilename(title='Ergebnis der Drei-Bilder-Auswertung wählen',filetypes=[('Auswertung','ergebnis.json'),('JSON','*.json')])
    if not model: return
    meta=image.with_name(image.name[:2]+'_daten.json'); utc=None
    if not meta.exists():
        try:
            tz=timezone(timedelta(hours=float(offset.get().replace(',','.'))))
            utc=datetime.strptime(times[0].get(),'%Y-%m-%d %H:%M:%S').replace(tzinfo=tz).astimezone(timezone.utc).isoformat()
        except Exception as e: messagebox.showerror('Aufnahmezeit prüfen',str(e)); return
    output('Einzelbild-Nachkontrolle wird berechnet …')
    def task():
        try:
            from nachkontrolle import followup
            followup(model,image,utc)
            path=image.parent/'auswertung_nachkontrolle'/'nachkontrolle.html'; output('Nachkontrolle: '+str(path)); os.startfile(path)
        except Exception as e: output('Nachkontrolle fehlgeschlagen: '+str(e))
    threading.Thread(target=task,daemon=True).start()
ttk.Button(buttons,text='Sterne in Bild 1 anzeigen',command=show_stars).pack(side='left',padx=4)
ttk.Button(buttons,text='Bild 1 am Himmel finden',command=solve_one).pack(side='left',padx=4)
solve_btn=ttk.Button(buttons,text='Drei Bilder auswerten',command=run); solve_btn.pack(side='left',padx=4)
ttk.Button(buttons,text='Bericht zur Gruppe',command=make_report).pack(side='left',padx=4)
ttk.Button(buttons,text='Einzelbild nachkontrollieren',command=run_followup).pack(side='left',padx=4)
ttk.Label(frame,text='Prototyp: Ergebnisse sind noch nicht mit echten drei Tracker-Bildern verifiziert.').pack(anchor='w')
root.mainloop()
