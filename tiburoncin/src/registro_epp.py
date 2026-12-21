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


def _firma_centrada(ws, fuente, celda):
    """Escala uniformemente dentro de la celda o rango combinado, sin estirar."""
    from openpyxl.utils.cell import coordinate_to_tuple
    from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor, AnchorMarker
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils.units import pixels_to_EMU, points_to_pixels
    row,col=coordinate_to_tuple(celda)
    rango=next((r for r in ws.merged_cells.ranges if celda in r),None)
    c0,c1=(rango.min_col,rango.max_col) if rango else (col,col)
    r0,r1=(rango.min_row,rango.max_row) if rango else (row,row)
    def ancho(c):
        dimensiones=[d for d in ws.column_dimensions.values() if (d.min or 0)<=c<=(d.max or 0)]
        d=min(dimensiones,key=lambda d:d.max-d.min) if dimensiones else None
        if d and d.hidden:return 0
        return int((d.width if d else ws.sheet_format.defaultColWidth or 8.43)*7+5)
    width=sum(ancho(c) for c in range(c0,c1+1))
    height=sum(points_to_pixels(ws.row_dimensions[r].height or ws.sheet_format.defaultRowHeight or 15) for r in range(r0,r1+1))
    image=ExcelImage(fuente)
    scale=min(max(1,width-8)/image.width,max(1,height-8)/image.height,FIRMA_ALTO_PX/image.height)
    image.width,image.height=image.width*scale,image.height*scale
    image.anchor=OneCellAnchor(
        _from=AnchorMarker(col=c0-1,row=r0-1,colOff=pixels_to_EMU((width-image.width)/2),rowOff=pixels_to_EMU((height-image.height)/2)),
        ext=XDRPositiveSize2D(pixels_to_EMU(image.width),pixels_to_EMU(image.height)))
    ws.add_image(image)


def generar_lote_epp(personas,epps,fecha,area,*,carpeta_salida=None,registrar=True):
    from src.responsable_entrega import snapshot_responsable
    responsable=snapshot_responsable()
    resultado={'archivos':[],'errores':[]}
    vistos=set()
    for persona in personas:
        dni=persona['dni']
        if dni in vistos:continue
        vistos.add(dni)
        try:
            ruta=generar_registro_epp(persona,epps,fecha,area,carpeta_salida=carpeta_salida,registrar=registrar,responsable=responsable)
            resultado['archivos'].append(ruta)
        except Exception as error:
            resultado['errores'].append(f"DNI {dni}: {error}")
    return resultado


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
            _firma_centrada(ws,str(firma_path),f"F{fila}")

        if epp and responsable and responsable.get("firma_bytes"):
            _firma_centrada(ws,BytesIO(responsable["firma_bytes"]),f"H{fila}")

    if responsable and responsable.get("firma_bytes"):
        _firma_centrada(ws,BytesIO(responsable["firma_bytes"]),"H38")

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
