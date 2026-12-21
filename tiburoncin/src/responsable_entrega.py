"""Responsable de entrega seleccionado explícitamente del padrón local."""
from io import BytesIO
import hashlib
import json
import os
from uuid import uuid4
from PIL import Image
from src import config
from src.database import get_connection
from src.validaciones import validar_dni


def listar_responsables():
    with get_connection() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT dni,nombre,apellido,cargo FROM trabajadores ORDER BY apellido,nombre")]


def _persona(dni):
    with get_connection() as conn:
        row = conn.execute("SELECT dni,nombre,apellido,cargo FROM trabajadores WHERE dni=?", (dni,)).fetchone()
    return dict(row) if row else None


def configurar_responsable(dni):
    dni = validar_dni(dni)
    if not _persona(dni):
        raise ValueError("Selecciona una persona registrada en Trabajadores.")
    folder = config.DATA_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "responsable_entrega.json"
    temporary = folder / ("responsable_entrega_" + uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps({"dni": dni}), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return cargar_responsable()


def desactivar_responsable():
    (config.DATA_DIR / "responsable_entrega.json").unlink(missing_ok=True)


def cargar_responsable():
    try:
        data = json.loads((config.DATA_DIR / "responsable_entrega.json").read_text(encoding="utf-8"))
        persona = _persona(validar_dni(data["dni"]))
        if not persona:
            return None
        persona["firma_disponible"] = (config.CARPETA_FIRMAS / ("firma_" + persona["dni"] + ".png")).is_file()
        return persona
    except (OSError, ValueError, KeyError, TypeError):
        return None


def snapshot_responsable():
    persona = cargar_responsable()
    if not persona:
        return None
    result = {key: persona.get(key, "") for key in ("dni", "nombre", "apellido", "cargo")}
    result.update(firma_bytes=None, firma_sha256=None)
    try:
        raw = (config.CARPETA_FIRMAS / ("firma_" + persona["dni"] + ".png")).read_bytes()
        if len(raw) > 10_000_000:
            return result
        with Image.open(BytesIO(raw)) as image:
            if image.format not in ("PNG", "JPEG") or image.width * image.height > 20_000_000:
                return result
            image.verify()
        result.update(firma_bytes=raw, firma_sha256=hashlib.sha256(raw).hexdigest())
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass
    return result
