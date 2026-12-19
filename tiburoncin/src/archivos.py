"""Integridad local basada en app/file_utils.py de YunYing8/SGSST.

Referencia: blob e0844d5774f79d0813665c6820b81551a65add29.
Comprueba estructura ZIP de Office además de su extensión.
"""
from pathlib import Path
from uuid import uuid4
from datetime import datetime
import hashlib
import zipfile


def sha256_archivo(ruta):
    digest = hashlib.sha256()
    with Path(ruta).open('rb') as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(bloque)
    return digest.hexdigest()


def validar_office(ruta, tipo):
    ruta = Path(ruta)
    if not ruta.is_file():
        raise FileNotFoundError(f'No se encuentra la plantilla: {ruta.name}')
    miembro = {'docx': 'word/document.xml', 'xlsx': 'xl/workbook.xml'}[tipo]
    try:
        with zipfile.ZipFile(ruta) as z:
            if miembro not in z.namelist() or '[Content_Types].xml' not in z.namelist():
                raise ValueError(f'{ruta.name} no contiene un documento {tipo.upper()} válido.')
    except zipfile.BadZipFile as exc:
        raise ValueError(f'Plantilla dañada: {ruta.name}') from exc


def nombre_unico(prefijo, extension):
    return f'{prefijo}_{datetime.now():%Y%m%d_%H%M%S_%f}_{uuid4().hex[:8]}{extension}'
