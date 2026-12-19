"""
Generador de registros de capacitación en Excel.

Plantilla: data/plantillas/plantilla_asistencia.xlsx
Salida:    documentos_generados/Asistencia_YYYYMMDD_HHMMSS.xlsx
"""
from pathlib import Path
import shutil
from io import BytesIO
from src.validaciones import requerido, validar_fecha, validar_hora, validar_trabajador
from src.archivos import nombre_unico, validar_office
from datetime import datetime

import openpyxl
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Alignment

from src.config import (
    CARPETA_FIRMAS,
    CARPETA_SALIDA,
    PLANTILLA_ASISTENCIA,
)
from src.database import get_connection


def capacidad_plantilla_asistencia():
    """Lee el número de filas numeradas sin escribir sobre el pie del formato."""
    validar_office(PLANTILLA_ASISTENCIA, 'xlsx')
    original = openpyxl.load_workbook(BytesIO(PLANTILLA_ASISTENCIA.read_bytes()), read_only=True)
    try:
        hoja = original['Lista Asistencia']
        capacidad = 0
        for fila in range(18, hoja.max_row + 1):
            if hoja[f'A{fila}'].value == capacidad + 1:
                capacidad += 1
            else:
                break
        if not capacidad:
            raise ValueError('No se pudo identificar la capacidad de asistentes de la plantilla.')
        return capacidad
    finally:
        original.close()


def guardar_registro_capacitacion(
    tema: str,
    fecha: str,
    hora: str,
    trabajadores: list[dict],
    *, carpeta_salida=None, registrar=True,
) -> str:
    """
    Genera el Excel de asistencia a capacitación.

    trabajadores: lista de dicts con claves 'dni', 'nombre', 'cargo'
    Retorna la ruta del archivo generado.
    """
    tema = requerido(tema, 'Tema')
    validar_fecha(fecha)
    validar_hora(hora)
    if not trabajadores:
        raise ValueError('Agrega al menos un trabajador.')
    for trabajador in trabajadores:
        validar_trabajador(trabajador)
    if len({t['dni'] for t in trabajadores}) != len(trabajadores):
        raise ValueError('Hay trabajadores duplicados.')
    validar_office(PLANTILLA_ASISTENCIA, 'xlsx')
    if not PLANTILLA_ASISTENCIA.exists():
        raise FileNotFoundError(f"Plantilla no encontrada: {PLANTILLA_ASISTENCIA}")

    capacidad = capacidad_plantilla_asistencia()
    if len(trabajadores) > capacidad:
        raise ValueError(f'El formato admite {capacidad} asistentes. Divide el registro en grupos.')
    salida = Path(carpeta_salida) if carpeta_salida is not None else CARPETA_SALIDA
    salida.mkdir(parents=True, exist_ok=True)

    nombre_archivo = nombre_unico("Asistencia", ".xlsx")
    ruta_destino   = salida / nombre_archivo
    wb = openpyxl.load_workbook(BytesIO(PLANTILLA_ASISTENCIA.read_bytes()))
    ws = wb['Lista Asistencia']

    ws['J14']  = tema
    ws['AI14'] = fecha
    ws['AI15'] = hora

    for i, t in enumerate(trabajadores):
        fila     = 18 + i
        dni      = t['dni']
        apellido = (t.get('apellido') or '').strip()
        nombre_p = (t.get('nombre')   or '').strip()
        nombre   = f"{apellido} {nombre_p}".strip() if apellido else nombre_p
        cargo    = t.get('cargo') or ''

        ws.merge_cells(f'B{fila}:M{fila}')
        ws[f'B{fila}'] = nombre
        ws[f'N{fila}'] = dni
        ws[f'R{fila}'] = 'TALLER/PLANTA'

        cell_cargo = ws[f'X{fila}']
        cell_cargo.value = cargo
        cell_cargo.alignment = Alignment(
            wrap_text=True, horizontal='center', vertical='center'
        )

        img_path = CARPETA_FIRMAS / f"firma_{dni}.png"
        if img_path.exists():
            img = ExcelImage(str(img_path))
            img.anchor = f'AI{fila}'
            ws.add_image(img)

    wb.save(str(ruta_destino))
    wb.close()

    if not registrar:
        return str(ruta_destino)

    try:
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO capacitaciones
                   (tema, fecha, hora, cantidad_asistentes, ruta_archivo)
                   VALUES (?, ?, ?, ?, ?)""",
                (tema, fecha, hora, len(trabajadores), str(ruta_destino)),
            )
            conn.execute(
                """INSERT INTO documentos_generados
                   (dni_trabajador, tipo_documento, ruta_archivo)
                   VALUES (?, 'ASISTENCIA_CAPACITACION', ?)""",
                (trabajadores[0]['dni'], str(ruta_destino)),
            )
    except Exception:
        pass

    return str(ruta_destino)
