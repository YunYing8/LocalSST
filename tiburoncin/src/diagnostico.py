from pathlib import Path
import os
import shutil
from src.config import PLANTILLA_ASISTENCIA, PLANTILLA_RISST, PLANTILLA_EPPS
from src.archivos import validar_office


def localizar_libreoffice():
    from src.config import PROJECT_ROOT
    opciones = [str(PROJECT_ROOT / 'dependencias' / 'LibreOffice' / 'program' / 'soffice.exe'), os.environ.get('SGSST_LIBREOFFICE'), shutil.which('soffice'), shutil.which('libreoffice')]
    for var in ('ProgramFiles', 'ProgramFiles(x86)'):
        base = os.environ.get(var)
        if base:
            opciones.append(str(Path(base) / 'LibreOffice' / 'program' / 'soffice.exe'))
    return next((str(p) for p in opciones if p and Path(p).is_file()), None)


def revisar_plantillas():
    import openpyxl
    errores = []
    for ruta, tipo, hoja in [(PLANTILLA_ASISTENCIA, 'xlsx', 'Lista Asistencia'), (PLANTILLA_EPPS, 'xlsx', 'ENTREGA'), (PLANTILLA_RISST, 'docx', None)]:
        try:
            validar_office(ruta, tipo)
            if hoja:
                wb = openpyxl.load_workbook(ruta, read_only=True)
                try:
                    if hoja not in wb.sheetnames:
                        raise ValueError(f'{ruta.name}: falta la hoja {hoja}.')
                finally:
                    wb.close()
        except (OSError, ValueError) as exc:
            errores.append(str(exc))
    return errores
