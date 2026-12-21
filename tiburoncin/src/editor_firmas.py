"""Editor local de firmas por DNI con guardado explícito."""
from io import BytesIO
import hashlib
import os
from pathlib import Path
from uuid import uuid4
import tkinter as tk
from tkinter import filedialog, messagebox
import ttkbootstrap as ttk
from PIL import Image, ImageTk
from src import config
from src.firma_local import extraer_firma
from src.validaciones import validar_dni


def _sin_redireccion(path):
    path=Path(path).absolute()
    for item in (path,*path.parents):
        if item.is_symlink() or (item.exists() and getattr(item.lstat(),'st_file_attributes',0)&0x400):
            raise ValueError('La ruta de firmas está redirigida.')


def guardar_firma(dni, original, resultado):
    dni = validar_dni(dni)
    raw = bytes(original)
    with Image.open(BytesIO(raw)) as image:
        if image.format not in ('PNG','JPEG') or image.width*image.height>20_000_000:
            raise ValueError('Selecciona una imagen PNG o JPEG válida.')
        extension='.png' if image.format=='PNG' else '.jpg'
        image.verify()
    original_dir=config.CARPETA_FIRMAS_ORIG
    target_dir=config.CARPETA_FIRMAS
    history=config.DATA_DIR/'respaldos_firmas'
    for directory in (original_dir,target_dir,history):
        _sin_redireccion(directory)
        directory.mkdir(parents=True,exist_ok=True)
        if directory.is_symlink() or getattr(directory.stat(),'st_file_attributes',0)&0x400:
            raise ValueError('La carpeta de firmas está redirigida.')
    def conservar(path, content):
        _sin_redireccion(path)
        if path.exists():
            if path.read_bytes()!=content:raise ValueError('El respaldo existente presenta diferencias.')
        else:
            with path.open('xb') as stream:stream.write(content)
        _sin_redireccion(path)
        if hashlib.sha256(path.read_bytes()).digest()!=hashlib.sha256(content).digest():
            raise ValueError('El respaldo no coincide con el contenido original.')
    digest=hashlib.sha256(raw).hexdigest()
    conservar(original_dir/f'original_{dni}_{digest}{extension}',raw)
    target=target_dir/f'firma_{dni}.png'
    _sin_redireccion(target)
    previous=None
    if target.exists():
        previous=target.read_bytes()
        conservar(history/f'firma_{dni}_{hashlib.sha256(previous).hexdigest()}.png',previous)
    temporary=target_dir/f'.firma_{uuid4().hex}.tmp'
    try:
        resultado.save(temporary,format='PNG')
        _sin_redireccion(target)
        actual=target.read_bytes() if target.exists() else None
        if actual!=previous:
            raise ValueError('La firma cambió durante el guardado. Revisa el archivo antes de continuar.')
        os.replace(temporary,target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


class EditorFirmas:
    def __init__(self, app, persona):
        self.app=app
        self.persona=dict(persona)
        self.original=None
        self.resultado=None
        self.opciones_resultado=None
        self.imagenes={}
        self.ventana=tk.Toplevel(app)
        self.ventana.title(f"Preparar firma · DNI {persona['dni']}")
        self.ventana.geometry('820x600')
        self.ventana.minsize(650,480)
        cuerpo=ttk.Frame(self.ventana,padding=18);cuerpo.pack(fill='both',expand=True)
        ttk.Label(cuerpo,text=f"{persona.get('apellido','')} {persona.get('nombre','')} · DNI {persona['dni']}",font=('Segoe UI',13,'bold')).pack(anchor='w')
        ttk.Label(cuerpo,text='Procesamiento local. Revisa los trazos antes de guardar.').pack(anchor='w',pady=8)
        self.app.boton(cuerpo,'Elegir imagen original',self.elegir,anchor='w')
        self.limpieza=tk.DoubleVar(value=35)
        ttk.Label(cuerpo,text='Limpieza del papel · 0 a 100').pack(anchor='w',pady=(12,4))
        ttk.Scale(cuerpo,from_=0,to=100,variable=self.limpieza).pack(fill='x')
        self.recortar=tk.BooleanVar(value=True)
        ttk.Checkbutton(cuerpo,text='Recortar alrededor de la firma',variable=self.recortar).pack(anchor='w',pady=8)
        vistas=ttk.Frame(cuerpo);vistas.pack(fill='both',expand=True)
        self.vista_original=ttk.Label(vistas,text='Original',anchor='center');self.vista_original.pack(side='left',fill='both',expand=True)
        self.vista_resultado=ttk.Label(vistas,text='Resultado',anchor='center');self.vista_resultado.pack(side='left',fill='both',expand=True)
        self.estado=ttk.Label(cuerpo,wraplength=740);self.estado.pack(anchor='w',pady=10)
        acciones=ttk.Frame(cuerpo);acciones.pack(fill='x')
        # Se conservan widgets al ocultar para mantener válidas las referencias de la cola.
        self.app.boton(acciones,'Ver resultado',self.procesar,side='left')
        self.app.boton(acciones,'Guardar firma por DNI',self.guardar,side='left',padx=10)
        self.ventana.protocol('WM_DELETE_WINDOW',self.ventana.withdraw)

    def elegir(self):
        if self.app.ocupado:return
        ruta=filedialog.askopenfilename(parent=self.ventana,title='Imagen original de la persona seleccionada',filetypes=[('Imágenes','*.png *.jpg *.jpeg')])
        if ruta:
            try:self.cargar(ruta)
            except (OSError,ValueError,SyntaxError,Image.DecompressionBombError):
                self.estado.configure(text='Selecciona una imagen PNG o JPEG legible, de hasta 20 MB.')

    def cargar(self,ruta):
        raw=Path(ruta).read_bytes()
        if len(raw)>20_000_000:raise ValueError('La imagen excede 20 MB.')
        with Image.open(BytesIO(raw)) as imagen:
            if imagen.format not in ('PNG','JPEG') or imagen.width*imagen.height>20_000_000:raise ValueError('Imagen no admitida.')
            imagen.load();self.mostrar(self.vista_original,imagen)
        self.original=raw;self.resultado=None
        self.vista_resultado.configure(image='',text='Pulsa Ver resultado')
        self.estado.configure(text='Original seleccionado. Ajusta la limpieza y revisa el resultado.')

    def mostrar(self,label,imagen):
        muestra=imagen.copy().convert('RGBA');muestra.thumbnail((340,250))
        fondo=Image.new('RGBA',muestra.size,'#e8edf1');fondo.alpha_composite(muestra)
        foto=ImageTk.PhotoImage(fondo)
        self.imagenes[label]=foto
        label.configure(image=foto,text='')

    def procesar(self):
        if self.app.ocupado:return
        if self.original is None:self.estado.configure(text='Elige una imagen original.');return
        raw=self.original;opciones=(round(self.limpieza.get()),self.recortar.get())
        def trabajo():
            with Image.open(BytesIO(raw)) as imagen:
                return extraer_firma(imagen,limpieza=opciones[0],recortar=opciones[1])
        def listo(resultado):
            self.resultado=resultado;self.opciones_resultado=opciones
            self.mostrar(self.vista_resultado,resultado)
            self.estado.configure(text='Revisa que la firma esté completa y guarda explícitamente por DNI.')
        self.app.trabajo('Preparando firma localmente…',trabajo,listo)

    def guardar(self):
        if self.app.ocupado:return
        if self.resultado is None or self.opciones_resultado!=(round(self.limpieza.get()),self.recortar.get()):
            self.estado.configure(text='Pulsa Ver resultado para revisar los ajustes actuales.');return
        destino=config.CARPETA_FIRMAS/f"firma_{self.persona['dni']}.png"
        if destino.exists() and not messagebox.askyesno('Actualizar firma','Se conservará una copia de la firma anterior. ¿Guardar la nueva firma para este DNI?',parent=self.ventana):return
        try:
            ruta=guardar_firma(self.persona['dni'],self.original,self.resultado)
            self.estado.configure(text=f'Firma guardada para DNI {self.persona["dni"]}. Original y versión anterior conservados.')
            self.app.recargar()
            self.app.actualizar_responsable_entrega()
            from src.firmas_compartidas import cargar_configuracion, sincronizar_firmas
            if cargar_configuracion().get('carpeta'):
                def completado(informe):
                    if informe['errores'] or informe['conflictos']:
                        self.estado.configure(text='Firma guardada localmente. Hay avisos al compartir: revisa Configuración > Sincronizar firmas.')
                    else:
                        self.estado.configure(text='Firma guardada y copiada a la carpeta compartida. Drive debe terminar de subirla.')
                self.app.trabajo('Compartiendo firmas…',sincronizar_firmas,completado)
        except (ValueError,OSError):
            self.estado.configure(text='No se pudo guardar. Revisa la imagen y las carpetas de firmas.')
