"""
Generador de constancias SST con docxtpl.

Cada constancia usa una plantilla DOCX con placeholders:
{{NOMBRE}}, {{DNI}}, {{CARGO}}, {{FECHA}}, {{FIRMA}}.
"""
import re
from datetime import datetime
from pathlib import Path

from docx.shared import Cm, Pt
from docxtpl import DocxTemplate, InlineImage

from src.config import CARPETA_FIRMAS, CARPETA_SALIDA, PLANTILLAS_SST
from src.database import get_connection
from src.diagnostico import localizar_libreoffice
from src.generar_documento import convertir_fecha, _docx_a_pdf, _safe_filename
from src.archivos import nombre_unico
from src.validaciones import validar_dni

TIPOS_CONSTANCIA = {
    'funciones':         'Entrega de funciones',
    'induccion':         'Inducción hombre nuevo',
    'recomendaciones':   'Recomendaciones SST',
    'politica_sst':      'Política SST',
    'politica_negativa': 'Política negativa trabajo inseguro',
    'politica_alcohol':  'Política alcohol y drogas',
}


def generar_constancia_sst(
    tipo: str,
    dni: str,
    nombre: str,
    apellido: str,
    cargo: str,
    fecha: str,
) -> tuple[bool, str]:
    validar_dni(dni)
    if tipo not in PLANTILLAS_SST:
        return False, f"Tipo de constancia no válido: {tipo}"

    plantilla = PLANTILLAS_SST[tipo]
    if not plantilla.exists():
        return False, f"Plantilla no encontrada: {plantilla.name}"

    CARPETA_SALIDA.mkdir(parents=True, exist_ok=True)

    try:
        doc = DocxTemplate(str(plantilla))
        nombre_completo = f"{apellido} {nombre}".strip() if apellido else nombre

        contexto = {
            'NOMBRE': nombre_completo,
            'DNI':    dni,
            'CARGO':  cargo or '',
            'FECHA':  convertir_fecha(fecha),
        }

        ruta_firma = CARPETA_FIRMAS / f"firma_{dni}.png"
        if ruta_firma.exists():
            contexto['FIRMA'] = InlineImage(doc, str(ruta_firma), width=Cm(4))

        doc.render(contexto)

        carpeta_trabajador = CARPETA_SALIDA / _safe_filename(f"{nombre_completo}_{dni}")
        carpeta_trabajador.mkdir(parents=True, exist_ok=True)

        etiqueta = _safe_filename(TIPOS_CONSTANCIA[tipo])
        nombre_docx = nombre_unico(etiqueta, ".docx")
        ruta_docx = carpeta_trabajador / nombre_docx
        doc.save(str(ruta_docx))

        ruta_final = ruta_docx
        aviso = ''
        if localizar_libreoffice():
            ruta_final = _docx_a_pdf(ruta_docx)
        else:
            aviso = ' (solo DOCX — instala LibreOffice para PDF)'

        try:
            with get_connection() as conn:
                conn.execute(
                    """INSERT INTO documentos_generados
                       (dni_trabajador, tipo_documento, ruta_archivo)
                       VALUES (?, ?, ?)""",
                    (dni, f'CONSTANCIA_{tipo.upper()}', str(ruta_final)),
                )
        except Exception:
            pass

        return True, ruta_final.name + aviso

    except Exception as exc:
        return False, str(exc)


def generar_lote_constancias(
    tipos: list[str],
    trabajadores: list[dict],
    fecha: str,
) -> dict:
    resultados = []
    for t in trabajadores:
        for tipo in tipos:
            ok, msg = generar_constancia_sst(
                tipo,
                t['dni'],
                t.get('nombre', ''),
                t.get('apellido', ''),
                t.get('cargo', ''),
                fecha,
            )
            resultados.append((ok, msg, t.get('nombre', ''), tipo))

    exitosos = sum(1 for ok, *_ in resultados if ok)
    fallidos = sum(1 for ok, *_ in resultados if not ok)
    errores = [f"{nombre} ({TIPOS_CONSTANCIA.get(tipo, tipo)}): {msg}"
               for ok, msg, nombre, tipo in resultados if not ok]

    return {
        'total': len(resultados),
        'exitosos': exitosos,
        'fallidos': fallidos,
        'errores': errores,
    }
