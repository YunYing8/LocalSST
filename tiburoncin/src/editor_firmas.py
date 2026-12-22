"""Editor local de firmas por DNI con guardado explícito."""
from io import BytesIO
import hashlib
import math
import os
from pathlib import Path
from uuid import uuid4
import tkinter as tk
from tkinter import filedialog, messagebox
import ttkbootstrap as ttk
from PIL import Image, ImageTk, ImageOps, ImageDraw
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
        self.historia=[];self.manual=False;self.inicio=None;self.seleccion=None;self.factor=1;self.offset=(0,0)
        self.ventana=tk.Toplevel(app)
        self.ventana.title(f"Preparar firma · DNI {persona['dni']}")
        self.ventana.geometry(f'1000x{min(760,self.app.winfo_screenheight()-100)}')
        self.ventana.minsize(800,600)
        contenedor=ttk.Frame(self.ventana);contenedor.pack(fill='both',expand=True)
        scroll=tk.Canvas(contenedor,highlightthickness=0)
        barra=ttk.Scrollbar(contenedor,orient='vertical',command=scroll.yview)
        scroll.configure(yscrollcommand=barra.set);barra.pack(side='right',fill='y');scroll.pack(side='left',fill='both',expand=True)
        cuerpo=ttk.Frame(scroll,padding=18)
        ventana_cuerpo=scroll.create_window((0,0),window=cuerpo,anchor='nw')
        cuerpo.bind('<Configure>',lambda _:scroll.configure(scrollregion=scroll.bbox('all')))
        scroll.bind('<Configure>',lambda evento:scroll.itemconfigure(ventana_cuerpo,width=evento.width))
        self.ventana.bind('<MouseWheel>',lambda evento:scroll.yview_scroll(-int(evento.delta/120),'units'))
        self.ventana.bind('<Control-z>',lambda _:self.deshacer())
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
        self.vista_resultado=tk.Canvas(vistas,bg='#f5f7fa',highlightthickness=1,highlightbackground='#cbd6dd',height=260)
        self.vista_resultado.pack(side='left',fill='both',expand=True)
        self.vista_resultado.bind('<Configure>',lambda _:self.dibujar_resultado())
        self.vista_resultado.bind('<ButtonPress-1>',self.empezar_trazo)
        self.vista_resultado.bind('<B1-Motion>',self.arrastrar)
        self.vista_resultado.bind('<ButtonRelease-1>',self.terminar_trazo)
        herramientas=ttk.Frame(cuerpo);herramientas.pack(fill='x',pady=6)
        self.modo=tk.StringVar(value='Recortar');self.pincel=tk.DoubleVar(value=12)
        ttk.Combobox(herramientas,textvariable=self.modo,values=['Recortar','Mover','Borrar'],state='readonly',width=12).pack(side='left')
        ttk.Label(herramientas,text='Pincel').pack(side='left',padx=8)
        ttk.Scale(herramientas,from_=2,to=100,variable=self.pincel,length=100).pack(side='left')
        self.app.boton(herramientas,'Aplicar recorte',self.aplicar_recorte,side='left',padx=6)
        self.app.boton(herramientas,'Deshacer',self.deshacer,'secondary-outline',side='left')
        self.app.boton(herramientas,'Volver al original',self.reiniciar,'secondary-outline',side='left',padx=6)
        ajustes=ttk.Frame(cuerpo);ajustes.pack(fill='x')
        self.angulo=tk.StringVar(value='0');self.escala=tk.StringVar(value='100')
        ttk.Label(ajustes,text='Giro °').pack(side='left');ttk.Entry(ajustes,textvariable=self.angulo,width=6).pack(side='left',padx=4)
        self.app.boton(ajustes,'Girar',lambda:self.transformar('giro'),side='left')
        self.app.boton(ajustes,'Girar 90°',self.girar90,'secondary-outline',side='left',padx=4)
        ttk.Label(ajustes,text='Escala %').pack(side='left',padx=4);ttk.Entry(ajustes,textvariable=self.escala,width=6).pack(side='left')
        self.app.boton(ajustes,'Aplicar escala',lambda:self.transformar('escala'),side='left',padx=4)
        ttk.Label(cuerpo,text='Arrastra sobre el resultado. Mover y escalar pueden dejar trazos fuera del lienzo: revisa antes de guardar.').pack(anchor='w',pady=4)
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
        self.historia=[];self.manual=False;self.inicio=None;self.seleccion=None;self.vista_resultado.delete('all')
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
        if self.manual and not messagebox.askyesno('Reprocesar desde el original','La limpieza volverá a partir del original y sustituirá las ediciones visibles. Puedes recuperar la versión anterior con Deshacer. ¿Continuar?',parent=self.ventana):return
        raw=self.original;opciones=(round(self.limpieza.get()),self.recortar.get())
        def trabajo():
            with Image.open(BytesIO(raw)) as imagen:
                return extraer_firma(imagen,limpieza=opciones[0],recortar=opciones[1])
        def listo(resultado):
            self.recordar();self.resultado=resultado;self.opciones_resultado=opciones;self.manual=False
            self.dibujar_resultado()
            self.estado.configure(text='Revisa que la firma esté completa y guarda explícitamente por DNI.')
        self.app.trabajo('Preparando firma localmente…',trabajo,listo)

    def recordar(self):
        if self.resultado is not None:
            self.historia.append((self.resultado.copy(),self.opciones_resultado,self.manual))
            while len(self.historia)>1 and sum(entrada[0].width*entrada[0].height*4 for entrada in self.historia)>96*1024*1024:
                self.historia.pop(0)
            self.manual=True

    def transformar(self,tipo):
        if self.app.ocupado or self.resultado is None:return
        try:
            valor=float(self.angulo.get() if tipo=='giro' else self.escala.get())
            if tipo=='escala' and not 10<=valor<=200:raise ValueError()
            if tipo=='giro' and not -180<=valor<=180:raise ValueError()
        except (ValueError,tk.TclError):
            self.estado.configure(text='Indica giro entre -180 y 180 o escala entre 10 y 200 %.');return
        if tipo=='giro':
            radianes=math.radians(valor)
            ancho=self.resultado.width*abs(math.cos(radianes))+self.resultado.height*abs(math.sin(radianes))
            alto=self.resultado.width*abs(math.sin(radianes))+self.resultado.height*abs(math.cos(radianes))
            if (math.ceil(ancho)+2)*(math.ceil(alto)+2)>20_000_000:
                self.estado.configure(text='El giro supera el límite de tamaño. Recorta primero la imagen.');return
        if tipo=='escala' and self.resultado.width*self.resultado.height*(valor/100)**2>20_000_000:
            self.estado.configure(text='La ampliación supera el límite de tamaño. Recorta primero la imagen.');return
        self.recordar()
        if tipo=='giro':
            self.resultado=self.resultado.rotate(valor,expand=True,resample=Image.Resampling.BICUBIC)
        else:
            ancho,alto=self.resultado.size
            escalada=self.resultado.resize((max(1,round(ancho*valor/100)),max(1,round(alto*valor/100))),Image.Resampling.LANCZOS)
            lienzo=Image.new('RGBA',(ancho,alto))
            lienzo.paste(escalada,((ancho-escalada.width)//2,(alto-escalada.height)//2))
            self.resultado=lienzo
        self.dibujar_resultado()

    def girar90(self):
        if self.app.ocupado or self.resultado is None:return
        self.recordar();self.resultado=self.resultado.transpose(Image.Transpose.ROTATE_270)
        self.dibujar_resultado()

    def deshacer(self):
        if self.app.ocupado or not self.historia:return
        self.resultado,self.opciones_resultado,self.manual=self.historia.pop()
        if self.opciones_resultado:
            self.limpieza.set(self.opciones_resultado[0]);self.recortar.set(self.opciones_resultado[1])
        self.dibujar_resultado()

    def reiniciar(self):
        if self.app.ocupado or self.original is None:return
        self.recordar()
        with Image.open(BytesIO(self.original)) as imagen:self.resultado=ImageOps.exif_transpose(imagen).convert('RGBA')
        self.opciones_resultado=(round(self.limpieza.get()),self.recortar.get())
        self.dibujar_resultado()

    def dibujar_resultado(self):
        if self.resultado is None:return
        self.seleccion=None
        lienzo=self.vista_resultado
        ancho=max(100,lienzo.winfo_width());alto=max(100,lienzo.winfo_height())
        self.factor=min((ancho-20)/self.resultado.width,(alto-20)/self.resultado.height,1)
        tamano=(max(1,round(self.resultado.width*self.factor)),max(1,round(self.resultado.height*self.factor)))
        imagen=self.resultado.resize(tamano,Image.Resampling.LANCZOS)
        fondo=Image.new('RGBA',tamano,'#e8edf1');fondo.alpha_composite(imagen)
        self.foto_resultado=ImageTk.PhotoImage(fondo)
        self.offset=((ancho-tamano[0])/2,(alto-tamano[1])/2)
        lienzo.delete('all');lienzo.create_image(*self.offset,anchor='nw',image=self.foto_resultado)

    def punto_imagen(self,evento):
        return ((evento.x-self.offset[0])/self.factor,(evento.y-self.offset[1])/self.factor)

    def empezar_trazo(self,evento):
        if self.app.ocupado or self.resultado is None:return
        self.inicio=self.punto_imagen(evento);self.ultimo_punto=self.inicio
        if self.modo.get()=='Borrar':
            self.recordar();self.borrar(self.inicio,self.inicio)
        elif self.modo.get()=='Mover':
            self.recordar();self.base_movimiento=self.resultado.copy()

    def borrar(self,desde,hasta):
        ImageDraw.Draw(self.resultado).line([desde,hasta],fill=(0,0,0,0),width=max(1,round(self.pincel.get())),joint='curve')
        radio=self.pincel.get()/2
        ImageDraw.Draw(self.resultado).ellipse((hasta[0]-radio,hasta[1]-radio,hasta[0]+radio,hasta[1]+radio),fill=(0,0,0,0))
        self.dibujar_resultado()

    def arrastrar(self,evento):
        if self.app.ocupado or self.resultado is None or self.inicio is None:return
        punto=self.punto_imagen(evento)
        if self.modo.get()=='Borrar':
            self.borrar(self.ultimo_punto,punto);self.ultimo_punto=punto
        elif self.modo.get()=='Mover':
            self.resultado=Image.new('RGBA',self.base_movimiento.size)
            self.resultado.paste(self.base_movimiento,(round(punto[0]-self.inicio[0]),round(punto[1]-self.inicio[1])))
            self.dibujar_resultado()
        else:
            self.vista_resultado.delete('seleccion')
            x,y=self.inicio
            self.vista_resultado.create_rectangle(x*self.factor+self.offset[0],y*self.factor+self.offset[1],evento.x,evento.y,outline='#236780',width=2,tags='seleccion')

    def terminar_trazo(self,evento):
        if self.app.ocupado or self.resultado is None or self.inicio is None:return
        if self.modo.get()=='Recortar':
            fin=self.punto_imagen(evento);inicio=self.inicio
            self.seleccion=(max(0,round(min(inicio[0],fin[0]))),max(0,round(min(inicio[1],fin[1]))),min(self.resultado.width,round(max(inicio[0],fin[0]))),min(self.resultado.height,round(max(inicio[1],fin[1]))))
        self.inicio=None

    def aplicar_recorte(self):
        if self.app.ocupado or self.resultado is None or self.seleccion is None:return
        izquierda,arriba,derecha,abajo=self.seleccion
        if derecha-izquierda<2 or abajo-arriba<2:
            self.estado.configure(text='Arrastra un rectángulo dentro de la imagen antes de recortar.');return
        self.recordar();self.resultado=self.resultado.crop(self.seleccion);self.seleccion=None
        self.dibujar_resultado()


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
            from src.firmas_compartidas import hay_conexion, sincronizar_firmas
            if hay_conexion():
                def completado(informe):
                    if informe['errores'] or informe['conflictos']:
                        self.estado.configure(text='Firma guardada localmente. Hay avisos al compartir: revisa Configuración > Sincronizar firmas.')
                    else:
                        self.estado.configure(text='Firma guardada y sincronizada con Google Drive.' if informe.get('proveedor')=='google' else 'Firma guardada y copiada a la carpeta compartida. Drive debe terminar de subirla.')
                self.app.trabajo('Compartiendo firmas…',sincronizar_firmas,completado)
        except (ValueError,OSError):
            self.estado.configure(text='No se pudo guardar. Revisa la imagen y las carpetas de firmas.')
