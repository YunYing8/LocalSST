"""Interfaz Grúas Mara. Las operaciones de datos siguen en sus servicios."""
import os
import json
import queue
import threading
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, messagebox
import ttkbootstrap as ttk
import ttkbootstrap as tb
from PIL import Image, ImageTk
from src.config import PROJECT_ROOT, CARPETA_FIRMAS, CARPETA_FIRMAS_ORIG, CARPETA_SALIDA
from src.database import init_db, get_connection
from src.trabajadores import nombre_completo
from src.importar_sheets import sincronizar_desde_sheets
from src.importar_excel import importar_trabajadores
from src.registro_capacitacion import guardar_registro_capacitacion
from src.registro_epp import EPPS_BASICOS, generar_registro_epp, generar_lote_epp
from src.generar_documento import generar_constancia
from src.procesar_firmas import procesar_todas_firmas
from src.diagnostico import localizar_libreoffice, revisar_plantillas
from src.respaldo import crear_respaldo
from src.validaciones import validar_fecha, validar_hora, requerido
from src.busqueda import normalizar, filtrar_trabajadores
from src.generar_constancias_sst import TIPOS_CONSTANCIA, generar_lote_constancias
from src.asistente_vista import AsistenteDocumentos

INK='#173443'; ACCENT='#236780'; BG='#f2f5f8'; MUTED='#657886'


class PaginaDesplazable(ttk.Frame):
    def __init__(self,parent):
        super().__init__(parent)
        self.canvas=tk.Canvas(self,bg=BG,highlightthickness=0,borderwidth=0)
        barra=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=barra.set)
        barra.pack(side='right',fill='y');self.canvas.pack(side='left',fill='both',expand=True)
        self.interior=ttk.Frame(self.canvas)
        self.item=self.canvas.create_window((0,0),window=self.interior,anchor='nw')
        self.interior.bind('<Configure>',self.ajustar)
        self.canvas.bind('<Configure>',self.ajustar)

    def ajustar(self,_=None):
        self.canvas.itemconfigure(self.item,width=self.canvas.winfo_width(),height=max(self.canvas.winfo_height(),self.interior.winfo_reqheight()))
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))


def tabla(parent, columnas, multiple=False, height=9):
    f=ttk.Frame(parent)
    v=ttk.Treeview(f,columns=[c[0] for c in columnas],show='headings',selectmode='extended' if multiple else 'browse',height=height)
    for key,titulo,ancho in columnas:
        v.heading(key,text=titulo);v.column(key,width=ancho,minwidth=65)
    sy=ttk.Scrollbar(f,orient='vertical',command=v.yview);sx=ttk.Scrollbar(f,orient='horizontal',command=v.xview)
    v.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
    f.rowconfigure(0,weight=1);f.columnconfigure(0,weight=1)
    v.grid(row=0,column=0,sticky='nsew');sy.grid(row=0,column=1,sticky='ns');sx.grid(row=1,column=0,sticky='ew')
    return f,v


class Selector(ttk.Frame):
    def __init__(self,parent,multiple=True):
        super().__init__(parent);self.personas=[];self.elegidos={};self.multiple=multiple
        self.consulta=tk.StringVar()
        ttk.Label(self,text='Buscar nombre, apellido o DNI').pack(anchor='w',pady=(0,6))
        fila=ttk.Frame(self);fila.pack(fill='x')
        self.entrada=ttk.Entry(fila,textvariable=self.consulta);self.entrada.pack(side='left',fill='x',expand=True)
        ttk.Button(fila,text='Limpiar',command=lambda:self.consulta.set(''),bootstyle='secondary-outline').pack(side='left',padx=(8,0))
        self.contador=ttk.Label(self,foreground=MUTED);self.contador.pack(anchor='w',pady=6)
        cuerpo=ttk.Frame(self);cuerpo.pack(fill='both',expand=True)
        cuerpo.columnconfigure(0,weight=3);cuerpo.columnconfigure(1,weight=2);cuerpo.rowconfigure(0,weight=1)
        f,self.disponibles=tabla(cuerpo,[('dni','DNI',95),('nombre','Disponibles',230)],multiple,6);f.grid(row=0,column=0,sticky='nsew',padx=(0,12))
        f,self.seleccionados=tabla(cuerpo,[('nombre','Seleccionados',230)],True,6);f.grid(row=0,column=1,sticky='nsew')
        fila=ttk.Frame(self);fila.pack(fill='x',pady=(10,0))
        ttk.Button(fila,text='Agregar selección',command=self.agregar).pack(side='left')
        if multiple:ttk.Button(fila,text='Agregar visibles',command=lambda:self._agregar(self.disponibles.get_children()),bootstyle='secondary-outline').pack(side='left',padx=8)
        ttk.Button(fila,text='Quitar seleccionado',command=self.quitar,bootstyle='secondary-outline').pack(side='right')
        self.consulta.trace_add('write',lambda *_:self.filtrar());self.disponibles.bind('<Double-1>',lambda _:self.agregar())

    def cargar(self,personas):
        self.personas=[t for t in personas if t.get('estado')=='ACTIVO'];mapa={t['dni']:t for t in self.personas}
        self.elegidos={d:mapa[d] for d in self.elegidos if d in mapa};self.refrescar()

    def filtrar(self):
        self.disponibles.delete(*self.disponibles.get_children())
        for t in filtrar_trabajadores(self.personas,self.consulta.get()):
            if t['dni'] not in self.elegidos:self.disponibles.insert('','end',iid=t['dni'],values=(t['dni'],nombre_completo(t)))
        n=len(self.disponibles.get_children())
        texto=f'{n} coincidencias · {len(self.elegidos)} seleccionados'
        if not self.personas:texto='Sin trabajadores activos. Importa o sincroniza la lista en Trabajadores.'
        elif not n:texto=f'Sin coincidencias disponibles · {len(self.elegidos)} seleccionados'
        self.contador.config(text=texto)

    def refrescar(self):
        self.seleccionados.delete(*self.seleccionados.get_children())
        for d,t in self.elegidos.items():self.seleccionados.insert('','end',iid=d,values=(nombre_completo(t),))
        self.filtrar()

    def agregar(self):self._agregar(self.disponibles.selection())

    def _agregar(self,ids):
        ids=list(ids);mapa={t['dni']:t for t in self.personas}
        if not self.multiple and ids:self.elegidos.clear();ids=ids[:1]
        for d in ids:
            if d in mapa:self.elegidos[d]=mapa[d]
        self.refrescar()

    def quitar(self):
        for d in self.seleccionados.selection():self.elegidos.pop(d,None)
        self.refrescar()

    def limpiar(self):self.elegidos.clear();self.consulta.set('');self.refrescar()


def aplicar_icono_windows(root, ruta):
    """Asigna los iconos a la ventana nativa que utiliza la barra de tareas."""
    if os.name != 'nt' or not ruta.is_file():
        return
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SendMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    hwnd = user32.GetAncestor(root.winfo_id(), 2)
    root._iconos_windows = []
    for tipo, tamano in ((1, 32), (0, 16)):
        handle = user32.LoadImageW(None, str(ruta), 1, tamano, tamano, 0x10)
        if handle:
            root._iconos_windows.append(handle)
            user32.SendMessageW(hwnd, 0x80, tipo, handle)


class App(tb.Window):
    def __init__(self):
        if os.name == 'nt':
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                'GruasMara.MaraControl.Desktop')
        super().__init__(themename='litera');self.title('Mara Control · Grúas Mara')
        self.geometry(f'{min(1260,self.winfo_screenwidth()-60)}x{min(820,self.winfo_screenheight()-100)}+30+25');self.minsize(1000,650)
        icono=PROJECT_ROOT/'assets'/'mara_control.ico'
        if icono.exists():
            try:
                self.iconbitmap(default=str(icono))
                self.after_idle(lambda: aplicar_icono_windows(self, icono))
                self.bind('<Map>', lambda evento: self.after_idle(
                    lambda: aplicar_icono_windows(self, icono)) if evento.widget is self else None,
                    add='+')
            except tk.TclError:pass
        from actualizar import adquirir_bloqueo_app
        self._bloqueo_aplicacion = adquirir_bloqueo_app(PROJECT_ROOT)
        try:
            self._bloqueo_aplicacion.__enter__()
        except RuntimeError:
            self._bloqueo_aplicacion=None
            super().destroy()
            raise
        init_db();self.configure(background=BG)
        self.style.colors.set('primary',ACCENT)
        self.style.configure('TFrame',background=BG);self.style.configure('TLabel',background=BG,foreground=INK,font=('Segoe UI',10))
        self.style.configure('TButton',font=('Segoe UI',10),padding=(12,8));self.style.configure('Treeview',rowheight=34,font=('Segoe UI',10))
        self.style.configure('Treeview.Heading',font=('Segoe UI',10,'bold'));self.style.configure('Title.TLabel',font=('Segoe UI',23,'bold'))
        self.ocupado=False;self.eventos=queue.Queue();self.botones=[];self.selectores=[];self.personas=[];self.ultimo=None
        self.estado={}
        try:self.estado=json.loads((PROJECT_ROOT/'data'/'estado_interfaz.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):pass
        self._estructura();self.recargar();self.mostrar('Inicio');self.after(100,self._eventos);self.after(500,self.autosincronizar_trabajadores);self.after(800,self.autoconectar_firmas)

    def autosincronizar_trabajadores(self):
        if getattr(self,'_trabajadores_inicio_iniciado',False):return
        if self.ocupado:
            self.after(1000,self.autosincronizar_trabajadores);return
        self._trabajadores_inicio_iniciado=True
        self.sincronizar(automatica=True)

    def autoconectar_firmas(self):
        if self.ocupado:
            self.after(1000,self.autoconectar_firmas);return
        from src.firmas_compartidas import cargar_configuracion, detectar_carpeta_compartida, configurar_carpeta
        try:
            estado=cargar_configuracion()
            if estado.get('modo')=='google':
                from src.firmas_compartidas import hay_conexion
                if hay_conexion():self.sincronizar_firmas_compartidas()
                else:self.notificar('Inicia sesión con Google y elige la carpeta de firmas en Configuración.')
                return
            ruta=Path(estado['carpeta']) if estado.get('carpeta') else detectar_carpeta_compartida()
            if ruta is None or not ruta.is_dir():
                self.notificar('Para compartir firmas, inicia sesión en Google Drive y selecciona la carpeta en Configuración.');return
            if not estado.get('carpeta'):
                configurar_carpeta(ruta)
            self.carpeta_compartida.set(str(ruta))
            self.sincronizar_firmas_compartidas()
        except (OSError,ValueError):
            self.notificar('La carpeta compartida de firmas requiere revisión en Configuración.',True)

    def destroy(self):
        try:
            super().destroy()
        finally:
            bloqueo = getattr(self, '_bloqueo_aplicacion', None)
            if bloqueo is not None:
                self._bloqueo_aplicacion = None
                bloqueo.__exit__(None, None, None)

    def _estructura(self):
        lateral=tk.Frame(self,bg=INK,width=218);lateral.pack(side='left',fill='y');lateral.pack_propagate(False)
        ruta=PROJECT_ROOT/'assets'/'logo_blanco.png'
        if ruta.exists():
            with Image.open(ruta) as im:im.thumbnail((184,75));self.logo=ImageTk.PhotoImage(im.copy())
            tk.Label(lateral,image=self.logo,bg=INK,pady=12).pack(fill='x',padx=16,pady=(24,12))
        tk.Label(lateral,text='GESTIÓN DE SEGURIDAD',bg=INK,fg='#a8c5d4',font=('Segoe UI',8,'bold')).pack(anchor='w',padx=20,pady=(2,22))
        self.nav={}
        for nombre in ['Inicio','Trabajadores','Capacitaciones','Constancias RISST','Constancias SST','Entrega de EPP','Firmas','Documentos','Configuración']:
            b=tk.Button(lateral,text=nombre,anchor='w',relief='flat',borderwidth=0,padx=18,pady=7,font=('Segoe UI',11),bg=INK,fg='white',activebackground=ACCENT,activeforeground='white',command=lambda n=nombre:self.mostrar(n))
            b.pack(fill='x',padx=10,pady=2);self.nav[nombre]=b
        tk.Label(lateral,text='GRÚAS MARA S.A.C.\nAplicación de escritorio',justify='left',bg=INK,fg='#a8c5d4',font=('Segoe UI',9)).pack(side='bottom',anchor='w',padx=20,pady=22)
        main=ttk.Frame(self,padding=(26,18));main.pack(fill='both',expand=True)
        cab=ttk.Frame(main);cab.pack(fill='x');ttk.Label(cab,text='ESPACIO DE TRABAJO',foreground=ACCENT,font=('Segoe UI',9,'bold')).pack(side='left')
        ttk.Label(cab,text=datetime.now().strftime('%d/%m/%Y'),foreground=MUTED).pack(side='right')
        self.titulo=ttk.Label(main,style='Title.TLabel');self.titulo.pack(anchor='w',pady=(10,4))
        self.subtitulo=ttk.Label(main,foreground=MUTED);self.subtitulo.pack(anchor='w',pady=(0,14))
        self.contenido=ttk.Frame(main);self.contenido.pack(fill='both',expand=True);self.paginas={}
        self._inicio();self.asistente=AsistenteDocumentos(self);self._trabajadores();self._capacitaciones();self._risst();self._constancias_sst();self._epp();self._firmas();self._documentos();self._configuracion()
        pie=ttk.Frame(main);pie.pack(fill='x',pady=(10,0))
        self.asistente.instalar_lanzador()
        self.progreso=ttk.Progressbar(pie,mode='indeterminate');self.progreso.pack(fill='x',pady=(0,5))
        self.mensaje=ttk.Label(pie,text='Listo para trabajar.',foreground=MUTED,wraplength=800);self.mensaje.pack(anchor='w')
        self.resultado_acciones=ttk.Frame(pie)
        self.abrir_btn=ttk.Button(self.resultado_acciones,text='Abrir último documento',command=lambda:self.abrir(self.ultimo),bootstyle='secondary-outline')
        self.abrir_btn.pack(side='left')
        ttk.Button(self.resultado_acciones,text='Abrir carpeta',command=lambda:self.abrir(self.ultimo.parent if self.ultimo else CARPETA_SALIDA),bootstyle='secondary-outline').pack(side='left',padx=8)
        self.progreso.pack_forget()
        main.bind('<Configure>',lambda e:self.ajustar_textos(e.width))
        self.bind_all('<MouseWheel>',self.rueda)

    def ajustar_textos(self,ancho):
        def recorrer(w):
            if isinstance(w,ttk.Label):
                if w.cget('wraplength') or w in (self.subtitulo,self.mensaje):w.configure(wraplength=max(200,ancho-60))
            for hijo in w.winfo_children():recorrer(hijo)
        recorrer(self.contenido);self.subtitulo.configure(wraplength=max(200,ancho-60));self.mensaje.configure(wraplength=max(200,ancho-60))

    def rueda(self,event):
        if isinstance(event.widget,tk.Text):return
        widget=self.winfo_containing(event.x_root,event.y_root)
        if widget is not None and widget.winfo_toplevel() is not self:return
        if isinstance(widget,(ttk.Treeview,ttk.Combobox,tk.Text)):return
        pagina=self.paginas.get(self.pagina_actual)
        if pagina and pagina.canvas.bbox('all'):
            pagina.canvas.yview_scroll(int(-event.delta/120),'units')

    def pagina(self,n):
        f=PaginaDesplazable(self.contenido);self.paginas[n]=f;return f.interior

    def boton(self,f,texto,accion,style='primary',**pack):
        b=ttk.Button(f,text=texto,command=accion,bootstyle=style);b.pack(**pack);self.botones.append(b);return b

    def mostrar(self,n):
        for f in self.paginas.values():f.pack_forget()
        self.paginas[n].pack(fill='both',expand=True);self.titulo.config(text=n);self.pagina_actual=n
        descripciones={'Inicio':'Tu equipo y documentos en un solo lugar.','Trabajadores':'Busca mientras escribes y mantén tu lista actualizada.','Capacitaciones':'Completa los datos y selecciona a los asistentes.','Constancias RISST':'Prepara constancias individuales o para un grupo.','Constancias SST':'Genera constancias de entrega de políticas, funciones e inducción.','Entrega de EPP':'Selecciona un trabajador y los equipos entregados.','Firmas':'Consulta las firmas disponibles y procesa nuevas imágenes.','Documentos':'Encuentra y abre tus archivos generados.','Configuración':'Formatos, exportación PDF y respaldos.'}
        self.subtitulo.config(text=descripciones[n])
        for nombre,b in self.nav.items():b.config(bg=ACCENT if nombre==n else INK)
        if n=='Documentos':self.filtrar_documentos()
        if n=='Configuración':self.estado_config()

    def _inicio(self):
        f=self.pagina('Inicio');fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,24));self.metricas=[]
        for titulo in ['Trabajadores activos','Con firma disponible','Documentos generados']:
            c=tk.Frame(fila,bg='white',padx=18,pady=18);c.pack(side='left',fill='both',expand=True,padx=(0,10))
            tk.Label(c,text=titulo,bg='white',fg=MUTED,font=('Segoe UI',10)).pack(anchor='w')
            v=tk.Label(c,text='0',bg='white',fg=INK,font=('Segoe UI',28,'bold'));v.pack(anchor='w',pady=(8,0));self.metricas.append(v)
        ttk.Label(f,text='¿Qué necesitas hacer hoy?',font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,12));fila=ttk.Frame(f);fila.pack(fill='x')
        for titulo,n in [('Preparar asistencia','Capacitaciones'),('Generar constancia','Constancias RISST'),('Entregar EPP','Entrega de EPP')]:ttk.Button(fila,text=titulo,command=lambda nombre=n:self.mostrar(nombre),bootstyle='primary-outline').pack(side='left',padx=(0,10))
        self.sync_estado=ttk.Label(f,foreground=MUTED,wraplength=780);self.sync_estado.pack(anchor='w',pady=(24,12))
        ttk.Label(f,text='Documentos recientes',font=('Segoe UI',13,'bold')).pack(anchor='w',pady=(10,10))
        marco,self.recientes=tabla(f,[('nombre','Archivo',470),('fecha','Modificado',155)],height=5);marco.pack(fill='both',expand=True)
        self.recientes.bind('<Double-1>',lambda _:self.abrir_desde(self.recientes,self.mapa_recientes))

    def _trabajadores(self):
        f=self.pagina('Trabajadores');fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,16))
        self.boton(fila,'Sincronizar Google Sheets',self.sincronizar,side='left',padx=(0,10));self.boton(fila,'Importar Excel',self.importar,'secondary-outline',side='left')
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,8));self.buscar=tk.StringVar();self.filtro_estado=tk.StringVar(value='Todos')
        ttk.Entry(fila,textvariable=self.buscar).pack(side='left',fill='x',expand=True)
        ttk.Combobox(fila,textvariable=self.filtro_estado,values=['Todos','ACTIVO','INACTIVO'],state='readonly',width=12).pack(side='left',padx=8)
        ttk.Button(fila,text='Limpiar',command=lambda:self.buscar.set(''),bootstyle='secondary-outline').pack(side='left')
        ttk.Label(f,text='Escribe nombre, apellido, DNI o cargo. La lista se filtra automáticamente.',foreground=MUTED).pack(anchor='w',pady=(0,10))
        marco,self.lista=tabla(f,[('dni','DNI',95),('nombre','Apellidos y nombres',270),('cargo','Cargo',155),('estado','Estado',90),('firma','Firma',90)]);marco.pack(fill='both',expand=True)
        self.conteo=ttk.Label(f,foreground=MUTED,wraplength=780);self.conteo.pack(anchor='w',pady=10)
        self.buscar.trace_add('write',lambda *_:self.filtrar_lista());self.filtro_estado.trace_add('write',lambda *_:self.filtrar_lista())
        self.lista.bind('<Double-1>',self._ver_trabajador)

    def campo(self,f,texto,var,ancho=20):
        c=ttk.Frame(f);c.pack(side='left',fill='x',expand=True,padx=(0,14));ttk.Label(c,text=texto).pack(anchor='w',pady=(0,5));ttk.Entry(c,textvariable=var,width=ancho).pack(fill='x')

    def selector(self,f,multiple=True):
        s=Selector(f,multiple);s.pack(fill='both',expand=True,pady=(8,8));self.selectores.append(s);return s

    def _capacitaciones(self):
        f=self.pagina('Capacitaciones');self.tema=tk.StringVar();self.fecha=tk.StringVar(value=datetime.now().strftime('%d/%m/%Y'));self.hora=tk.StringVar(value=datetime.now().strftime('%H:%M'))
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,10));self.campo(fila,'Tema de capacitación',self.tema,60)
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,8));self.campo(fila,'Fecha · dd/mm/aaaa',self.fecha);self.campo(fila,'Hora · HH:MM',self.hora)
        self.cap=self.selector(f);self.error_cap=ttk.Label(f,foreground='#b34835',wraplength=780);self.error_cap.pack(anchor='w')
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(8,0));self.boton(fila,'Generar registro Excel',self.guardar_cap,side='left');self.boton(fila,'Limpiar asistentes',self.cap.limpiar,'secondary-outline',side='left',padx=10)

    def _risst(self):
        f=self.pagina('Constancias RISST');self.fecha_risst=tk.StringVar(value=datetime.now().strftime('%d/%m/%Y'))
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,10));self.campo(fila,'Fecha de emisión · dd/mm/aaaa',self.fecha_risst)
        ttk.Label(f,text='Selecciona una persona o prepara varias constancias a la vez.',foreground=MUTED).pack(anchor='w')
        self.risst=self.selector(f);self.error_risst=ttk.Label(f,foreground='#b34835',wraplength=780);self.error_risst.pack(anchor='w')
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(8,0));self.boton(fila,'Generar constancias PDF',self.generar_risst,side='left')
        ttk.Button(fila,text='Revisar exportación PDF',command=lambda:self.mostrar('Configuración'),bootstyle='secondary-outline').pack(side='left',padx=10)

    def _constancias_sst(self):
        f=self.pagina('Constancias SST');self.fecha_sst=tk.StringVar(value=datetime.now().strftime('%d/%m/%Y'))
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,10));self.campo(fila,'Fecha de emisión · dd/mm/aaaa',self.fecha_sst)
        caja=ttk.LabelFrame(f,text='Constancias a generar',padding=10);caja.pack(fill='x',pady=(0,6));self.tipos_sst={}
        for i,(key,label) in enumerate(TIPOS_CONSTANCIA.items()):
            v=tk.BooleanVar(value=True);self.tipos_sst[key]=v;ttk.Checkbutton(caja,text=label,variable=v).grid(row=i//2,column=i%2,sticky='w',padx=12,pady=3)
        ttk.Label(f,text='Selecciona los trabajadores y las constancias que deseas generar.',foreground=MUTED).pack(anchor='w',pady=(6,0))
        self.sst_sel=self.selector(f);self.error_sst=ttk.Label(f,foreground='#b34835',wraplength=780);self.error_sst.pack(anchor='w')
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(8,0));self.boton(fila,'Generar constancias',self.guardar_sst,side='left');self.boton(fila,'Limpiar selección',self.sst_sel.limpiar,'secondary-outline',side='left',padx=10)

    def guardar_sst(self):
        try:fecha=validar_fecha(self.fecha_sst.get());personas=self.seleccion(self.sst_sel)
        except ValueError as exc:self.error_sst.config(text=str(exc));return
        tipos=[k for k,v in self.tipos_sst.items() if v.get()]
        if not tipos:self.error_sst.config(text='Selecciona al menos un tipo de constancia.');return
        self.error_sst.config(text='')
        if not self.confirmar_firmas(personas):return
        def generar():return generar_lote_constancias(tipos,personas,fecha)
        def listo(res):
            self.actualizar_inicio()
            self.notificar(f"Constancias SST: {res['exitosos']} generadas, {res['fallidos']} con error."+(' '+res['errores'][0] if res['errores'] else ''),bool(res['fallidos']))
        self.trabajo('Generando constancias SST…',generar,listo)

    def _epp(self):
        f=self.pagina('Entrega de EPP');self.fecha_epp=tk.StringVar(value=datetime.now().strftime('%d/%m/%Y'));self.area=tk.StringVar(value='Taller / Planta')
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,10));self.campo(fila,'Fecha · dd/mm/aaaa',self.fecha_epp);self.campo(fila,'Área',self.area)
        caja=ttk.LabelFrame(f,text='Equipos a entregar',padding=10);caja.pack(fill='x',pady=(0,6));self.equipos={}
        for i,e in enumerate(EPPS_BASICOS):
            v=tk.BooleanVar(value=False);self.equipos[e]=v;ttk.Checkbutton(caja,text=e,variable=v).grid(row=i//2,column=i%2,sticky='w',padx=12,pady=3)
        self.estado_responsable_epp=ttk.Label(f,foreground=MUTED,wraplength=780)
        self.estado_responsable_epp.pack(anchor='w',pady=8)
        self.epp=self.selector(f,True);self.error_epp=ttk.Label(f,foreground='#b34835',wraplength=780);self.error_epp.pack(anchor='w')
        self.boton(f,'Generar un cargo por persona',self.guardar_epp,anchor='w',pady=(8,0))

    def _firmas(self):
        f=self.pagina('Firmas');fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,12));self.boton(fila,'Procesar firmas nuevas · local',self.procesar_firmas,side='left')
        self.boton(fila,'Preparar firma seleccionada',self.editar_firma,'primary-outline',side='left',padx=10)
        ttk.Button(fila,text='Abrir originales',command=lambda:self.abrir(CARPETA_FIRMAS_ORIG),bootstyle='secondary-outline').pack(side='left',padx=10)
        self.buscar_firma=tk.StringVar();ttk.Entry(f,textvariable=self.buscar_firma).pack(fill='x',pady=(0,8));ttk.Label(f,text='Busca por nombre o DNI. Selecciona una persona para ver su firma.',foreground=MUTED).pack(anchor='w',pady=(0,10))
        fila=ttk.Frame(f);fila.pack(fill='both',expand=True);marco,self.lista_firmas=tabla(fila,[('dni','DNI',95),('nombre','Trabajador',260),('firma','Firma',95)]);marco.pack(side='left',fill='both',expand=True,padx=(0,14))
        c=ttk.Frame(fila,width=210);c.pack(side='right',fill='y');c.pack_propagate(False);ttk.Label(c,text='VISTA PREVIA',foreground=ACCENT).pack(anchor='w',pady=(5,14))
        self.preview=ttk.Label(c,text='Selecciona un trabajador',wraplength=200);self.preview.pack(fill='x')
        ttk.Label(f,text='Las firmas se asocian por DNI. Nombre de original: firma_DNI.png.',foreground=MUTED).pack(anchor='w',pady=(12,0))
        self.buscar_firma.trace_add('write',lambda *_:self.filtrar_firmas());self.lista_firmas.bind('<<TreeviewSelect>>',self.ver_firma)

    def editar_firma(self):
        if self.ocupado:return
        seleccion=self.lista_firmas.selection()
        if not seleccion:
            self.notificar('Selecciona una persona registrada en Firmas.',True);return
        persona=next((p for p in self.personas if p['dni']==seleccion[0]),None)
        if persona:
            from src.editor_firmas import EditorFirmas
            EditorFirmas(self,persona)

    def _documentos(self):
        f=self.pagina('Documentos');fila=ttk.Frame(f);fila.pack(fill='x',pady=(0,8));self.buscar_doc=tk.StringVar();ttk.Entry(fila,textvariable=self.buscar_doc).pack(side='left',fill='x',expand=True)
        self.filtro_tipo_doc=tk.StringVar(value='Todos')
        combo=ttk.Combobox(fila,textvariable=self.filtro_tipo_doc,values=['Todos','Constancias SST','Constancias RISST','Capacitaciones','Entrega EPP'],state='readonly',width=18);combo.pack(side='left',padx=(8,0))
        combo.bind('<<ComboboxSelected>>',lambda _:self.filtrar_documentos())
        ttk.Button(fila,text='Actualizar',command=self.filtrar_documentos,bootstyle='secondary-outline').pack(side='left',padx=8)
        ttk.Label(f,text='Busca por nombre de archivo, DNI o tipo. Filtra por categoría con el desplegable.',foreground=MUTED).pack(anchor='w',pady=(0,10))
        marco,self.docs=tabla(f,[('archivo','Archivo',400),('tipo','Tipo',75),('fecha','Modificado',150),('persona','Persona',200),('responsable','Responsable',180),('origen','Origen',110),('estado','Estado',150)]);marco.pack(fill='both',expand=True)
        fila=ttk.Frame(f);fila.pack(fill='x',pady=10);ttk.Button(fila,text='Abrir documento',command=lambda:self.abrir_desde(self.docs,self.mapa_docs)).pack(side='left')
        ttk.Button(fila,text='Abrir carpeta',command=self.abrir_carpeta_doc,bootstyle='secondary-outline').pack(side='left',padx=10);self.boton(fila,'Archivar selección',self.archivar_documentos_seleccionados,'secondary-outline',side='left',padx=6);self.cantidad_doc=ttk.Label(fila,foreground=MUTED);self.cantidad_doc.pack(side='right')
        pag=ttk.Frame(f);pag.pack(fill='x',pady=(0,6))
        self._doc_btn_ant=ttk.Button(pag,text='← Anterior',command=self._doc_pag_ant,bootstyle='secondary-outline');self._doc_btn_ant.pack(side='left')
        self._doc_lbl_pag=ttk.Label(pag,foreground=MUTED);self._doc_lbl_pag.pack(side='left',padx=12)
        self._doc_btn_sig=ttk.Button(pag,text='Siguiente →',command=self._doc_pag_sig,bootstyle='secondary-outline');self._doc_btn_sig.pack(side='left')
        self._doc_pagina=0;self._doc_por_pagina=50;self._docs_filtrados=[]
        self.buscar_doc.trace_add('write',lambda *_:self.filtrar_documentos());self.docs.bind('<Double-1>',lambda _:self.abrir_desde(self.docs,self.mapa_docs))

    def _configuracion(self):
        f=self.pagina('Configuración')
        from src.responsable_entrega import listar_responsables, cargar_responsable
        ttk.Label(f,text='Responsable de entrega de EPP',font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,8))
        self.responsables_entrega = listar_responsables()
        self.responsable_opcion = tk.StringVar()
        self.responsable_combo = ttk.Combobox(f,textvariable=self.responsable_opcion,state='readonly',
            values=[f"{p['dni']} · {p.get('apellido','')} {p.get('nombre','')}".strip() for p in self.responsables_entrega])
        self.responsable_combo.pack(fill='x',pady=(0,8))
        acciones_responsable=ttk.Frame(f);acciones_responsable.pack(fill='x')
        self.boton(acciones_responsable,'Guardar responsable',self.guardar_responsable_entrega,side='left')
        self.boton(acciones_responsable,'Desactivar responsable',self.desactivar_responsable_entrega,'secondary-outline',side='left',padx=10)
        self.estado_responsable=ttk.Label(f,wraplength=780,foreground=MUTED)
        self.estado_responsable.pack(anchor='w',pady=(8,20))
        self.actualizar_responsable_entrega()
        ttk.Label(f,text='Firmas compartidas entre computadoras',font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,8))
        self.carpeta_compartida = tk.StringVar()
        google=ttk.LabelFrame(f,text='Google Drive · conexión directa',padding=12)
        google.pack(fill='x',pady=(0,12))
        self.estado_google=ttk.Label(google,text='',wraplength=760,foreground=MUTED);self.estado_google.pack(anchor='w')
        ttk.Label(google,text='Google solicitará un permiso amplio de Drive. Mara Control limita la sincronización a las firmas PNG de la carpeta elegida.',wraplength=760,foreground=MUTED).pack(anchor='w',pady=6)
        ttk.Label(google,text='Los cambios conservan versiones en Drive. Usa la conexión directa en todas las PC para recibir la firma vigente.',wraplength=760,foreground=MUTED).pack(anchor='w',pady=(0,6))
        botones_google=ttk.Frame(google);botones_google.pack(fill='x')
        self.boton(botones_google,'Iniciar sesión con Google',self.conectar_google,side='left')
        self.boton(botones_google,'Elegir carpeta en Drive',self.elegir_carpeta_google,'secondary-outline',side='left',padx=8)
        self.boton(botones_google,'Desconectar esta PC',self.desconectar_cuenta_google,'secondary-outline',side='left')
        self.boton(google,'Configurar acceso de la empresa…',self.importar_cliente_google,'secondary-outline',anchor='w',pady=6)
        self.actualizar_estado_google()
        ttk.Label(f,text='Alternativa: carpeta de Google Drive para escritorio',foreground=MUTED).pack(anchor='w')
        ttk.Entry(f,textvariable=self.carpeta_compartida,state='readonly').pack(fill='x')
        acciones_firmas=ttk.Frame(f);acciones_firmas.pack(fill='x',pady=8)
        self.boton(acciones_firmas,'Elegir carpeta compartida',self.elegir_carpeta_firmas,'secondary-outline',side='left')
        self.boton(acciones_firmas,'Sincronizar firmas',self.sincronizar_firmas_compartidas,side='left',padx=10)
        self.estado_compartidas=ttk.Label(f,text='Selecciona la carpeta privada de firmas disponible mediante Drive para escritorio. Comprueba primero que Drive esté sincronizado.',wraplength=780,foreground=MUTED)
        self.estado_compartidas.pack(anchor='w',pady=(0,20))
        from src.firmas_compartidas import cargar_configuracion
        try:
            configuracion_firmas=cargar_configuracion()
            self.carpeta_compartida.set(configuracion_firmas.get('carpeta',''))
            if configuracion_firmas.get('ultima_sync'):
                self.estado_compartidas.configure(text='Última copia desde carpeta '+configuracion_firmas['ultima_sync'])
        except (OSError,ValueError,TypeError):
            self.estado_compartidas.configure(text='Revisa la configuración de firmas compartidas y selecciona una carpeta disponible.')
        self.actualizacion_disponible = None
        ttk.Label(f,text='Actualizaciones de Mara Control',font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,8))
        try:
            instalada = json.loads((PROJECT_ROOT/'.actualizacion'/'version.json').read_text(encoding='utf-8')).get('version', 'Sin versión registrada')
        except (OSError,ValueError,AttributeError):
            instalada = 'Sin versión registrada'
        self.version_actualizacion = ttk.Label(f,text=f'Versión instalada {instalada}. Busca actualizaciones para consultar GitHub.',foreground=MUTED,wraplength=780)
        self.version_actualizacion.pack(anchor='w',pady=(0,10))
        acciones = ttk.Frame(f)
        acciones.pack(fill='x',pady=(0,20))
        self.boton(acciones,'Buscar actualizaciones',self.buscar_actualizaciones,side='left')
        self.boton(acciones,'Actualizar aplicación',self.actualizar_aplicacion,'primary-outline',side='left',padx=10)
        for titulo,attr in [('Exportación PDF','pdf_estado'),('Formatos del sistema','formatos')]:
            ttk.Label(f,text=titulo,font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,8));v=ttk.Label(f,foreground=MUTED,wraplength=780);v.pack(anchor='w',pady=(0,12));setattr(self,attr,v)
        ttk.Button(f,text='Abrir plantillas',command=lambda:self.abrir(PROJECT_ROOT/'data'/'plantillas'),bootstyle='secondary-outline').pack(anchor='w',pady=(0,20))
        ttk.Label(f,text='Respaldos',font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,8));ttk.Label(f,text='Guarda la base, los documentos y las firmas. Las copias anteriores se conservan.',foreground=MUTED,wraplength=780).pack(anchor='w')
        fila=ttk.Frame(f);fila.pack(fill='x',pady=(12,20));self.boton(fila,'Crear respaldo',lambda:self.trabajo('Creando respaldo…',lambda:crear_respaldo(PROJECT_ROOT),lambda p:self.notificar(f'Respaldo creado: {p.name}')),side='left')
        ttk.Button(fila,text='Abrir respaldos',command=lambda:self.abrir(PROJECT_ROOT/'respaldos'),bootstyle='secondary-outline').pack(side='left',padx=10)
        ttk.Label(f,text='Procesamiento de firmas',font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,8))
        ttk.Label(f,text='Las firmas nuevas se limpian localmente con el motor de Firma IA. Conserva los originales y revisa la vista previa del resultado.',foreground=MUTED,wraplength=780).pack(anchor='w')

    def actualizar_responsable_entrega(self):
        from src.responsable_entrega import cargar_responsable
        perfil=cargar_responsable()
        if perfil:
            nombre=f"{perfil.get('apellido','')} {perfil.get('nombre','')}".strip()
            firma='Firma disponible para ENTREGUÉ.' if perfil.get('firma_disponible') else 'Firma pendiente: los editables se pueden generar.'
            self.estado_responsable.configure(text=f"Responsable activo: {nombre} · {perfil['dni']}. {firma}")
            self.responsable_opcion.set(f"{perfil['dni']} · {nombre}")
            self.estado_responsable_epp.configure(text=f'Responsable ENTREGUÉ: {nombre}. {firma}')
        else:
            self.estado_responsable.configure(text='Responsable pendiente. Selecciona una persona de Trabajadores para la firma ENTREGUÉ.')
            self.responsable_opcion.set('')
            self.estado_responsable_epp.configure(text='Responsable ENTREGUÉ pendiente. Puedes configurarlo en Configuración.')

    def guardar_responsable_entrega(self):
        from src.responsable_entrega import configurar_responsable
        dni=self.responsable_opcion.get().split(' · ')[0]
        if not dni:
            self.notificar('Selecciona al responsable por DNI.',True);return
        try:
            configurar_responsable(dni)
            self.actualizar_responsable_entrega()
            self.notificar('Responsable de entrega guardado para esta computadora.')
        except ValueError as error:
            self.notificar(str(error),True)

    def desactivar_responsable_entrega(self):
        from src.responsable_entrega import desactivar_responsable
        desactivar_responsable()
        self.actualizar_responsable_entrega()
        self.notificar('Responsable de entrega desactivado.')

    def buscar_actualizaciones(self):
        def consultar():
            try:
                import actualizar
                return actualizar.comprobar_actualizacion(PROJECT_ROOT)
            except Exception:
                return {'error': 'No se pudo consultar GitHub. Comprueba la conexión y vuelve a intentarlo.'}
        def mostrar(datos):
            self.actualizacion_disponible = None
            if datos.get('error'):
                self.version_actualizacion.configure(text=datos['error'])
                return
            actual = datos.get('version_actual', '')
            remota = datos.get('version_remota', '')
            texto = f'Versión instalada {actual} · Publicada {remota}'
            if datos.get('disponible'):
                self.actualizacion_disponible = datos
                texto += '. Hay una actualización disponible.'
            else:
                texto += '. La aplicación está actualizada.'
            self.version_actualizacion.configure(text=texto)
            self.notificar(texto)
        self.trabajo('Consultando actualizaciones en GitHub…', consultar, mostrar)

    def actualizar_aplicacion(self):
        if self.ocupado or self.asistente.en_curso:
            self.notificar('Espera a que termine la operación actual antes de actualizar.',True)
            return
        if not self.actualizacion_disponible:
            self.notificar('Busca actualizaciones para comprobar la versión disponible.')
            return
        if not messagebox.askyesno(
                'Actualizar Mara Control',
                'La aplicación se cerrará para instalar la actualización.\n\n'
                'Los campos que todavía no hayas generado se perderán al cerrar.\n'
                'Continúa cuando hayas terminado tus pedidos. ¿Actualizar ahora?',
                parent=self):
            return
        helper = PROJECT_ROOT / 'actualizar.py'
        try:
            python = Path(sys.executable)
            if python.name.lower() == 'pythonw.exe':
                python = python.with_name('python.exe')
            subprocess.Popen(
                [str(python), str(helper), '--wait-pid', str(os.getpid()), '--gui', '--commit', str(self.actualizacion_disponible['commit'])],
                cwd=str(PROJECT_ROOT), creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError:
            self.notificar('No se pudo iniciar el actualizador. Vuelve a intentarlo.',True)
            return
        self.destroy()

    def elegir_carpeta_firmas(self):
        from src.firmas_compartidas import configurar_carpeta
        ruta=filedialog.askdirectory(title='Selecciona la carpeta privada de firmas sincronizada')
        if not ruta:return
        try:
            configuracion=configurar_carpeta(ruta)
            self.actualizar_estado_google()
            self.carpeta_compartida.set(configuracion['carpeta'])
            self.estado_compartidas.configure(text='Carpeta configurada. Sincroniza para revisar las firmas disponibles.')
        except ValueError as error:
            self.estado_compartidas.configure(text=str(error))

    def actualizar_estado_google(self):
        if not hasattr(self,'estado_google'):return
        from src.google_drive_auth import estado
        from src.firmas_compartidas import cargar_configuracion
        try:
            cuenta=estado();conexion=cargar_configuracion()
            if not cuenta['componentes']:texto='Falta el componente Google: instala el paquete actualizado para conectar directamente.'
            elif not cuenta['cliente_configurado']:texto='Configuración inicial de empresa pendiente. Importa el archivo OAuth de escritorio.'
            elif not cuenta['conectado']:texto='Acceso de empresa preparado. Pulsa Iniciar sesión con Google.'
            else:
                texto='Sesión guardada para '+cuenta['email']
                if conexion.get('modo')=='google':
                    texto+=' · Carpeta: '+(conexion.get('google_folder_name') or 'Pendiente de elegir')
                    if conexion.get('google_ultima_sync'):texto+=' · Última sincronización confirmada: '+conexion['google_ultima_sync']
                else:texto+=' · Está activo el modo de carpeta local.'
            self.estado_google.configure(text=texto)
        except (OSError,ValueError):self.estado_google.configure(text='Revisa la configuración de Google de esta PC.')

    def importar_cliente_google(self):
        ruta=filedialog.askopenfilename(title='Configuración OAuth de escritorio de la empresa',filetypes=[('Configuración Google','*.json')])
        if not ruta:return
        from src.google_drive_auth import importar_cliente
        try:
            importar_cliente(ruta);self.actualizar_estado_google();self.notificar('Acceso de empresa configurado. Ahora inicia sesión con Google.')
        except (OSError,ValueError) as error:self.notificar(str(error),True)

    def conectar_google(self):
        from src.google_drive_auth import conectar
        from src.firmas_compartidas import registrar_cuenta_google
        def finalizado(cuenta):
            registrar_cuenta_google(cuenta);self.actualizar_estado_google()
            self.notificar('Cuenta autorizada. Elige la carpeta compartida de firmas.')
            self.elegir_carpeta_google()
        self.trabajo('Abriendo Google en el navegador. Autoriza tu cuenta y vuelve al programa…',conectar,finalizado)

    def elegir_carpeta_google(self):
        from src.google_drive_firmas import Api
        def buscar():
            api=Api()
            try:return api.folders()
            finally:api.close()
        def listado(carpetas):
            ventana=tk.Toplevel(self);ventana.title('Elegir carpeta compartida de firmas');ventana.geometry('720x500');ventana.minsize(540,360)
            cuerpo=ttk.Frame(ventana,padding=16);cuerpo.pack(fill='both',expand=True)
            pie=ttk.Frame(cuerpo);pie.pack(side='bottom',fill='x',pady=(10,0))
            ttk.Label(cuerpo,text='Carpetas de Drive cuyo nombre contiene Mara. También puedes pegar el enlace exacto.',wraplength=670).pack(anchor='w',pady=(0,10))
            marco,lista=tabla(cuerpo,[('nombre','Carpeta',460)],height=7);marco.pack(fill='both',expand=True)
            for folder in carpetas:
                if not lista.exists(folder['id']):lista.insert('','end',iid=folder['id'],values=(folder['name'],))
            enlace=tk.StringVar();ttk.Label(pie,text='Enlace de carpeta, si no aparece en la lista').pack(anchor='w',pady=(10,0));ttk.Entry(pie,textvariable=enlace).pack(fill='x')
            aviso=ttk.Label(pie,text='',wraplength=650);aviso.pack(anchor='w',pady=8)
            def usar():
                if self.ocupado:return
                ids=lista.selection();valor=enlace.get().strip() or (ids[0] if ids else '')
                if not valor:aviso.configure(text='Selecciona la carpeta compartida de firmas o pega su enlace.');return
                from src.firmas_compartidas import configurar_google
                def listo(_):
                    if ventana.winfo_exists():ventana.destroy()
                    self.actualizar_estado_google();self.sincronizar_firmas_compartidas()
                self.trabajo('Comprobando la cuenta y el acceso a la carpeta…',lambda:configurar_google(valor),listo)
            ttk.Button(pie,text='Usar carpeta y sincronizar firmas',command=usar).pack(anchor='w')
            lista.bind('<Double-1>',lambda event:usar())
            ventana.bind('<Return>',lambda event:usar())
        self.trabajo('Buscando la carpeta en tu cuenta de Google…',buscar,listado)

    def desconectar_cuenta_google(self):
        if self.ocupado:return
        if not messagebox.askyesno('Desconectar esta PC','Se cerrará la sesión de Google de esta PC. Tus firmas locales se conservan. ¿Continuar?',parent=self):return
        from src.firmas_compartidas import desconectar_google
        desconectar_google();self.actualizar_estado_google();self.notificar('Sesión de Google cerrada en esta PC.')

    def sincronizar_firmas_compartidas(self):
        from src.firmas_compartidas import sincronizar_firmas
        def finalizado(resultado):
            self.actualizar_estado_google()
            texto=f"Firmas nuevas: {resultado.get('nuevas',0)} · Actualizadas: {resultado.get('actualizadas',0)}"
            texto+=f" · Publicadas: {resultado.get('publicadas',0)}"
            if resultado.get('conflictos'):texto+=' · Revisa los conflictos informados.'
            if resultado.get('errores'):texto+=' · Revisa los errores de sincronización.'
            detalles=resultado.get('conflictos',[])+resultado.get('errores',[])
            if detalles:texto+='\n'+'\n'.join(str(item) for item in detalles[:5])
            self.estado_compartidas.configure(text=texto)
            self.recargar()
            self.actualizar_responsable_entrega()
            self.notificar(texto)
        self.trabajo('Sincronizando firmas compartidas…',sincronizar_firmas,finalizado)

    def archivar_documentos_seleccionados(self):
        from src.documentos_historial import archivar_documentos
        seleccion=self.docs.selection()
        if not seleccion:
            self.notificar('Selecciona un documento para archivarlo.');return
        rutas=[self.mapa_docs[identificador] for identificador in seleccion]
        if not messagebox.askyesno('Archivar documentos','Se trasladarán al archivo histórico estos documentos:\n\n'+'\n'.join(p.name for p in rutas)+'\n\n¿Archivar ahora?',parent=self):return
        def listo(rutas_archivadas):
            self.filtrar_documentos()
            self.notificar(f'{len(rutas_archivadas)} documentos conservados en el archivo histórico.')
        self.trabajo('Archivando documentos…',lambda:archivar_documentos(rutas,PROJECT_ROOT),listo)

    def recargar(self):
        with get_connection() as c:self.personas=[dict(r) for r in c.execute('SELECT * FROM trabajadores ORDER BY apellido,nombre')]
        self.filtrar_lista();self.filtrar_firmas()
        for s in self.selectores:s.cargar(self.personas)
        from src.responsable_entrega import listar_responsables
        self.responsables_entrega=listar_responsables()
        self.responsable_combo.configure(values=[f"{p['dni']} · {p.get('apellido','')} {p.get('nombre','')}".strip() for p in self.responsables_entrega])
        self.actualizar_inicio()

    def firma(self,t):return (CARPETA_FIRMAS/f"firma_{t['dni']}.png").is_file()

    def filtrar_lista(self):
        self.lista.delete(*self.lista.get_children());res=filtrar_trabajadores(self.personas,self.buscar.get(),self.filtro_estado.get())
        for t in res:self.lista.insert('','end',iid=t['dni'],values=(t['dni'],nombre_completo(t),t.get('cargo') or '—',t['estado'],'Disponible' if self.firma(t) else 'Pendiente'))
        self.conteo.config(text=f'{len(res)} de {len(self.personas)} trabajadores' if self.personas else 'Aún no hay trabajadores. Sincroniza Google Sheets o importa un Excel para comenzar.')

    def _ver_trabajador(self,_=None):
        ids=self.lista.selection()
        if not ids:return
        dni=ids[0];t=next((p for p in self.personas if p['dni']==dni),None)
        if not t:return
        win=tk.Toplevel(self);win.title(f"{nombre_completo(t)} — {dni}");win.geometry('660x560');win.resizable(True,True);win.configure(bg=BG)
        win.transient(self);win.grab_set()
        # --- datos personales ---
        cab=tk.Frame(win,bg='white',padx=16,pady=14);cab.pack(fill='x',padx=14,pady=(14,0))
        info=tk.Frame(cab,bg='white');info.pack(side='left',fill='both',expand=True)
        tk.Label(info,text=nombre_completo(t),bg='white',fg=INK,font=('Segoe UI',14,'bold')).pack(anchor='w')
        tk.Label(info,text=f"DNI: {dni}    Cargo: {t.get('cargo') or '—'}    Estado: {t['estado']}",bg='white',fg=MUTED,font=('Segoe UI',10)).pack(anchor='w',pady=(4,0))
        ruta_firma=CARPETA_FIRMAS/f"firma_{dni}.png"
        if ruta_firma.exists():
            try:
                with Image.open(ruta_firma) as im:im.thumbnail((80,60));win._firma_img=ImageTk.PhotoImage(im.copy())
                tk.Label(cab,image=win._firma_img,bg='white').pack(side='right',padx=(10,0))
            except OSError:tk.Label(cab,text='Error firma',bg='white',fg=MUTED).pack(side='right')
        else:tk.Label(cab,text='Sin firma',bg='white',fg=MUTED,font=('Segoe UI',9)).pack(side='right',padx=(10,0))
        # --- documentos generados ---
        tk.Label(win,text='Documentos generados',bg=BG,fg=INK,font=('Segoe UI',11,'bold')).pack(anchor='w',padx=14,pady=(12,4))
        with get_connection() as c:
            docs=c.execute('SELECT tipo_documento,fecha_generacion,ruta_archivo FROM documentos_generados WHERE dni_trabajador=? ORDER BY fecha_generacion DESC',( dni,)).fetchall()
        if docs:
            marco,tv=tabla(win,[('tipo','Tipo',220),('fecha','Fecha',150),('archivo','Archivo',250)],height=min(8,len(docs)));marco.pack(fill='both',expand=True,padx=14)
            for r in docs:
                nombre_archivo=Path(r['ruta_archivo']).name if r['ruta_archivo'] else ''
                tv.insert('','end',values=(r['tipo_documento'].replace('CONSTANCIA_','').replace('_',' ').title(),r['fecha_generacion'][:16],nombre_archivo))
        else:tk.Label(win,text='Sin documentos generados.',bg=BG,fg=MUTED).pack(anchor='w',padx=14)
        # --- EPPs entregados ---
        with get_connection() as c:
            epps=c.execute('SELECT fecha,area,equipos FROM entregas_epp WHERE dni_trabajador=? ORDER BY fecha DESC',(dni,)).fetchall()
        if epps:
            tk.Label(win,text='EPPs entregados',bg=BG,fg=INK,font=('Segoe UI',11,'bold')).pack(anchor='w',padx=14,pady=(10,4))
            marco2,tv2=tabla(win,[('fecha','Fecha',120),('area','Área',150),('equipos','Equipos',340)],height=min(4,len(epps)));marco2.pack(fill='x',padx=14)
            for r in epps:tv2.insert('','end',values=(r['fecha'],r['area'] or '',r['equipos'] or ''))
        # --- cerrar ---
        ttk.Button(win,text='Cerrar',command=win.destroy,bootstyle='secondary').pack(pady=(12,14))

    def filtrar_firmas(self):
        seleccion=self.lista_firmas.selection()
        self.lista_firmas.delete(*self.lista_firmas.get_children())
        for t in filtrar_trabajadores(self.personas,self.buscar_firma.get()):self.lista_firmas.insert('','end',iid=t['dni'],values=(t['dni'],nombre_completo(t),'Disponible' if self.firma(t) else 'Pendiente'))
        self.preview.config(image='',text='Selecciona un trabajador')
        if seleccion and self.lista_firmas.exists(seleccion[0]):
            self.lista_firmas.selection_set(seleccion[0]);self.lista_firmas.focus(seleccion[0]);self.ver_firma()

    def ver_firma(self,_=None):
        ids=self.lista_firmas.selection()
        if not ids:return
        ruta=CARPETA_FIRMAS/f'firma_{ids[0]}.png'
        if not ruta.exists():self.preview.config(image='',text='Este trabajador no tiene firma disponible.');return
        try:
            with Image.open(ruta) as im:im.thumbnail((200,160));self.firma_img=ImageTk.PhotoImage(im.copy())
            self.preview.config(image=self.firma_img,text='')
        except OSError:self.preview.config(image='',text='No se pudo leer la imagen.')

    def archivos_documentos(self):
        from src.documentos_historial import listar_documentos
        registros=listar_documentos(PROJECT_ROOT)
        self._documentos_datos={str(registro['ruta']):registro for registro in registros}
        return [registro['ruta'] for registro in registros]

    def actualizar_inicio(self):
        activos=[t for t in self.personas if t.get('estado')=='ACTIVO'];archivos=self.archivos_documentos()
        for e,v in zip(self.metricas,[len(activos),sum(self.firma(t) for t in activos),len(archivos)]):e.config(text=str(v))
        ultimo=self.estado.get('ultima_sincronizacion');self.sync_estado.config(text=f'Última sincronización: {ultimo}' if ultimo else 'Aún no se ha sincronizado Sheets desde esta versión. Importa o sincroniza en Trabajadores.')
        self.recientes.delete(*self.recientes.get_children());self.mapa_recientes={}
        for i,p in enumerate(archivos[:5]):self.mapa_recientes[str(i)]=p;self.recientes.insert('','end',iid=str(i),values=(p.name,datetime.fromtimestamp(p.stat().st_mtime).strftime('%d/%m/%Y %H:%M')))

    _FILTROS_TIPO_DOC = {
        'Constancias SST': {'entrega_de_funciones','induccion_hombre','recomendaciones_sst','politica_sst','politica_negativa','politica_alcohol'},
        'Constancias RISST': {'constancia_risst','risst'},
        'Capacitaciones': {'asistencia','capacitacion'},
        'Entrega EPP': {'entrega_epp','epp'},
    }

    def filtrar_documentos(self):
        palabras=normalizar(self.buscar_doc.get()).split()
        archivos=self.archivos_documentos()
        tipo=self.filtro_tipo_doc.get()
        if tipo!='Todos':
            claves=self._FILTROS_TIPO_DOC.get(tipo,set())
            archivos=[p for p in archivos if any(c in normalizar(p.name) for c in claves)]
        self._docs_filtrados=[p for p in archivos if all(q in normalizar(p.name+' '+str(self._documentos_datos.get(str(p),{}))) for q in palabras)]
        self._doc_pagina=0;self._mostrar_pagina_docs()

    def _mostrar_pagina_docs(self):
        self.docs.delete(*self.docs.get_children());self.mapa_docs={}
        inicio=self._doc_pagina*self._doc_por_pagina;fin=inicio+self._doc_por_pagina
        for p in self._docs_filtrados[inicio:fin]:
            k=str(len(self.mapa_docs));self.mapa_docs[k]=p;self.docs.insert('','end',iid=k,values=(p.name,p.suffix[1:].upper(),datetime.fromtimestamp(p.stat().st_mtime).strftime('%d/%m/%Y %H:%M'),self._documentos_datos.get(str(p),{}).get('persona',''),self._documentos_datos.get(str(p),{}).get('responsable',''),self._documentos_datos.get(str(p),{}).get('origen',''),self._documentos_datos.get(str(p),{}).get('estado','')))
        total=len(self._docs_filtrados);paginas=max(1,(total+self._doc_por_pagina-1)//self._doc_por_pagina)
        self.cantidad_doc.config(text=f'{total} documentos')
        self._doc_lbl_pag.config(text=f'Página {self._doc_pagina+1} de {paginas}')
        self._doc_btn_ant.config(state='normal' if self._doc_pagina>0 else 'disabled')
        self._doc_btn_sig.config(state='normal' if self._doc_pagina<paginas-1 else 'disabled')

    def _doc_pag_ant(self):
        if self._doc_pagina>0:self._doc_pagina-=1;self._mostrar_pagina_docs()

    def _doc_pag_sig(self):
        paginas=max(1,(len(self._docs_filtrados)+self._doc_por_pagina-1)//self._doc_por_pagina)
        if self._doc_pagina<paginas-1:self._doc_pagina+=1;self._mostrar_pagina_docs()

    def abrir_desde(self,vista,mapa):
        ids=vista.selection()
        if ids:self.abrir(mapa[ids[0]])

    def abrir_carpeta_doc(self):
        ids=self.docs.selection();self.abrir(self.mapa_docs[ids[0]].parent if ids else CARPETA_SALIDA)

    def abrir(self,ruta):
        if ruta is not None:
            try:os.startfile(str(ruta))
            except OSError as exc:self.notificar(f'No se pudo abrir: {exc}',True)

    def estado_config(self):
        self.actualizar_estado_google()
        self.pdf_estado.config(text='Disponible. Puedes generar constancias PDF.' if localizar_libreoffice() else 'Conversor no instalado. Excel funciona con normalidad. Para PDF instala LibreOffice; si usas una instalación especial configura SGSST_LIBREOFFICE con la ruta de soffice.exe.')
        errores=revisar_plantillas();self.formatos.config(text='\n'.join(errores) if errores else 'Asistencia, constancias RISST y entrega EPP: formatos disponibles.')

    def notificar(self,texto,error=False):self.mensaje.config(text=texto,foreground='#b34835' if error else ACCENT)

    def trabajo(self,texto,funcion,terminado):
        if self.ocupado:self.notificar('Espera a que termine la operación actual.');return
        self.ocupado=True;self.notificar(texto);self.progreso.pack(fill='x',pady=(0,5),before=self.mensaje);self.progreso.start(12)
        for b in self.botones:b.configure(state='disabled')
        def run():
            try:self.eventos.put((True,funcion(),terminado))
            except Exception as exc:self.eventos.put((False,str(exc),None))
        threading.Thread(target=run,daemon=True).start()

    def _eventos(self):
        try:
            while True:
                ok,res,callback=self.eventos.get_nowait();self.ocupado=False;self.progreso.stop();self.progreso.pack_forget()
                for b in self.botones:b.configure(state='normal')
                if ok:
                    try:callback(res)
                    except Exception as exc:self.notificar(str(exc),True)
                else:self.notificar(res,True)
        except queue.Empty:pass
        self.after(100,self._eventos)

    def sincronizar(self,automatica=False):
        def listo(res):
            if not res['errores']:
                self.estado['ultima_sincronizacion']=datetime.now().strftime('%d/%m/%Y %H:%M')
                ruta=PROJECT_ROOT/'data'/'estado_interfaz.json';tmp=ruta.with_suffix('.tmp');tmp.write_text(json.dumps(self.estado,ensure_ascii=False),encoding='utf-8');tmp.replace(ruta)
            self.recargar();self.notificar(f"Sheets: {res['nuevos']} nuevos, {res['actualizados']} actualizados, {res['omitidos']} omitidos."+(' Revisar: '+'; '.join(res['errores'][:2]) if res['errores'] else ''),bool(res['errores']))
        funcion=(lambda:sincronizar_desde_sheets(usar_cache=False)) if automatica else sincronizar_desde_sheets
        self.trabajo('Actualizando trabajadores desde Google Sheets…',funcion,listo)

    def importar(self):
        ruta=filedialog.askopenfilename(title='Importar trabajadores',filetypes=[('Excel','*.xlsx')])
        if not ruta:return
        def listo(res):self.recargar();self.notificar(f"Excel: {res['importados']} importados, {res['omitidos']} omitidos."+(' Revisar: '+'; '.join(res['errores'][:2]) if res['errores'] else ''),bool(res['errores']))
        self.trabajo('Importando trabajadores…',lambda:importar_trabajadores(ruta),listo)

    def seleccion(self,s):
        personas=list(s.elegidos.values())
        if not personas:raise ValueError('Agrega al menos un trabajador a la selección.')
        return personas

    def confirmar_firmas(self,personas):
        faltan=[nombre_completo(t) for t in personas if not self.firma(t)]
        return not faltan or messagebox.askyesno('Firmas pendientes','No se encontró firma para:\n'+'\n'.join(faltan[:8])+ ('\nY más trabajadores.' if len(faltan)>8 else '')+'\n\n¿Generar sin esas firmas?',parent=self)

    def generado(self,ruta):
        self.ultimo=Path(ruta);self.resultado_acciones.pack(anchor='w',pady=(6,0));self.notificar(f'Documento guardado: {self.ultimo.name}');self.actualizar_inicio()

    def guardar_cap(self):
        try:tema=requerido(self.tema.get(),'Tema');fecha=validar_fecha(self.fecha.get());hora=validar_hora(self.hora.get());personas=self.seleccion(self.cap)
        except ValueError as exc:self.error_cap.config(text=str(exc));return
        self.error_cap.config(text='')
        if self.confirmar_firmas(personas):self.trabajo('Generando asistencia…',lambda:guardar_registro_capacitacion(tema,fecha,hora,personas),self.generado)

    def guardar_epp(self):
        try:
            fecha=validar_fecha(self.fecha_epp.get());area=requerido(self.area.get(),'Área');personas=self.seleccion(self.epp);equipos=[e for e,v in self.equipos.items() if v.get()]
            if not equipos:raise ValueError('Selecciona al menos un equipo.')
        except ValueError as exc:self.error_epp.config(text=str(exc));return
        self.error_epp.config(text='')
        if not self.confirmar_firmas(personas):return
        def listo(res):
            if res['archivos']:self.generado(res['archivos'][-1])
            texto=f"EPP: {len(res['archivos'])} documentos generados para {len(personas)} personas. Usa Abrir carpeta para ver todos."
            if res['errores']:texto+=' '+str(len(res['errores']))+' errores: '+res['errores'][0]
            self.notificar(texto,bool(res['errores']))
        self.trabajo('Generando un cargo por persona…',lambda:generar_lote_epp(personas,equipos,fecha,area),listo)

    def generar_risst(self):
        try:fecha=validar_fecha(self.fecha_risst.get());personas=self.seleccion(self.risst)
        except ValueError as exc:self.error_risst.config(text=str(exc));return
        self.error_risst.config(text='')
        if not self.confirmar_firmas(personas):return
        def generar():return [generar_constancia(t['dni'],t['nombre'],t.get('apellido') or '',t.get('cargo') or '',fecha) for t in personas]
        def listo(res):
            correctos=[r for ok,r in res if ok];errores=[r for ok,r in res if not ok]
            if correctos:self.generado(CARPETA_SALIDA/correctos[-1])
            self.notificar(f'Constancias: {len(correctos)} generadas, {len(errores)} con error.'+(' '+errores[0] if errores else ''),bool(errores))
        self.trabajo('Generando constancias seleccionadas…',generar,listo)

    def procesar_firmas(self):
        if self.ocupado:return
        def procesar():
            resultado=procesar_todas_firmas()
            from src.firmas_compartidas import hay_conexion, sincronizar_firmas
            if hay_conexion():
                try:
                    resultado['compartidas']=sincronizar_firmas()
                except (OSError,ValueError):
                    resultado['aviso_compartida']='Firmas locales conservadas; no se pudo acceder a la carpeta compartida.'
            return resultado
        def listo(res):
            self.recargar()
            texto=f"Firmas: {res['procesadas']} procesadas, {res['omitidas']} ya existentes, {len(res['errores'])} errores."
            if res['errores']:texto+=' '+res['errores'][0]
            elif not res['procesadas']:
                texto+=' Para agregar una imagen: selecciona al trabajador y pulsa Preparar firma seleccionada. El lote solo lee Abrir originales.'
            compartidas=res.get('compartidas')
            if compartidas:
                texto+=f" Copiadas a carpeta compartida: {compartidas.get('publicadas',0)}."
                if compartidas.get('errores') or compartidas.get('conflictos'):
                    texto+=' Hay avisos de sincronización; revisa Configuración.'
            if res.get('aviso_compartida'):texto+=' '+res['aviso_compartida']
            self.notificar(texto,bool(res['errores']) or bool(res.get('aviso_compartida')))
        self.trabajo('Procesando firmas nuevas localmente…',procesar,listo)



def main():
    app=App();app.mainloop()


if __name__=='__main__':main()
