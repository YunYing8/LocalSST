"""Entrada liviana: detectar dependencias antes de importar la interfaz."""
import importlib.util
import sys


def main():
    if sys.version_info < (3, 10):
        raise SystemExit('Se requiere Python 3.10 o posterior.')
    faltantes = [nombre for nombre in ('tkinter', 'openpyxl', 'PIL', 'requests', 'docxtpl', 'ttkbootstrap') if importlib.util.find_spec(nombre) is None]
    if faltantes:
        raise SystemExit('Faltan dependencias: ' + ', '.join(faltantes) + '\nEjecuta Preparar.bat para instalarlas.')
    from src.gui import main as iniciar_gui
    iniciar_gui()


if __name__ == '__main__':
    main()
