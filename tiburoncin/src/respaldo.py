"""Snapshots sin borrado automático. SQLite se copia con su API de backup.

La estrategia de incluir BD y documentos toma como referencia backup.py de SGSST;
no se usa copia directa del archivo SQLite activo (puede estar en modo WAL).
"""
from pathlib import Path
import json
import shutil
import sqlite3
from contextlib import closing
from src.archivos import nombre_unico, sha256_archivo

CARPETAS = ('data', 'documentos_generados', 'assets')


def crear_respaldo(raiz, destino=None):
    raiz = Path(raiz).resolve()
    base = Path(destino).resolve() if destino else raiz / 'respaldos' / 'datos'
    for nombre in CARPETAS:
        if base.is_relative_to(raiz / nombre):
            raise ValueError('El respaldo debe estar fuera de las carpetas de datos.')
    salida = base / nombre_unico('respaldo', '')
    salida.mkdir(parents=True, exist_ok=False)
    try:
        for nombre in CARPETAS:
            carpeta = raiz / nombre
            if not carpeta.exists():
                continue
            for p in carpeta.rglob('*'):
                if not p.is_file() or p.is_symlink():
                    continue
                rel = p.relative_to(raiz)
                if nombre == 'data' and p.name in ('sgsst.db', 'sgsst.db-wal', 'sgsst.db-shm'):
                    continue
                dst = salida / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
        db = raiz / 'data' / 'sgsst.db'
        if db.exists():
            dst = salida / 'data' / 'sgsst.db'
            dst.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as origen:
                with closing(sqlite3.connect(dst)) as copia:
                    origen.backup(copia)
                    if copia.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise RuntimeError('La copia de la base no pasó la verificación.')
        manifiesto = {str(p.relative_to(salida)): sha256_archivo(p) for p in salida.rglob('*') if p.is_file()}
        (salida / 'manifest.json').write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        # Conservar copia incompleta para diagnóstico, sin presentarla como respaldo válido.
        (salida / 'INCOMPLETO.txt').write_text('Respaldo interrumpido. No restaurar.', encoding='utf-8')
        raise
    return salida


def verificar_respaldo(ruta):
    ruta = Path(ruta).resolve()
    if (ruta / 'INCOMPLETO.txt').exists():
        raise ValueError('El respaldo está incompleto.')
    manifiesto = json.loads((ruta / 'manifest.json').read_text(encoding='utf-8'))
    for nombre, digest in manifiesto.items():
        archivo = (ruta / nombre).resolve()
        if not archivo.is_relative_to(ruta) or not archivo.is_file() or sha256_archivo(archivo) != digest:
            raise ValueError('El respaldo contiene archivos ausentes o alterados.')
    return manifiesto


def restaurar_copia(ruta, destino):
    """Restaura únicamente a una carpeta nueva; nunca reemplaza datos activos."""
    ruta, destino = Path(ruta).resolve(), Path(destino).resolve()
    archivos = verificar_respaldo(ruta)
    if destino.exists():
        raise FileExistsError('La carpeta destino debe ser nueva para proteger los datos actuales.')
    destino.mkdir(parents=True)
    for nombre in archivos:
        dst = destino / nombre
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ruta / nombre, dst)
    return destino
