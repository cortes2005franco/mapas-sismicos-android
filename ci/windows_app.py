"""Windows edition: same engine and offline atlas as Android 0.4.19."""
import os,sys,json,shutil,queue,traceback
from pathlib import Path
from datetime import datetime
from threading import Thread
from time import perf_counter
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from mobile_settings import VISTAS,parsed_coordinates
from android_epicenter import ICON_NAMES,SIZE_VALUES,selection

VERSION="0.4.19"
HOME=Path(sys.executable).resolve().parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parent
DATA=HOME/"data"
EXPORT=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"MapasSismicos"/"imagenes"
BG="#16232e"
FG="#e5eef5"
BLUE="#33526e"
GREEN="#8ce89c"
YELLOW="#ffdb61"
LIGHTBLUE="#85c9ff"

def generate_map(lat,lon,span,icon,percent,only,language,target,notify=None):
    from mobile_data import base_ready
    import engine
    if not base_ready(DATA):
        raise RuntimeError("Falta el atlas offline. Extrae el ZIP completo, incluida la carpeta data.")
    engine.DATA=DATA
    return Path(engine.generate(lat,lon,resolution=(2160,2700),span_km=span,
        style="sentinel_2016",output=target,notify=notify,icon=icon,
        icon_percent=percent,countries_only=only,language=language))

class Desktop:
    def __init__(self,root):
        self.root=root
        root.title("Mapas Sísmicos "+VERSION+" — Windows")
        root.geometry("1050x740")
        root.minsize(650,500)
        root.configure(bg=BG)
        self.last=None
        self.cached=None
        self.busy=False
        self.events=queue.Queue()
        self.photo=None
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox",fieldbackground=BLUE,background=BLUE,foreground=FG,padding=4)
        style.map("TCombobox",fieldbackground=[("readonly",BLUE)],foreground=[("readonly",FG)],
                  selectbackground=[("readonly",BLUE)],selectforeground=[("readonly",FG)])
        style.configure("Distance.TCombobox",background=YELLOW,foreground=BG)
        style.map("Distance.TCombobox",fieldbackground=[("readonly",YELLOW)],foreground=[("readonly",BG)],
                  selectbackground=[("readonly",YELLOW)],selectforeground=[("readonly",BG)])
        style.configure("Horizontal.TProgressbar",background=GREEN,troughcolor=BLUE)
        root.columnconfigure(1,weight=1)
        root.rowconfigure(0,weight=1)
        sidebar=tk.Frame(root,bg=BG)
        sidebar.grid(row=0,column=0,sticky="nsew")
        sidebar.rowconfigure(0,weight=1)
        sidebar.columnconfigure(0,weight=1)
        canvas=tk.Canvas(sidebar,bg=BG,width=350,highlightthickness=0)
        canvas.grid(row=0,column=0,sticky="nsew")
        scroll=ttk.Scrollbar(sidebar,orient="vertical",command=canvas.yview)
        scroll.grid(row=0,column=1,sticky="ns")
        canvas.configure(yscrollcommand=scroll.set)
        left=tk.Frame(canvas,bg=BG,padx=12,pady=8)
        child=canvas.create_window((0,0),window=left,anchor="nw")
        left.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(child,width=e.width))
        canvas.bind("<MouseWheel>",lambda e:canvas.yview_scroll(-int(e.delta/120),"units"))
        left.columnconfigure(0,weight=1)
        right=tk.Frame(root,bg="#101a22",padx=12,pady=12)
        right.grid(row=0,column=1,sticky="nsew",padx=10,pady=10)
        right.columnconfigure(0,weight=1)
        right.rowconfigure(1,weight=1)
        def label(text,bold=False):
            tk.Label(left,text=text,bg=BG,fg=FG,anchor="w",
                     font=("Segoe UI",12 if bold else 10,"bold" if bold else "normal")).grid(sticky="ew",pady=(5,2))
        def combo(title,values,default,sty="TCombobox"):
            label(title)
            v=tk.StringVar(value=default)
            ttk.Combobox(left,textvariable=v,values=values,state="readonly",
                         style=sty,font=("Segoe UI",10)).grid(sticky="ew")
            return v
        def button(text,command,color=BLUE,foreground=FG):
            b=tk.Button(left,text=text,command=command,bg=color,fg=foreground,
                        activebackground=color,activeforeground=foreground,relief="flat",
                        cursor="hand2",font=("Segoe UI",10,"bold"),pady=4)
            b.grid(sticky="ew",pady=(4,0))
            return b
        label("MAPAS SÍSMICOS",True)
        label("PNG 2K · 4:5 · Atlas offline")
        label("1. Ubicación",True)
        self.coords=tk.Text(left,height=3,width=25,font=("Segoe UI",11),wrap="word",
                            bg="#f4f7fa",fg=BG,relief="flat",padx=6,pady=5)
        self.coords.grid(sticky="ew")
        label("Ej. 9,486 y -84,231")
        label("2. Configura el mapa",True)
        self.distance=combo("Distancia (km)",[v for v,_ in VISTAS],"Panorámica (1600 km)","Distance.TCombobox")
        self.icon=combo("Icono del epicentro",ICON_NAMES,ICON_NAMES[0])
        self.percent=combo("Tamaño del epicentro (%)",SIZE_VALUES,"100%")
        self.mode=combo("Nombres en el mapa",("Mapa completo","Solo países"),"Mapa completo")
        self.language=combo("Idioma del mapa",("Español","English"),"Español")
        label("3. Genera y guarda",True)
        self.go=button("GENERAR MAPA",self.generate,GREEN,BG)
        self.save=button("GUARDAR PNG COMO…",self.save_as,LIGHTBLUE,BG)
        self.copy=button("Copiar imagen",self.copy_image)
        self.gallery=button("Mis mapas generados",self.open_folder)
        self.view=button("Abrir último mapa",self.open_map)
        for b in (self.save,self.copy,self.view):
            b.configure(state="disabled")
        tk.Label(right,text="Vista previa",bg="#101a22",fg=FG,font=("Segoe UI",14,"bold")).grid(row=0,column=0,sticky="w")
        self.preview=tk.Canvas(right,bg="#101a22",highlightthickness=0,width=200,height=200)
        self.preview.grid(row=1,column=0,sticky="nsew")
        self.preview.bind("<Configure>",self.resize)
        self.progress=ttk.Progressbar(right,mode="indeterminate")
        self.progress.grid(row=2,column=0,sticky="ew",pady=8)
        self.status=tk.StringVar(value="Atlas mundial incluido. No necesita internet.")
        tk.Label(right,textvariable=self.status,bg="#101a22",fg=FG,anchor="w",
                 justify="left",wraplength=350,font=("Segoe UI",10)).grid(row=3,column=0,sticky="ew")
        root.after(80,self.poll)
    def set_busy(self,flag):
        self.busy=flag
        self.go.configure(state="disabled" if flag else "normal")
        if flag: self.progress.start(15)
        else: self.progress.stop()
    def generate(self):
        if self.busy: return
        try:
            lat,lon=parsed_coordinates(self.coords.get("1.0","end").strip())
            span=dict(VISTAS)[self.distance.get()]
            icon,percent=selection(self.icon.get(),self.percent.get())
            only=self.mode.get()=="Solo países"
            language="en" if self.language.get()=="English" else "es"
        except Exception as exc:
            messagebox.showerror("Coordenadas o configuración inválidas",str(exc))
            return
        key=(lat,lon,span,icon,percent,only,language)
        if self.cached==key and self.last and self.last.is_file():
            self.status.set("Mapa repetido: imagen reutilizada.")
            return
        self.set_busy(True)
        self.status.set("Generando mapa 2K…")
        def worker():
            try:
                EXPORT.mkdir(parents=True,exist_ok=True)
                target=EXPORT/f"Epicentro_{lat:.5f}_{lon:.5f}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
                started=perf_counter()
                path=generate_map(lat,lon,span,icon,percent,only,language,target,
                                  lambda text:self.events.put(("status",str(text))))
                self.events.put(("done",(path,key,perf_counter()-started)))
            except Exception as exc:
                self.events.put(("error",str(exc)))
        Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=="status":
                    self.status.set(value)
                elif kind=="done":
                    self.last,self.cached,seconds=value
                    self.set_busy(False)
                    for b in (self.save,self.copy,self.view): b.configure(state="normal")
                    self.status.set(f"Mapa listo en {seconds:.1f} s · 2160 × 2700")
                    self.resize()
                elif kind=="error":
                    self.set_busy(False)
                    self.status.set("No se pudo generar el mapa.")
                    messagebox.showerror("Error",value)
        except queue.Empty: pass
        self.root.after(80,self.poll)
    def resize(self,event=None):
        w,h=self.preview.winfo_width(),self.preview.winfo_height()
        self.preview.delete("all")
        if not self.last or not self.last.is_file():
            self.preview.create_text(w/2,h/2,text="Genera un mapa para verlo aquí.",fill=FG)
            return
        from PIL import Image,ImageTk
        with Image.open(self.last) as im:
            im.thumbnail((max(20,w-8),max(20,h-8)),Image.Resampling.LANCZOS)
            self.photo=ImageTk.PhotoImage(im)
        self.preview.create_image(w/2,h/2,image=self.photo)
    def save_as(self):
        if not self.last: return
        target=filedialog.asksaveasfilename(defaultextension=".png",initialfile=self.last.name,
                                           filetypes=[("Imagen PNG","*.png")])
        if target:
            try:
                if Path(target).resolve()!=self.last.resolve(): shutil.copyfile(self.last,target)
                self.status.set("PNG guardado: "+target)
            except OSError as exc: messagebox.showerror("No se pudo guardar",str(exc))
    def open_folder(self):
        EXPORT.mkdir(parents=True,exist_ok=True)
        os.startfile(str(EXPORT))
    def open_map(self):
        if self.last: os.startfile(str(self.last))
    def copy_image(self):
        if not self.last: return
        try:
            import ctypes as c
            import io
            from PIL import Image
            with Image.open(self.last) as im:
                buf=io.BytesIO()
                im.convert("RGB").save(buf,format="BMP")
            data=buf.getvalue()[14:]
            k,u=c.windll.kernel32,c.windll.user32
            k.GlobalAlloc.argtypes=(c.c_uint,c.c_size_t)
            k.GlobalAlloc.restype=c.c_void_p
            k.GlobalLock.argtypes=(c.c_void_p,)
            k.GlobalLock.restype=c.c_void_p
            k.GlobalUnlock.argtypes=(c.c_void_p,)
            k.GlobalFree.argtypes=(c.c_void_p,)
            u.OpenClipboard.argtypes=(c.c_void_p,)
            u.SetClipboardData.argtypes=(c.c_uint,c.c_void_p)
            u.SetClipboardData.restype=c.c_void_p
            handle=k.GlobalAlloc(2,len(data))
            if not handle: raise OSError("Sin memoria")
            try:
                dest=k.GlobalLock(handle)
                if not dest: raise OSError("No se pudo acceder a la memoria")
                c.memmove(dest,data,len(data))
                k.GlobalUnlock(handle)
                if not u.OpenClipboard(self.root.winfo_id()): raise OSError("Portapapeles ocupado")
                try:
                    if not u.EmptyClipboard() or not u.SetClipboardData(8,handle): raise OSError("No se pudo copiar")
                    handle=None
                finally: u.CloseClipboard()
            finally:
                if handle: k.GlobalFree(handle)
            self.status.set("Imagen copiada al portapapeles.")
        except Exception as exc: messagebox.showerror("No se pudo copiar",str(exc))

def self_test(report):
    result={"version":VERSION,"ok":False,"maps":[]}
    try:
        from PIL import Image
        from mobile_data import base_ready
        assert base_ready(DATA),"Atlas incompleto"
        assert parsed_coordinates("9,486 y -84,231.")==(9.486,-84.231)
        root=tk.Tk()
        root.withdraw()
        ui=Desktop(root)
        root.update_idletasks()
        assert ui.language.get()=="Español" and ui.percent.get()=="100%"
        root.destroy()
        for span,icon,percent,only,language in ((6000,"alternate",150,False,"es"),
                                                 (8500,"classic",300,True,"en")):
            target=report.parent/f"windows-test-{span}.png"
            started=perf_counter()
            path=generate_map(9.486,-84.231,span,icon,percent,only,language,target)
            with Image.open(path) as im:
                assert im.size==(2160,2700) and im.format=="PNG"
                pixel=im.convert("RGB").getpixel((1080,1350))
                assert pixel[0]>200 and pixel[2]<100,pixel
            result["maps"].append({"span":span,"seconds":round(perf_counter()-started,3)})
            target.unlink(missing_ok=True)
        result["ok"]=True
    except Exception:
        result["error"]=traceback.format_exc()
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return 0 if result["ok"] else 1

if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--self-test":
        sys.exit(self_test(Path(sys.argv[2]).resolve()))
    root=tk.Tk()
    Desktop(root)
    root.mainloop()
