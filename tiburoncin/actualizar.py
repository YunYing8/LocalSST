"""Actualizador de código Tiburoncin. No instala dependencias ni modifica datos."""
import argparse
import ast
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import time
import tempfile
from urllib.request import Request, urlopen
from uuid import uuid4

REPO = "YunYing8/LocalSST"
RAMA = "codex/tiburoncin-actualizaciones"
RAIZ = Path(__file__).resolve().parent


class AplicacionAbierta(RuntimeError):
    """La instalación ya está abierta o en actualización."""



def permitido(name):
    if not isinstance(name, str) or name.casefold() == "src/config.py":
        return False
    path = PurePosixPath(name)
    if not isinstance(name, str) or "\\" in name or path.is_absolute() or ".." in path.parts:
        return False
    if str(path) != name or any(
            ":" in part or part.endswith((".", " ")) or
            part.split(".", 1)[0].upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
                                                   "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"}
            for part in path.parts):
        return False
    if name in {"iniciar.py", "iniciar.pyw", "Iniciar.bat", "Actualizar.bat",
                "actualizar.py", "requirements.txt"}:
        return True
    return (len(path.parts) >= 2 and path.parts[0] in ("src", "assets")
            and all(not part.startswith(".") for part in path.parts)
            and path.suffix.lower() in ((".py",) if path.parts[0] == "src" else (".ico", ".png", ".jpg", ".svg")))


def descargar(url):
    prefixes = ("https://api.github.com/repos/" + REPO + "/",
                "https://raw.githubusercontent.com/" + REPO + "/")
    if not url.startswith(prefixes):
        raise ValueError("Origen de actualización no autorizado.")
    request = Request(url, headers={"User-Agent": "Tiburoncin-Actualizador", "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=30) as response:
        if not response.geturl().startswith(prefixes):
            raise ValueError("Redirección de actualización no autorizada.")
        content = response.read(25000001)
    if len(content) > 25000000:
        raise ValueError("Archivo de actualización demasiado grande.")
    return content


def _seguro(root, name):
    target = root / name
    for item in [target] + list(target.parents):
        if item == root.parent:
            break
        if item.is_symlink() or (item.exists() and getattr(item.lstat(), "st_file_attributes", 0) & 0x400):
            raise ValueError("Ruta redirigida en actualización.")
    return target


@contextmanager
def bloqueo(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & 0x400):
        raise ValueError("Bloqueo redirigido.")
    with path.open("a+b") as stream:
        if stream.seek(0, 2) == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise AplicacionAbierta("Mara Control ya está abierto o se está actualizando.") from None
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def adquirir_bloqueo_app(raiz=None):
    return bloqueo(Path(raiz or RAIZ) / ".tiburoncin-app.lock")


def comprobar_actualizacion(raiz=None):
    root = Path(raiz or RAIZ)
    from urllib.parse import quote
    metadata = json.loads(descargar("https://api.github.com/repos/" + REPO + "/commits/" + quote(RAMA, safe="")))
    commit = metadata.get("sha", "")
    if not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("Commit de actualización inválido.")
    manifest = json.loads(descargar("https://raw.githubusercontent.com/" + REPO + "/" + commit + "/tiburoncin/actualizacion.json"))
    files = manifest.get("files")
    version = manifest.get("version")
    if not isinstance(version, str) or not version or not isinstance(files, dict) or not files or len(files) > 500:
        raise ValueError("Manifiesto de actualización inválido.")
    if len({name.casefold() for name in files}) != len(files):
        raise ValueError("El manifiesto contiene rutas equivalentes duplicadas.")
    for name, digest in files.items():
        if not permitido(name) or not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Archivo no autorizado en el manifiesto.")
    current = _seguro(root, ".actualizacion/version.json")
    installed = json.loads(current.read_text(encoding="utf-8")) if current.exists() else {}
    return {"version": version, "commit": commit, "archivos": files,
            "cambio": installed.get("commit") != commit,
            "version_actual": installed.get("version", "Sin versión registrada"),
            "version_remota": version, "disponible": installed.get("commit") != commit}


def _json(path, value):
    _seguro(path.parent, path.name)
    temporary = _seguro(path.parent, path.with_suffix(".tmp").name)
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _recuperar(root, control):
    journal = _seguro(control, "pendiente.json")
    if not journal.exists():
        return
    state = json.loads(journal.read_text(encoding="utf-8"))
    token = state["id"]
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("Registro de recuperación inválido.")
    version_file = _seguro(control, "version.json")
    current_version = json.loads(version_file.read_text(encoding="utf-8")) if version_file.exists() else {}
    if current_version.get("transaccion") == token:
        journal.unlink()
        return
    backup = _seguro(control, "respaldo_" + token)
    for name, existed in state["files"].items():
        if not permitido(name):
            raise ValueError("Registro de recuperación no autorizado.")
        target = _seguro(root, name)
        if existed:
            original = _seguro(backup, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, target)
        elif target.exists():
            target.unlink()
        temporary = _seguro(root, name + ".actualizacion-" + token)
        if temporary.exists():
            temporary.unlink()
    journal.unlink()


def actualizar(raiz=None, commit_esperado=None):
    if sys.version_info < (3, 11):
        raise RuntimeError("La actualización requiere Python 3.11 o posterior.")
    root = Path(raiz or RAIZ).resolve()
    control = _seguro(root, ".actualizacion")
    control.mkdir(exist_ok=True)
    with bloqueo(root / ".tiburoncin-app.lock"), bloqueo(control / "actualizador.lock"):
        _recuperar(root, control)
        release = comprobar_actualizacion(root)
        if commit_esperado and release["commit"] != commit_esperado:
            raise ValueError("La versión remota cambió. Comprueba nuevamente la actualización.")
        if not release["cambio"]:
            return release
        with tempfile.TemporaryDirectory(prefix="tiburoncin_actualizar_") as temp:
            stage = Path(temp)
            for name, digest in release["archivos"].items():
                data = descargar("https://raw.githubusercontent.com/" + REPO + "/" + release["commit"] + "/tiburoncin/" + name)
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError("La verificación de los archivos descargados falló.")
                if name.endswith((".py", ".pyw")):
                    ast.parse(data, filename=name)
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            if (stage / "requirements.txt").exists():
                _verificar_dependencias(stage / "requirements.txt")
            token = uuid4().hex
            backup = control / ("respaldo_" + token)
            backup.mkdir()
            state = {"id": token, "files": {}}
            for name in release["archivos"]:
                target = _seguro(root, name)
                if target.exists() and not target.is_file():
                    raise ValueError("Un destino de código está ocupado por una carpeta.")
                state["files"][name] = target.exists()
                if target.exists():
                    saved = backup / name
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(target, saved)
            _json(control / "pendiente.json", state)
            try:
                for name in release["archivos"]:
                    target = _seguro(root, name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temporary = _seguro(root, str(target.relative_to(root)).replace("\\", "/") + ".actualizacion-" + token)
                    if temporary.exists():
                        raise ValueError("Archivo temporal de actualización ya existe.")
                    shutil.copyfile(stage / name, temporary)
                    os.replace(temporary, target)
                _json(control / "version.json", {"version": release["version"], "commit": release["commit"], "transaccion": token})
            except BaseException:
                _recuperar(root, control)
                raise
            (control / "pendiente.json").unlink()
        return release


def _verificar_dependencias(requirements):
    """Valida las restricciones numéricas utilizadas por requirements.txt sin instalar paquetes."""
    from importlib.metadata import PackageNotFoundError, version
    def numbers(value):
        if not re.fullmatch(r"\d+(?:\.\d+)*", value):
            raise ValueError()
        return tuple(int(x) for x in value.split("."))
    for line in requirements.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)(.*)", line)
            if not match:
                raise ValueError()
            installed = numbers(version(match.group(1)))
            constraints = match.group(2).strip()
            for item in constraints.split(",") if constraints else []:
                spec = re.fullmatch(r"(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+)*)", item.strip())
                if not spec:
                    raise ValueError()
                expected = numbers(spec.group(2))
                size = max(len(installed), len(expected))
                left = installed + (0,) * (size - len(installed))
                right = expected + (0,) * (size - len(expected))
                valid = {">=": left >= right, "<=": left <= right, "==": left == right,
                         "!=": left != right, ">": left > right, "<": left < right}[spec.group(1)]
                if not valid:
                    raise ValueError()
        except (ValueError, PackageNotFoundError):
            raise RuntimeError("Los requisitos no son compatibles o requieren revisión. Ejecuta Preparar.bat con la versión nueva antes de actualizar.") from None


def _esperar_pid(pid):
    if pid <= 0:
        raise ValueError("Proceso de aplicación inválido.")
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            if ctypes.get_last_error() == 87:
                return
            raise RuntimeError("No se pudo comprobar el cierre de la aplicación.")
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        try:
            if kernel.WaitForSingleObject(handle, 120000) != 0:
                raise RuntimeError("La aplicación sigue abierta. Ciérrala antes de actualizar.")
        finally:
            kernel.CloseHandle(handle)
    else:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.2)
        raise RuntimeError("La aplicación sigue abierta.")


def _aviso(message, error=False):
    import tkinter as tk
    from tkinter import messagebox
    window = tk.Tk()
    window.withdraw()
    try:
        (messagebox.showerror if error else messagebox.showinfo)("Actualizar Mara Control", message, parent=window)
    finally:
        window.destroy()


def main():
    parser = argparse.ArgumentParser(description="Actualizar código de Mara Control conservando datos.")
    parser.add_argument("--comprobar", action="store_true")
    parser.add_argument("--wait-pid", type=int)
    parser.add_argument("--commit")
    parser.add_argument("--gui", action="store_true")
    args = parser.parse_args()
    try:
        if args.wait_pid:
            _esperar_pid(args.wait_pid)
        result = comprobar_actualizacion() if args.comprobar else actualizar(commit_esperado=args.commit)
        if args.gui:
            _aviso("Actualización completada. Puedes abrir Mara Control nuevamente.")
        print("Versión " + result["version"] + (" disponible." if args.comprobar and result["cambio"] else " comprobada."))
        return 0
    except Exception as error:
        if args.gui:
            _aviso("No se pudo actualizar. " + str(error), error=True)
        print("No se pudo completar la actualización. Revisa la conexión, cierra Mara Control y vuelve a intentar. Los respaldos de código se conservan.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
