"""SincronizaciÃ³n de firmas desde una carpeta privada disponible localmente."""
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import threading
from uuid import uuid4
from datetime import datetime, timezone
from PIL import Image
from src import config

_LOCK = threading.Lock()
_NAME = re.compile(r"firma_[0-9]{8}\.png", re.IGNORECASE)


def _sin_redireccion(path):
    path = Path(path).absolute()
    for item in [path] + list(path.parents):
        if item.is_symlink() or (item.exists() and getattr(item.lstat(), "st_file_attributes", 0) & 0x400):
            raise ValueError("La ruta de firmas está redirigida.")
    return path


def _config_path():
    return _sin_redireccion(config.DATA_DIR / "firmas_compartidas.json")


def _json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def cargar_configuracion():
    path = _config_path()
    if not path.exists():
        return {"carpeta": "", "ultima_sync": "", "huellas": {}}
    if path.is_symlink():
        raise ValueError("La configuraciÃ³n de firmas estÃ¡ redirigida.")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("carpeta"), str):
        raise ValueError("La configuraciÃ³n de firmas no es vÃ¡lida.")
    return value


def configurar_carpeta(ruta):
    source = _sin_redireccion(Path(ruta).expanduser()).resolve(strict=True)
    target = config.CARPETA_FIRMAS.resolve()
    if not source.is_dir() or source == target or source in target.parents or target in source.parents:
        raise ValueError("Selecciona una carpeta compartida dedicada, distinta de las firmas locales.")
    with _LOCK:
        previous = cargar_configuracion()
        state = previous if previous.get("carpeta") == str(source) else {
            "carpeta": str(source), "ultima_sync": "", "huellas": {}}
        state["modo"]="carpeta"
        _json(_config_path(), state)
    return state


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _publicar_locales(source, target, known, result):
    for local in target.iterdir():
        if not _NAME.fullmatch(local.name) or not local.is_file():
            continue
        name = local.name.lower()
        remote = source / name
        temporary = None
        try:
            _sin_redireccion(local)
            _sin_redireccion(remote)
            if local.stat().st_size > 20_000_000:
                raise ValueError("La firma supera el tamaño permitido.")
            data = local.read_bytes()
            if len(data) > 20_000_000:
                raise ValueError("La firma supera el tamaño permitido.")
            with Image.open(BytesIO(data)) as image:
                if image.format != "PNG" or image.width * image.height > 40_000_000:
                    raise ValueError("La firma debe ser PNG válida.")
                image.verify()
            local_hash = hashlib.sha256(data).hexdigest()
            remote_hash = _digest(remote) if remote.is_file() else None
            if remote_hash == local_hash:
                known[name] = local_hash
                continue
            # Un archivo existente desconocido o modificado en ambos lados nunca se reemplaza.
            if remote.exists() and remote_hash != known.get(name):
                continue
            if remote_hash is not None and local_hash == known.get(name):
                continue  # La carpeta compartida tiene una versión nueva: descargar después.
            if remote_hash is not None:
                backup_dir = _sin_redireccion(config.DATA_DIR / "respaldos_firmas")
                backup_dir.mkdir(parents=True, exist_ok=True)
                backup = _sin_redireccion(backup_dir / (remote.stem + "_" + remote_hash + ".png"))
                if not backup.exists():
                    with backup.open("xb") as stream:
                        stream.write(remote.read_bytes())
                if _digest(backup) != remote_hash:
                    raise ValueError("El respaldo de la firma no coincide.")
            temporary = source / ("." + uuid4().hex + ".tmp")
            with temporary.open("xb") as stream:
                stream.write(data)
            _sin_redireccion(remote)
            if (_digest(remote) if remote.is_file() else None) != remote_hash or _digest(local) != local_hash:
                raise ValueError("La firma cambió durante la copia.")
            if remote_hash is None:
                # Crear sin reemplazar un archivo que apareció mientras se copiaba.
                with remote.open("xb") as stream:
                    stream.write(data)
            else:
                os.replace(temporary, remote)
            known[name] = local_hash
            result["publicadas"] += 1
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            result["errores"].append(name + ": " + str(error))
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def sincronizar_firmas():
    with _LOCK:
        state = cargar_configuracion()
        if state.get('modo')=='google':
            from src.google_drive_firmas import sincronizar
            result=sincronizar(state)
            state['google_ultima_sync']=result.get('ultima_sync','')
            state['google_ultimo_estado']='pendiente' if result.get('errores') or result.get('conflictos') else 'verificado'
            _json(_config_path(),state)
            return result
        source = Path(state.get("carpeta", ""))
        if not state.get("carpeta") or not source.is_dir():
            raise ValueError("Configura una carpeta de firmas compartidas disponible en esta PC.")
        source = _sin_redireccion(source).resolve(strict=True)
        target = _sin_redireccion(config.CARPETA_FIRMAS)
        resolved_target = target.resolve()
        if source == resolved_target or source in resolved_target.parents or resolved_target in source.parents:
            raise ValueError("La fuente compartida debe estar separada de las firmas locales.")
        if target.is_symlink() or (target.exists() and getattr(target.lstat(), "st_file_attributes", 0) & 0x400):
            raise ValueError("La carpeta local de firmas estÃ¡ redirigida.")
        target.mkdir(parents=True, exist_ok=True)
        result = {"publicadas": 0, "nuevas": 0, "actualizadas": 0, "omitidas": 0,
                  "conflictos": [], "errores": [], "ultima_sync": ""}
        known = dict(state.get("huellas", {}))
        entries = [p for p in source.iterdir() if p.is_file() and _NAME.fullmatch(p.name)]
        names = [p.name.lower() for p in entries]
        if len(set(names)) != len(names):
            raise ValueError("Hay firmas duplicadas para el mismo DNI en la carpeta compartida.")
        _publicar_locales(source, target, known, result)
        entries = [p for p in source.iterdir() if p.is_file() and _NAME.fullmatch(p.name)]
        for original in entries:
            name = original.name.lower()
            destination = target / name
            temporary = None
            try:
                if original.is_symlink() or destination.is_symlink():
                    raise ValueError("Archivo de firma redirigido.")
                if original.stat().st_size > 20_000_000:
                    raise ValueError("La firma supera el tamaÃ±o permitido.")
                data = original.read_bytes()
                with Image.open(BytesIO(data)) as image:
                    if image.format != "PNG" or image.width * image.height > 40_000_000:
                        raise ValueError("La firma debe ser PNG y tener un tamaÃ±o vÃ¡lido.")
                    image.verify()
                remote_hash = hashlib.sha256(data).hexdigest()
                local_hash = _digest(destination) if destination.is_file() else None
                if local_hash == remote_hash:
                    known[name] = remote_hash
                    result["omitidas"] += 1
                    continue
                if destination.exists() and (not destination.is_file() or local_hash != known.get(name)):
                    result["conflictos"].append(name + ": existen cambios locales; se conserva la firma local.")
                    continue
                if local_hash is not None:
                    backup_dir = _sin_redireccion(config.DATA_DIR / "respaldos_firmas")
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    backup = _sin_redireccion(backup_dir / (destination.stem + "_" + local_hash + ".png"))
                    if not backup.exists():
                        backup.write_bytes(destination.read_bytes())
                    if _digest(backup) != local_hash or _digest(destination) != local_hash:
                        raise ValueError("La firma cambiÃ³ durante la sincronizaciÃ³n.")
                temporary = target / ("." + uuid4().hex + ".tmp")
                temporary.write_bytes(data)
                # Verificar el destino nuevamente antes de publicar el resultado.
                actual_hash = _digest(destination) if destination.is_file() else None
                if actual_hash != local_hash:
                    raise ValueError("La firma local cambiÃ³ durante la sincronizaciÃ³n.")
                os.replace(temporary, destination)
                known[name] = remote_hash
                result["actualizadas" if local_hash is not None else "nuevas"] += 1
            except (OSError, ValueError, Image.DecompressionBombError) as error:
                result["errores"].append(name + ": " + str(error))
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        if not result["conflictos"] and not result["errores"]:
            state["ultima_sync"] = datetime.now(timezone.utc).isoformat()
        state["huellas"] = known
        _json(_config_path(), state)
        result["ultima_sync"] = state.get("ultima_sync", "")
        return result


def detectar_carpeta_compartida(raices=None):
    """Busca solo la carpeta dedicada; nunca elige entre dos cuentas coincidentes."""
    if raices is None:
        raices = [Path(p) for p in os.listdrives()] if hasattr(os, 'listdrives') else []
        raices += [Path.home() / 'Google Drive']
    encontradas = []
    for raiz in raices:
        for unidad in ('Mi unidad', 'My Drive', ''):
            ruta = Path(raiz) / unidad / 'Mara Control - Firmas'
            try:
                if ruta.is_dir():
                    ruta = _sin_redireccion(ruta).resolve()
                    if ruta not in encontradas:
                        encontradas.append(ruta)
            except OSError:
                continue
    return encontradas[0] if len(encontradas) == 1 else None


def hay_conexion():
    state=cargar_configuracion()
    if state.get('modo')=='google':
        from src.google_drive_auth import estado
        return bool(state.get('google_folder_id') and estado().get('conectado'))
    return bool(state.get('carpeta'))


def registrar_cuenta_google(cuenta):
    with _LOCK:
        state=cargar_configuracion()
        if state.get('google_account_id')!=cuenta['id']:
            state.pop('google_folder_id',None);state.pop('google_folder_name',None)
            state.pop('google_ultima_sync',None);state.pop('google_ultimo_estado',None)
        state.update(modo='google',google_account_id=cuenta['id'],google_email=cuenta['email'])
        _json(_config_path(),state)
    return state


def configurar_google(carpeta):
    from src.google_drive_firmas import Api
    api=Api()
    try:
        cuenta=api.account();folder=api.folder(carpeta)
    finally:api.close()
    with _LOCK:
        state=cargar_configuracion()
        if state.get('google_account_id')!=cuenta['id'] or state.get('google_folder_id')!=folder['id']:
            state.pop('google_ultima_sync',None);state.pop('google_ultimo_estado',None)
        state.update(modo='google',google_account_id=cuenta['id'],google_email=cuenta['email'],
                     google_folder_id=folder['id'],google_folder_name=folder['name'])
        _json(_config_path(),state)
    return state


def desconectar_google():
    from src.google_drive_auth import desconectar
    with _LOCK:
        desconectar();state=cargar_configuracion()
        # No cambiar de proveedor automáticamente: evita publicar en la carpeta anterior.
        state.update(modo='google',google_account_id='',google_email='',google_folder_id='',google_folder_name='')
        _json(_config_path(),state)
