"""Inicio de la aplicación de escritorio sin consola de Windows."""
from pathlib import Path
import os
import sys
import logging
from logging.handlers import RotatingFileHandler


def main():
    root=Path(__file__).resolve().parent
    os.chdir(root)
    logdir=root/'logs'
    try:
        logdir.mkdir(exist_ok=True)
        logging.basicConfig(level=logging.WARNING,
            handlers=[RotatingFileHandler(logdir/'inicio.log',maxBytes=1_000_000,backupCount=2,encoding='utf-8')],
            format='%(asctime)s %(levelname)s %(message)s',force=True)
        # pythonw no dispone de streams de consola. Evitar fallos en librerías
        # que imprimen información incidental y no guardar datos personales.
        with open(os.devnull,'w',encoding='utf-8') as salida:
            anterior=(sys.stdout,sys.stderr)
            try:
                sys.stdout=salida;sys.stderr=salida
                from iniciar import main as iniciar_app
                iniciar_app()
            finally:
                sys.stdout,sys.stderr=anterior
    except (Exception,SystemExit) as exc:
        if isinstance(exc,SystemExit) and exc.code in (0,None):
            return
        from actualizar import AplicacionAbierta
        if isinstance(exc,AplicacionAbierta):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,
                'Mara Control ya está abierto o se está actualizando.\n\nUsa la ventana existente. Para cargar una versión nueva, ciérrala primero y vuelve a abrir el programa.',
                'Mara Control',64)
            return
        # Registrar tipo y ubicación del fallo, sin volcar variables de datos.
        import traceback
        frames=traceback.extract_tb(exc.__traceback__)
        logging.error('Fallo de inicio (%s): %s',type(exc).__name__,
                      ' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in frames))
        try:
            import tkinter as tk
            from tkinter import messagebox
            aviso=tk.Tk();aviso.withdraw()
            messagebox.showerror('Grúas Mara',
                'No se pudo iniciar la aplicación.\n\nSi faltan dependencias, ejecuta Preparar.bat.\n'
                'El diagnóstico está en logs/inicio.log.',parent=aviso)
            aviso.destroy()
        except Exception:
            # Alternativa nativa si la instalación de Tk está dañada.
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,'No se pudo iniciar Grúas Mara. Revisa logs/inicio.log o ejecuta Preparar.bat.','Grúas Mara',16)
        raise SystemExit(1)


if __name__=='__main__':
    main()
