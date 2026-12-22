import csv
import re
import unicodedata
from datetime import datetime

import requests

from src.config import GOOGLE_SHEET_ID, SHEETS_CACHE_PATH
from src.database import get_connection

_UPSERT = """
INSERT INTO trabajadores
    (dni, nombre, apellido, cargo, fecha_nacimiento, correo, celular, estado,
     created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%S', 'now'))
ON CONFLICT(dni) DO UPDATE SET
    nombre           = COALESCE(NULLIF(excluded.nombre, ''), trabajadores.nombre),
    apellido         = COALESCE(NULLIF(excluded.apellido, ''), trabajadores.apellido),
    cargo            = COALESCE(NULLIF(excluded.cargo, ''), trabajadores.cargo),
    fecha_nacimiento = COALESCE(NULLIF(excluded.fecha_nacimiento, ''), trabajadores.fecha_nacimiento),
    correo           = COALESCE(NULLIF(excluded.correo, ''), trabajadores.correo),
    celular          = COALESCE(NULLIF(excluded.celular, ''), trabajadores.celular),
    estado           = excluded.estado
"""

_ALIASES = {
    'nombre':           ['nombre', 'nombres', 'nombre_trabajador', 'primer_nombre'],
    'apellido':         ['apellido', 'apellidos', 'apellido_paterno'],
    'dni':              ['dni', 'documento', 'n° documento', 'nro documento',
                         'num documento', 'doc identidad', 'nro doc'],
    'cargo':            ['cargo', 'puesto', 'ocupacion', 'posicion'],
    'estado':           ['estado', 'situacion', 'condicion'],
    'fecha_nacimiento': ['fecha de nacimiento', 'fecha_nacimiento',
                         'nacimiento', 'fec nacimiento'],
    'correo':           ['correo electronico', 'correo electrónico',
                         'correo', 'email', 'e-mail'],
    'celular':          ['celular', 'telefono', 'teléfono', 'movil',
                         'móvil', 'cel'],
}

_RE_DNI = re.compile(r'^\d{8}$')


def _normalizar(texto: str) -> str:
    t = unicodedata.normalize('NFD', texto.strip())
    t = ''.join(c for c in t if unicodedata.category(c) != 'Mn')
    return t.casefold()


def _buscar_columna(encabezados: list[str], campo: str) -> int | None:
    aliases = _ALIASES.get(campo, [campo])
    norm = [_normalizar(h) for h in encabezados]
    for alias in aliases:
        a = _normalizar(alias)
        if a in norm:
            return norm.index(a)
    return None


def _descargar_csv() -> str:
    url = (
        f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEET_ID}"
        f"/gviz/tq?tqx=out:csv&sheet=Registro"
    )
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    contenido = response.content.decode('utf-8-sig')
    return contenido


def sincronizar_desde_sheets(usar_cache=True) -> dict:
    """
    Descarga la hoja 'Registro' del Google Sheet y sincroniza contra SQLite.
    Si no hay conexión, usa el cache local.
    Retorna: {"nuevos": int, "actualizados": int, "omitidos": int, "errores": list}
    """
    errores: list[str] = []

    descargado = False
    try:
        contenido = _descargar_csv()
        descargado = True
    except (requests.RequestException, OSError):
        if not usar_cache:
            return {"nuevos":0,"actualizados":0,"omitidos":0,
                    "errores":["Sin conexión con Sheets. Se conservan los trabajadores guardados en esta PC."]}
        if SHEETS_CACHE_PATH.is_file():
            contenido = SHEETS_CACHE_PATH.read_text(encoding='utf-8')
            fecha_cache = datetime.fromtimestamp(
                SHEETS_CACHE_PATH.stat().st_mtime
            ).strftime('%d/%m/%Y %H:%M')
            errores.append(
                f"Sin conexión. Usando datos de la última sincronización "
                f"exitosa ({fecha_cache})."
            )
        else:
            return {
                "nuevos": 0, "actualizados": 0, "omitidos": 0,
                "errores": [
                    "Sin conexión y no hay datos en cache. "
                    "Conecta a internet e intenta de nuevo."
                ],
            }

    lineas = list(csv.reader(contenido.splitlines()))
    if not lineas:
        return {"nuevos": 0, "actualizados": 0, "omitidos": 0,
                "errores": ["Hoja vacía"]}

    encabezados = lineas[0]

    idx_nombre   = _buscar_columna(encabezados, 'nombre')
    idx_apellido = _buscar_columna(encabezados, 'apellido')
    idx_dni      = _buscar_columna(encabezados, 'dni')
    idx_cargo    = _buscar_columna(encabezados, 'cargo')
    idx_estado   = _buscar_columna(encabezados, 'estado')

    faltantes = []
    for campo, idx in [('Nombre', idx_nombre), ('Apellido', idx_apellido),
                       ('DNI', idx_dni), ('Cargo', idx_cargo),
                       ('Estado', idx_estado)]:
        if idx is None:
            faltantes.append(campo)

    if faltantes:
        return {
            "nuevos": 0, "actualizados": 0, "omitidos": 0,
            "errores": [
                f"Columna(s) no encontrada(s) en el Sheet: "
                f"{', '.join(faltantes)}. Revisa los encabezados."
            ],
        }

    idx_fn      = _buscar_columna(encabezados, 'fecha_nacimiento')
    idx_correo  = _buscar_columna(encabezados, 'correo')
    idx_celular = _buscar_columna(encabezados, 'celular')

    nuevos       = 0
    actualizados = 0
    omitidos     = 0

    def _get(fila, idx):
        return fila[idx].strip() if idx is not None and idx < len(fila) else None

    with get_connection() as conn:
        for i, fila in enumerate(lineas[1:], start=2):
            try:
                max_idx = max(
                    v for v in [idx_nombre, idx_apellido, idx_dni,
                                idx_cargo, idx_estado]
                    if v is not None
                )
                if len(fila) <= max_idx:
                    omitidos += 1
                    continue

                dni_raw = _get(fila, idx_dni)
                if not dni_raw:
                    omitidos += 1
                    continue

                dni = dni_raw.replace(' ', '').replace('-', '')
                if not _RE_DNI.match(dni):
                    errores.append(f"Fila {i}: DNI inválido '{dni_raw}'")
                    omitidos += 1
                    continue

                apellido = _get(fila, idx_apellido) or ''
                nombre_p = _get(fila, idx_nombre) or ''
                if not apellido and not nombre_p:
                    omitidos += 1
                    continue

                cargo    = _get(fila, idx_cargo)
                estado_raw = _get(fila, idx_estado)
                if not estado_raw or not estado_raw.strip():
                    anterior = conn.execute(
                        "SELECT estado FROM trabajadores WHERE dni=?", (dni,)).fetchone()
                    estado = anterior["estado"] if anterior else "PENDIENTE"
                    errores.append(f"Fila {i}: estado vacío; se conserva el anterior o queda PENDIENTE.")
                else:
                    estado = estado_raw.upper()

                fecha_nac = _get(fila, idx_fn)
                correo    = _get(fila, idx_correo)
                celular   = _get(fila, idx_celular)

                existe = conn.execute(
                    "SELECT 1 FROM trabajadores WHERE dni = ?", (dni,)
                ).fetchone()

                conn.execute(
                    _UPSERT,
                    (dni, nombre_p, apellido, cargo, fecha_nac,
                     correo, celular, estado),
                )

                if existe:
                    actualizados += 1
                else:
                    nuevos += 1

            except Exception as exc:
                errores.append(f"Fila {i}: {exc}")

    if descargado:
        from uuid import uuid4
        SHEETS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporal = SHEETS_CACHE_PATH.with_name("." + uuid4().hex + ".tmp")
        try:
            temporal.write_text(contenido, encoding="utf-8")
            temporal.replace(SHEETS_CACHE_PATH)
        except OSError:
            errores.append("Los datos se sincronizaron, pero no se pudo actualizar la copia sin conexión.")
        finally:
            temporal.unlink(missing_ok=True)

    return {
        "nuevos":       nuevos,
        "actualizados": actualizados,
        "omitidos":     omitidos,
        "errores":      errores,
    }
