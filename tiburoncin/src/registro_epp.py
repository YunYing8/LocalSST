"""
Generador de Cargo de Entrega de EPP en Excel.

Carga la plantilla EPPs.xlsx y rellena solo las celdas dinámicas.
Salida: documentos_generados/EPP_{DNI}_{YYYYMMDD_HHMMSS}.xlsx
"""
from datetime import datetime
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.drawing.image import Image as ExcelImage

from src.config import CARPETA_FIRMAS, CARPETA_SALIDA, FIRMA_ALTO_PX, PLANTILLA_EPPS
from src.database import get_connection

from src.validaciones import validar_trabajador, validar_fecha, requerido
from src.archivos import nombre_unico, validar_office

# Catálogo editable, seis renglones disponibles en el formato actual.
EPPS_BASICOS = ['Casco de seguridad', 'Lentes de seguridad', 'Guantes de seguridad',
                'Calzado de seguridad', 'Protección auditiva', 'Chaleco reflectivo']

# Filas de la tabla de EPPs en la plantilla (filas 16 a 21 = 6 entregas)
_AUTO_RESPONSABLE = object()
_FILA_INICIO_EPPS = 16
_MAX_EPPS         = 6


def generar_registro_epp(trabajador: dict, epps: list[str], fecha: str,
                         area: str = "Taller", nro_registro: str = "", *,
                         carpeta_salida=None, registrar=True, responsable=_AUTO_RESPONSABLE) -> str:
    """
    Genera el Excel de Cargo de Entrega de EPP para un trabajador.

    trabajador   : dict con claves dni, nombre, apellido, cargo
    epps         : lista de nombres de equipos entregados (máx 6)
    fecha        : fecha de entrega (dd/mm/yyyy)
    area         : área del trabajador (por defecto "Taller")
    nro_registro : número de registro (opcional)
    Retorna      : ruta del archivo generado
    """
    if responsable is _AUTO_RESPONSABLE:
        from src.responsable_entrega import snapshot_responsable
        responsable = snapshot_responsable()
    validar_trabajador(trabajador)
    validar_fecha(fecha)
    if not epps:
        raise ValueError('Selecciona al menos un equipo.')
    if len(epps) > _MAX_EPPS:
        raise ValueError('El formato admite seis equipos. Genera otra entrega para los restantes.')
    epps = [requerido(e, 'Equipo') for e in epps]
    validar_office(PLANTILLA_EPPS, 'xlsx')
    salida = Path(carpeta_salida) if carpeta_salida is not None else CARPETA_SALIDA
    salida.mkdir(parents=True, exist_ok=True)

    apellido = (trabajador.get("apellido") or "").strip()
    nombre_p = (trabajador.get("nombre")   or "").strip()
    nombre   = f"{apellido} {nombre_p}".strip() if apellido else nombre_p
    dni      = trabajador.get("dni", "")
    cargo    = trabajador.get("cargo") or ""

    # Cargar plantilla sin modificar el original
    wb = load_workbook(BytesIO(PLANTILLA_EPPS.read_bytes()))
    ws = wb["ENTREGA"]

    # ── Celdas dinámicas ──────────────────────────────────────────────────────
    ws["C5"]  = nro_registro   # N° Registro
    ws["C12"] = nombre         # Nombre del trabajador
    ws["J12"] = dni            # DNI
    ws["C13"] = area           # Área (por defecto "Taller")
    ws["H13"] = cargo          # Puesto / Cargo

    # ── Tabla de EPPs (filas 16–21) ───────────────────────────────────────────
    firma_path = CARPETA_FIRMAS / f"firma_{dni}.png"

    for i in range(_MAX_EPPS):
        fila = _FILA_INICIO_EPPS + i
        epp  = epps[i] if i < len(epps) else ""

        ws[f"B{fila}"] = fecha if epp else ""   # Fecha
        ws[f"C{fila}"] = epp                    # Equipo entregado

        # Firma del trabajador (RECIBÍ) como imagen en columna F
        if epp and firma_path.exists():
            img        = ExcelImage(str(firma_path))
            img.height = FIRMA_ALTO_PX
            img.width  = int(FIRMA_ALTO_PX * 2.5)
            img.anchor = f"F{fila}"
            ws.add_image(img)

        if epp and responsable and responsable.get("firma_bytes"):
            entrega = ExcelImage(BytesIO(responsable["firma_bytes"]))
            entrega.height = FIRMA_ALTO_PX
            entrega.width = int(FIRMA_ALTO_PX * 2.5)
            entrega.anchor = f"H{fila}"
            ws.add_image(entrega)

    # ── Guardar como nuevo archivo ────────────────────────────────────────────
    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = nombre_unico(f"EPP_{dni}", ".xlsx")
    ruta     = salida / filename
    wb.save(str(ruta))
    wb.close()

    if not registrar:
        return str(ruta)

    try:
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO entregas_epp
                   (dni_trabajador, fecha, area, equipos, ruta_archivo)
                   VALUES (?, ?, ?, ?, ?)""",
                (dni, fecha, area, ','.join(epps), str(ruta)),
            )
            conn.execute(
                """INSERT INTO documentos_generados
                   (dni_trabajador, tipo_documento, ruta_archivo)
                   VALUES (?, 'ENTREGA_EPP', ?)""",
                (dni, str(ruta)),
            )
    except Exception:
        pass

    return str(ruta)
