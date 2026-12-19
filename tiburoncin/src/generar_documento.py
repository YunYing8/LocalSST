import re
from src.validaciones import validar_dni, validar_fecha, requerido
from src.archivos import nombre_unico, validar_office
from src.diagnostico import localizar_libreoffice
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from docx.shared import Cm, Pt
from docxtpl import DocxTemplate, InlineImage

from src.config import (
    CARPETA_FIRMAS,
    CARPETA_SALIDA,
    PLANTILLA_RISST,
)
from src.database import get_connection

_MESES = {
    1: 'enero',    2: 'febrero',  3: 'marzo',    4: 'abril',
    5: 'mayo',     6: 'junio',    7: 'julio',     8: 'agosto',
    9: 'septiembre', 10: 'octubre', 11: 'noviembre', 12: 'diciembre',
}

_INVALID_CHARS = re.compile(r'[\\/:*?"<>|]')


def _safe_filename(text: str) -> str:
    """Elimina caracteres inválidos para nombres de archivo."""
    return _INVALID_CHARS.sub('_', text).replace(' ', '_')


def convertir_fecha(fecha_str: str) -> str:
    """'dd/mm/yyyy'  →  'Lima, D de mes del YYYY'"""
    try:
        fecha = datetime.strptime(fecha_str.strip(), '%d/%m/%Y')
        return f"Lima, {fecha.day} de {_MESES[fecha.month]} del {fecha.year}"
    except Exception:
        return fecha_str


def _aplicar_fuente(doc: DocxTemplate) -> None:
    """Aplica Century Gothic 11pt a todos los runs del documento."""
    for paragraph in doc.paragraphs:
        for run in paragraph.runs:
            run.font.name = 'Century Gothic'
            run.font.size = Pt(11)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.font.name = 'Century Gothic'
                        run.font.size = Pt(11)


def _docx_a_pdf(ruta_docx: Path) -> Path:
    """Convierte un .docx a PDF usando LibreOffice. Retorna la ruta del PDF generado."""
    ruta_pdf = ruta_docx.with_suffix('.pdf')

    soffice = localizar_libreoffice()
    if not soffice:
        raise RuntimeError('Para generar PDF instala LibreOffice o configura SGSST_LIBREOFFICE.')

    subprocess.run(
        [soffice, '--headless', '--convert-to', 'pdf',
         '--outdir', str(ruta_docx.parent), str(ruta_docx)],
        check=True,
        capture_output=True,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    if not ruta_pdf.exists():
        raise RuntimeError(f"PDF no generado: {ruta_pdf}")

    return ruta_pdf


def generar_constancia(
    dni: str,
    nombre: str,
    apellido: str,
    cargo: str,
    fecha: str,
    *, carpeta_salida=None, convertir_pdf=True, registrar=True, devolver_ruta=False,
) -> tuple[bool, str]:
    """
    Genera la constancia RISST para un trabajador y la convierte a PDF.
    Retorna (True, nombre_pdf) o (False, mensaje_error).
    """
    try:
        validar_dni(dni)
        validar_fecha(fecha)
        requerido(nombre, 'Nombre')
        validar_office(PLANTILLA_RISST, 'docx')
        if not PLANTILLA_RISST.exists():
            return False, f"Plantilla no encontrada: {PLANTILLA_RISST}"

        doc = DocxTemplate(str(PLANTILLA_RISST))

        ruta_firma = CARPETA_FIRMAS / f"firma_{dni}.png"
        nombre_completo = f"{apellido} {nombre}".strip() if apellido else nombre
        contexto = {
            'NOMBRE':    nombre_completo,
            'APELLIDOS': apellido or nombre,
            'DNI':       dni,
            'CARGO':     cargo or '',
            'FECHA':     convertir_fecha(fecha),
        }
        if ruta_firma.exists():
            contexto['FIRMA'] = InlineImage(doc, str(ruta_firma), width=Cm(4))

        doc.render(contexto)
        _aplicar_fuente(doc)

        carpeta_trabajador = (Path(carpeta_salida) if carpeta_salida is not None
                               else CARPETA_SALIDA / _safe_filename(f"{nombre_completo}_{dni}"))
        carpeta_trabajador.mkdir(parents=True, exist_ok=True)

        nombre_docx = nombre_unico("constancia_RISST", ".docx")
        ruta_docx   = carpeta_trabajador / nombre_docx
        doc.save(str(ruta_docx))

        ruta_final = ruta_docx
        aviso = ''
        if convertir_pdf and localizar_libreoffice():
            ruta_final = _docx_a_pdf(ruta_docx)
        elif convertir_pdf:
            aviso = ' (solo DOCX — instala LibreOffice para PDF)'

        if registrar:
            with get_connection() as conn:
                conn.execute(
                    """INSERT INTO documentos_generados
                       (dni_trabajador, tipo_documento, ruta_archivo)
                       VALUES (?, 'CONSTANCIA_RISST', ?)""",
                    (dni, str(ruta_final)),
                )

        return True, str(ruta_docx) if devolver_ruta else ruta_final.name + aviso

    except Exception as exc:
        return False, str(exc)


def generar_todas_constancias(fecha: str) -> dict:
    """
    Genera constancias para todos los trabajadores ACTIVOS.
    Retorna {"total", "exitosos", "fallidos", "log"}.
    """
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT dni, nombre, apellido, cargo FROM trabajadores "
            "WHERE estado = 'ACTIVO' ORDER BY nombre ASC"
        ).fetchall()
    trabajadores = [dict(r) for r in rows]

    exitosos = 0
    fallidos = 0
    log: list[str] = []

    for t in trabajadores:
        ok, msg = generar_constancia(
            t['dni'],
            t['nombre'],
            t['apellido'] or '',
            t['cargo'] or '',
            fecha,
        )
        if ok:
            exitosos += 1
            log.append(f"OK   {t['nombre']}  →  {msg}")
        else:
            fallidos += 1
            log.append(f"ERR  {t['nombre']}  →  {msg}")

    return {
        "total":    len(trabajadores),
        "exitosos": exitosos,
        "fallidos": fallidos,
        "log":      log,
    }
