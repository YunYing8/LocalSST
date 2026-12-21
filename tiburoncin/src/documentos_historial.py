"""CatÃƒÂ¡logo de archivos locales y archivado solicitado explÃƒÂ­citamente."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4

EXTENSIONES = {".pdf", ".docx", ".xlsx", ".doc", ".xls"}


def _desktop(escritorio):
    if escritorio is not None:
        return Path(escritorio)
    from src.asistente_documentos import escritorio_actual
    return escritorio_actual()


def _validar(path, base):
    if ".." in Path(path).parts or ".." in Path(base).parts:
        raise ValueError("La ruta contiene navegación fuera de la carpeta.")
    path, base = Path(path).absolute(), Path(base).absolute()
    if not path.is_relative_to(base):
        raise ValueError("El archivo queda fuera de las carpetas autorizadas.")
    for item in [path] + list(path.parents):
        if item.is_symlink() or (item.exists() and getattr(item.lstat(), "st_file_attributes", 0) & 0x400):
            raise ValueError("La ruta estÃƒÂ¡ redirigida.")
        if item == base:
            break
    return path


def _huella(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def listar_documentos(raiz, escritorio=None):
    root = Path(raiz)
    fuentes = [(root / "documentos_generados", "Generados"),
               (root / "archivo_historico", "HistÃƒÂ³rico"),
               (_desktop(escritorio) / "Documentos GrÃƒÂºas Mara", "Tiburoncin")]
    resultados = []
    vistos = set()
    for base, origen in fuentes:
        if not base.exists():
            continue
        try:
            _validar(base, base)
        except ValueError:
            continue
        for directory, dirs, files in os.walk(base, followlinks=False):
            carpeta = Path(directory)
            dirs[:] = [name for name in dirs if not name.startswith(".") and
                       not (carpeta / name).is_symlink() and
                       not (getattr((carpeta / name).lstat(), "st_file_attributes", 0) & 0x400)]
            manifest = {}
            try:
                metadata = _validar(carpeta / ".tiburoncin.json", base)
                if metadata.is_file():
                    manifest = json.loads(metadata.read_text(encoding="utf-8"))
                    if not isinstance(manifest, dict):
                        manifest = {}
                    if not isinstance(manifest.get("documentos", {}), dict):
                        manifest["documentos"] = {}
            except (OSError, ValueError):
                pass
            for name in files:
                path = carpeta / name
                if path.suffix.lower() not in EXTENSIONES:
                    continue
                try:
                    _validar(path, base)
                    key = os.path.normcase(str(path.absolute()))
                    if key in vistos:
                        continue
                    info = path.stat()
                    tipo = "Documento"
                    estado = "Preparado"
                    dni = ""
                    persona = ""
                    responsable = ""
                    match = re.search(r" - (\d{8})$", carpeta.name)
                    if match:
                        dni = match.group(1)
                        persona = carpeta.name[:match.start()]
                    lowered = name.lower()
                    for token, label in (("epp", "EPP"), ("risst", "RISST"), ("asistencia", "Asistencia"), ("capacitacion", "Asistencia")):
                        if token in lowered:
                            tipo = label
                            break
                    if manifest.get("propietario") == "tiburoncin-documentos" and manifest.get("dni") == dni:
                        for entry in manifest.get("documentos", {}).values():
                            if not isinstance(entry, dict) or not isinstance(entry.get("archivos", {}), dict):
                                continue
                            managed = entry.get("archivos", {}).get(name)
                            if managed:
                                signer = entry.get("responsable_entrega")
                                if isinstance(signer, dict):
                                    responsable = " ".join(str(signer.get(key) or "").strip()
                                                           for key in ("apellido", "nombre")).strip()
                                estado = ("Desactualizado" if managed.get("estado") == "desactualizado"
                                          else "Preparado")
                                if managed.get("sha256") != _huella(path):
                                    estado = "Editado manualmente"
                    if origen == "HistÃƒÂ³rico":
                        estado = "Archivado"
                    resultados.append(dict(ruta=path, tipo=tipo,
                        fecha=datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                        persona=persona, dni=dni, responsable=responsable, origen=origen, estado=estado))
                    vistos.add(key)
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
    return sorted(resultados, key=lambda item: item["fecha"], reverse=True)


def archivar_documentos(rutas, raiz, escritorio=None):
    """Archiva solo las selecciones confirmadas. No cambia registros de actividad."""
    root = Path(raiz).absolute()
    fuentes = [root / "documentos_generados",
               _desktop(escritorio).absolute() / "Documentos GrÃƒÂºas Mara"]
    destino = root / "archivo_historico"
    _validar(destino, root)
    seleccion = []
    for value in rutas:
        path = Path(value).absolute()
        base = next((base for base in fuentes if path.is_relative_to(base)), None)
        if base is None or path.suffix.lower() not in EXTENSIONES:
            raise ValueError("Selecciona ÃƒÂºnicamente documentos generados para archivar.")
        _validar(path, base)
        if not path.is_file() or any(part.startswith(".") for part in path.relative_to(base).parts):
            raise ValueError("El archivo seleccionado no puede archivarse.")
        if path not in seleccion:
            seleccion.append(path)
    publicados = []
    for source in seleccion:
        folder = destino / source.parent.name
        _validar(folder, root)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (source.stem + "_" + uuid4().hex + source.suffix)
        digest = _huella(source)
        try:
            with source.open("rb") as entrada, target.open("xb") as salida:
                shutil.copyfileobj(entrada, salida)
            if _huella(target) != digest or _huella(source) != digest:
                raise ValueError("El contenido cambiÃƒÂ³ durante el archivado. Se conserva el original.")
            _validar(source, next(base for base in fuentes if source.is_relative_to(base)))
            source.unlink()
            publicados.append(target)
        except Exception:
            # Cualquier copia completa o parcial se conserva para revisiÃƒÂ³n.
            raise
    return publicados
