"""
Procesador local de firmas mediante el motor de Firma IA.

Estructura esperada:
    data/firmas_originales/firma_XXXXXXXX.png   ← archivos de entrada
    data/firmas/firma_XXXXXXXX.png              ← archivos procesados
"""
from pathlib import Path

from PIL import Image

from src.config import (
    CARPETA_FIRMAS,
    CARPETA_FIRMAS_ORIG,
    FIRMA_ALTO_PX,
)

_EXTENSIONES = {'.png', '.jpg', '.jpeg', '.webp'}


def procesar_firma(ruta_entrada: Path, ruta_salida: Path) -> None:
    """Procesa una firma existente localmente, preservando el original."""
    from uuid import uuid4
    from src.firma_local import extraer_firma
    if ruta_salida.exists():
        raise FileExistsError("La firma procesada ya existe y se conserva.")
    with Image.open(ruta_entrada) as imagen:
        if imagen.width * imagen.height > 40_000_000:
            raise ValueError("La imagen es demasiado grande. Reduce su tamaño antes de procesarla.")
        resultado = extraer_firma(imagen)
    ancho = max(1, round(FIRMA_ALTO_PX * resultado.width / resultado.height))
    resultado = resultado.resize((ancho, FIRMA_ALTO_PX), Image.Resampling.LANCZOS)
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta_salida.with_name("." + uuid4().hex + ".png")
    try:
        resultado.save(temporal, format="PNG")
        # Enlace exclusivo: evita sobrescribir una firma creada concurrentemente.
        import os
        os.link(temporal, ruta_salida)
    finally:
        temporal.unlink(missing_ok=True)


def procesar_todas_firmas() -> dict:
    """
    Procesa las imágenes en CARPETA_FIRMAS_ORIG que aún no están procesadas.
    Retorna {"procesadas": int, "omitidas": int, "errores": list[str]}
    """
    if not CARPETA_FIRMAS_ORIG.exists():
        return {
            "procesadas": 0,
            "omitidas":   0,
            "errores":    [f"Carpeta no encontrada: {CARPETA_FIRMAS_ORIG}"],
        }

    CARPETA_FIRMAS.mkdir(parents=True, exist_ok=True)

    procesadas = 0
    omitidas   = 0
    errores: list[str] = []

    for archivo in sorted(CARPETA_FIRMAS_ORIG.iterdir()):
        if not archivo.is_file() or archivo.is_symlink() or archivo.suffix.lower() not in _EXTENSIONES:
            continue

        stem = archivo.stem
        if not stem.startswith('firma_'):
            stem = f'firma_{stem}'
        import re
        if not re.fullmatch(r'firma_[0-9]{8}', stem):
            errores.append(f"{archivo.name}: usa firma_DNI.png con ocho dígitos.")
            continue
        ruta_salida = CARPETA_FIRMAS / (stem + '.png')

        if ruta_salida.exists():
            omitidas += 1
            continue

        try:
            procesar_firma(archivo, ruta_salida)
            procesadas += 1
        except Exception as exc:
            errores.append(f"{archivo.name}: {exc}")

    return {"procesadas": procesadas, "omitidas": omitidas, "errores": errores}
