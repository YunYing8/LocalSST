"""Chat flotante Tiburoncin para solicitar documentos desde cualquier pantalla."""
from pathlib import Path
import time
from urllib.parse import urlparse
import tkinter as tk
from tkinter.scrolledtext import ScrolledText
import ttkbootstrap as ttk
from PIL import Image, ImageTk
from src import asistente_documentos as servicio
from src.config import PROJECT_ROOT


class AsistenteDocumentos:
    def __init__(self, app):
        self.app = app
        self.ventana = None
        self.contexto = None
        self.carpeta = None
        self.en_curso = False
        self.icono = None
        self.visible = False
        self.espera_id = None
        self.inicio_pedido = None

    def instalar_lanzador(self):
        ruta = PROJECT_ROOT / 'assets' / 'tiburoncin.png'
        if ruta.is_file():
            with Image.open(ruta) as imagen:
                imagen.thumbnail((44, 44))
                self.icono = ImageTk.PhotoImage(imagen.copy())
        self.invitacion = tk.Label(
            self.app, text='Hola, soy Tiburoncin.\n¿EPP, RISST o capacitaciones?',
            bg='white', fg='#173443', font=('Segoe UI', 10),
            justify='left', padx=15, pady=11, relief='solid', borderwidth=1,
            cursor='hand2')
        self.invitacion.bind('<Button-1>', lambda _: self.abrir_chat())
        self.lanzador = ttk.Button(
            self.app, text='Tiburoncin', image=self.icono, compound='left',
            command=self.alternar, bootstyle='primary', padding=(14, 8))
        self.app.tiburoncin_btn = self.lanzador
        self.lanzador.place(relx=1, rely=1, anchor='se', x=-22, y=-18)
        self.invitacion.place(relx=1, rely=1, anchor='se', x=-22, y=-92)
        self.app.bind('<Configure>', self._ajustar_evento, add='+')

    def _ajustar_evento(self, evento):
        if evento.widget is self.app and self.visible:
            self.ajustar_panel()

    def ajustar_panel(self):
        ancho = min(452, max(340, self.app.winfo_width() - 44))
        alto = min(640, max(400, self.app.winfo_height() - 114))
        self.ventana.place(relx=1, rely=1, anchor='se', x=-22, y=-92,
                           width=ancho, height=alto)
        self.ventana.lift()
        self.lanzador.lift()

    def alternar(self):
        if self.visible:
            self.ocultar()
        else:
            self.abrir_chat()

    def ocultar(self):
        if self.ventana is not None:
            self.ventana.place_forget()
        self.visible = False
        self.invitacion.place(relx=1, rely=1, anchor='se', x=-22, y=-92)
        self.invitacion.lift()
        self.lanzador.lift()

    def abrir_chat(self):
        self.invitacion.place_forget()
        if self.ventana is not None and self.ventana.winfo_exists():
            self.visible = True
            self.ajustar_panel()
            self.texto.focus_set()
            return
        self.ventana = tk.Frame(self.app, bg='white', highlightbackground='#cbd6dd',
                               highlightthickness=1, borderwidth=0)
        self.ventana.rowconfigure(1, weight=1)
        self.ventana.columnconfigure(0, weight=1)
        cabecera = tk.Frame(self.ventana, bg='#173443', padx=14, pady=11)
        cabecera.grid(row=0, column=0, sticky='ew')
        if self.icono is not None:
            tk.Label(cabecera, image=self.icono, bg='#173443').pack(side='left', padx=(0, 10))
        cerrar = tk.Button(cabecera, text='×', command=self.ocultar, bg='#173443',
                           fg='white', activebackground='#236780', activeforeground='white',
                           relief='flat', borderwidth=0, font=('Segoe UI', 19),
                           cursor='hand2', padx=7)
        cerrar.pack(side='right')
        tk.Label(cabecera, text='Tiburoncin', bg='#173443', fg='white',
                 font=('Segoe UI', 14, 'bold')).pack(anchor='w')
        tk.Label(cabecera, text='Tus formatos, listos para entregar', bg='#173443',
                 fg='#b8dce8', font=('Segoe UI', 9)).pack(anchor='w')
        self.historial = ScrolledText(
            self.ventana, wrap='word', state='disabled', font=('Segoe UI', 10),
            padx=14, pady=14, bg='#f5f8fa', fg='#173443', relief='flat',
            borderwidth=0, highlightthickness=0, cursor='arrow')
        self.historial.grid(row=1, column=0, sticky='nsew')
        self.historial.tag_configure('usuario', foreground='#236780', font=('Segoe UI', 10, 'bold'))
        self.historial.tag_configure('asistente', foreground='#173443', font=('Segoe UI', 10, 'bold'))
        self.historial.tag_configure('mensaje_usuario', background='#e1f0f5', lmargin1=32,
                                     lmargin2=32, rmargin=4, spacing1=3, spacing3=6)
        self.historial.tag_configure('mensaje_asistente', background='white', lmargin1=4,
                                     lmargin2=4, rmargin=28, spacing1=3, spacing3=6)
        pie = tk.Frame(self.ventana, bg='white', padx=12, pady=10)
        pie.grid(row=2, column=0, sticky='ew')
        key = servicio.configuracion_ia('SGSST_ASSISTANT_API_KEY')
        model = servicio.configuracion_ia('SGSST_ASSISTANT_MODEL')
        base = servicio.configuracion_ia('SGSST_ASSISTANT_BASE_URL', 'https://api.openai.com/v1')
        local = urlparse(base).hostname in ('127.0.0.1', 'localhost', '::1')
        configured = bool(key and model)
        self.usar_ia = tk.BooleanVar(value=configured and local)
        if configured and not local:
            ttk.Checkbutton(pie, text='Usar proveedor IA configurado para este texto',
                            variable=self.usar_ia).pack(anchor='w', pady=(0, 5))
        entrada = tk.Frame(pie, bg='#d4dfe6', padx=1, pady=1)
        entrada.pack(fill='x')
        self.texto = tk.Text(entrada, height=3, wrap='word', font=('Segoe UI', 10),
                            padx=9, pady=8, relief='flat', highlightthickness=0)
        self.texto.pack(fill='x')
        self.texto.bind('<Return>', self._enviar_teclado)
        self.texto.bind('<Shift-Return>', self._nueva_linea)
        self.texto.bind('<KP_Enter>', self._enviar_teclado)
        self.aviso = tk.Label(pie, text='Enter envía · Shift+Enter agrega una línea', bg='white',
                              fg='#657886', font=('Segoe UI', 8), anchor='w', wraplength=410)
        self.aviso.pack(fill='x', pady=(5, 7))
        self.proceso = ttk.Progressbar(pie, mode='indeterminate')
        acciones = tk.Frame(pie, bg='white')
        acciones.pack(fill='x')
        self.nuevo_btn = self.app.boton(
            acciones, 'Nuevo pedido', self.nuevo, 'secondary-outline', side='left')
        self.enviar_btn = ttk.Button(acciones, text='Enviar', command=self.enviar)
        self.enviar_btn.pack(side='right')
        self.abrir_btn = self.app.boton(
            acciones, 'Abrir carpeta', self.abrir, 'primary-outline', side='right', padx=6)
        self.agregar('Tiburoncin', 'Hola. Preparo entregas EPP, constancias RISST y asistencias de capacitación.\n'
                     'Dime el formato y las personas. Para una capacitación, indica también tema y hora.\n'
                     'Te preguntaré únicamente los datos que falten.')
        self.visible = True
        self.ajustar_panel()
        self.texto.focus_set()


    def agregar(self, autor, mensaje):
        tag = 'usuario' if autor == 'Tú' else 'asistente'
        self.historial.configure(state='normal')
        self.historial.insert('end', autor + '\n', tag)
        self.historial.insert('end', str(mensaje).strip() + '\n',
                              'mensaje_usuario' if autor == 'Tú' else 'mensaje_asistente')
        self.historial.insert('end', '\n')
        self.historial.configure(state='disabled')
        self.historial.see('end')

    def _enviar_teclado(self, _):
        self.enviar()
        return 'break'

    def _nueva_linea(self, _):
        self.texto.insert('insert', '\n')
        return 'break'

    def responder_inmediato(self, texto, respuesta):
        self.texto.delete('1.0', 'end')
        self.agregar('Tú', texto)
        accion = respuesta.get('accion')
        mensaje = respuesta.get('mensaje', '')
        if respuesta.get('estado') == 'cancelado':
            if self.en_curso:
                mensaje = 'Tu pedido sigue en proceso. Espera la entrega para iniciar otro.'
            else:
                self.contexto = None
                self.carpeta = None
        elif accion == 'estado':
            if self.en_curso:
                mensaje = 'Sigo procesando tu pedido. La respuesta aparecerá aquí al terminar.'
            elif self.contexto:
                mensaje = 'Tu pedido está pendiente de los datos que te solicité. Respóndelos aquí para completarlo.'
            elif self.carpeta and self.carpeta.is_dir():
                mensaje = f'La última entrega está disponible en {self.carpeta}. Puedes abrirla con Abrir carpeta.'
            else:
                mensaje = 'Todavía no hay una entrega en este chat. Dime qué formatos necesitas.'
        elif accion in ('ubicacion_carpeta', 'abrir_carpeta'):
            if self.carpeta and self.carpeta.is_dir():
                mensaje = f'La última entrega está en {self.carpeta}.'
                if accion == 'abrir_carpeta':
                    self.app.abrir(self.carpeta)
            else:
                mensaje = 'La carpeta estará disponible cuando se prepare tu primera entrega.'
        elif not self.en_curso:
            self.contexto = respuesta.get('contexto', self.contexto)
        self.agregar('Tiburoncin', mensaje)
        if not self.en_curso:
            self.aviso.configure(text='Responde los datos pendientes o escribe otro pedido.' if self.contexto else 'Escribe tu pedido.')
        self.texto.focus_set()

    def enviar(self):
        texto = self.texto.get('1.0', 'end').strip()
        if not texto:
            self.aviso.configure(text='Escribe el documento que necesitas.')
            return
        inmediata = servicio.respuesta_inmediata(texto, contexto=self.contexto)
        if inmediata is not None:
            self.responder_inmediato(texto, inmediata)
            return
        if self.en_curso:
            self.aviso.configure(text='Sigo procesando tu pedido. Te responderé aquí al terminar.')
            return
        if self.app.ocupado:
            self.agregar('Tiburoncin', 'Hay otra operación en curso. Conservé tu texto para que puedas enviarlo cuando termine.')
            self.aviso.configure(text='Espera a que termine la otra operación y vuelve a enviar.')
            return
        contexto = self.contexto
        usar_ia = self.usar_ia.get()
        self.en_curso = True
        self.texto.delete('1.0', 'end')
        self.agregar('Tú', texto)
        self.aviso.configure(text='Procesando tu mensaje…')
        self.agregar('Tiburoncin', 'Recibí tu mensaje. Lo estoy revisando…')
        self.proceso.pack(fill='x', pady=(0, 5), before=self.aviso)
        self.proceso.start(12)
        self.inicio_pedido = time.monotonic()
        self.espera_id = self.app.after(12000, self.mostrar_espera)

        def ejecutar():
            try:
                respuesta = servicio.resolver_solicitud(texto, usar_ia=usar_ia, contexto=contexto)
                if respuesta['estado'] == 'listo':
                    respuesta['entrega'] = servicio.generar_pedido(respuesta['pedido'])
                    respuesta['entrega']['observaciones'] = respuesta['pedido'].get('avisos', [])
                return respuesta
            except TimeoutError:
                return {'estado': 'error', 'mensaje': 'La interpretación tardó demasiado. Vuelve a enviar el pedido con el documento y el DNI.'}
            except ValueError:
                return {'estado': 'error', 'mensaje': 'No pude interpretar o preparar el pedido. Indica el formato, el DNI y los datos necesarios y vuelve a enviarlo.'}
            except Exception:
                return {'estado': 'error', 'mensaje': 'No pude completar el pedido por un error del programa. Vuelve a intentarlo; tus documentos guardados se conservan.'}

        self.app.trabajo('Tiburoncin está procesando el mensaje…', ejecutar, self.recibir)

    def mostrar_espera(self):
        self.espera_id = None
        if self.en_curso:
            segundos = int(time.monotonic() - self.inicio_pedido)
            self.aviso.configure(text=f'Sigo procesando tu mensaje · {segundos} segundos.')
            self.espera_id = self.app.after(1000, self.mostrar_espera)

    def recibir(self, respuesta):
        try:
            estado = respuesta.get('estado')
            if estado == 'faltantes':
                self.contexto = respuesta.get('contexto')
                self.agregar('Tiburoncin', respuesta.get('mensaje', 'Completa los datos del pedido.'))
                self.aviso.configure(text='Responde aquí para completar este pedido.')
                self.app.notificar('Tiburoncin necesita un dato para completar el pedido.')
            elif estado in ('informativo', 'cancelado'):
                if estado == 'cancelado':
                    self.contexto = None
                    self.carpeta = None
                else:
                    self.contexto = respuesta.get('contexto', self.contexto)
                self.agregar('Tiburoncin', respuesta.get('mensaje', 'Dime qué formatos necesitas.'))
                self.aviso.configure(text='Responde aquí o escribe otro pedido.')
            elif estado == 'listo':
                self.contexto = None
                self.entregado(respuesta['entrega'], respuesta.get('mensaje', ''))
            else:
                self.contexto = None
                self.agregar('Tiburoncin', respuesta.get('mensaje', 'No pude completar el pedido. Inténtalo nuevamente.'))
                self.aviso.configure(text='Escribe un pedido de formatos o vuelve a intentarlo.')
                self.app.notificar('Revisa la respuesta de Tiburoncin.', estado == 'error')
        except Exception:
            self.contexto = None
            self.agregar('Tiburoncin', 'No pude mostrar el resultado del pedido. Vuelve a intentarlo; los documentos que ya se guardaron se conservan.')
            self.aviso.configure(text='Reenvía el pedido para recuperar la entrega.')
            self.app.notificar('Tiburoncin no pudo mostrar el resultado.', True)
        finally:
            self.en_curso = False
            self.proceso.stop()
            self.proceso.pack_forget()
            if self.espera_id is not None:
                self.app.after_cancel(self.espera_id)
                self.espera_id = None
            self.texto.focus_set()

    def entregado(self, datos, mensaje=''):
        self.carpeta = Path(datos['carpeta'])
        archivos = datos.get('archivos', [])
        pendientes = datos.get('pendientes', [])
        lineas = [mensaje] if mensaje else []
        lineas += [f'Carpeta preparada en {self.carpeta}']
        for ruta in archivos:
            archivo = Path(ruta)
            try:
                nombre = str(archivo.relative_to(self.carpeta))
            except ValueError:
                nombre = str(archivo)
            lineas.append(nombre)
        observaciones = list(dict.fromkeys(datos.get('observaciones', []) + datos.get('avisos', [])))
        if observaciones:
            lineas += ['Observaciones'] + list(observaciones)
        respaldos = datos.get('respaldos', [])
        if respaldos:
            lineas.append(f'Se conservaron {len(respaldos)} respaldos de versiones anteriores.')
        if pendientes:
            lineas += ['Pendientes'] + list(pendientes)
        self.agregar('Tiburoncin', '\n'.join(lineas))
        self.aviso.configure(text='Puedes abrir la carpeta o escribir otro pedido.')
        self.app.actualizar_inicio()
        self.app.notificar(f'Tiburoncin entregó {len(archivos)} archivos · {len(pendientes)} pendientes.',
                           bool(pendientes))

    def nuevo(self):
        if self.en_curso or self.app.ocupado:
            self.aviso.configure(text='Espera a que termine el pedido en curso.')
            return
        self.contexto = None
        self.carpeta = None
        self.texto.delete('1.0', 'end')
        self.agregar('Tiburoncin', 'Nuevo pedido. ¿Qué formatos necesitas y para quién?')
        self.aviso.configure(text='Escribe tu pedido.')
        self.texto.focus_set()

    def abrir(self):
        if self.carpeta is not None:
            self.app.abrir(self.carpeta)
        else:
            self.aviso.configure(text='La carpeta estará disponible cuando se generen los documentos.')

