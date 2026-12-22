"""Cuenta Google por usuario Windows. Cliente de escritorio y tokens DPAPI."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit
from uuid import uuid4
from src import config

SCOPES=['https://www.googleapis.com/auth/drive']
TOKEN_URI='https://oauth2.googleapis.com/token'
_LOCK=threading.RLock()

class ErrorGoogle(ValueError):pass

def seguro(path):
    path=Path(path).absolute()
    for item in (path,*path.parents):
        if item.is_symlink() or (item.exists() and getattr(item.lstat(),'st_file_attributes',0)&0x400):
            raise ErrorGoogle('La carpeta de conexión está redirigida.')
    return path

_NO_CONTROL=object()

def atomico(path,data,anterior=_NO_CONTROL):
    path=seguro(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.google_'+uuid4().hex+'.tmp')
    try:
        with temporary.open('xb') as stream:stream.write(data)
        seguro(path)
        if anterior is not _NO_CONTROL and (path.read_bytes() if path.exists() else None)!=anterior:
            raise ErrorGoogle('El archivo local cambió durante la copia; se conserva sin reemplazar.')
        os.replace(temporary,path)
    finally:temporary.unlink(missing_ok=True)

def ruta_cliente():return seguro(config.DATA_DIR/'google_drive_cliente.json')
def ruta_token():return seguro(config.DATA_DIR/'google_drive'/'sesion.dpapi')
def ruta_cuenta():return seguro(config.DATA_DIR/'google_drive'/'cuenta.json')

def _dpapi(raw,descifrar=False):
    if os.name!='nt':raise ErrorGoogle('La protección de cuenta requiere Windows.')
    class Blob(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]
    buffer=ctypes.create_string_buffer(raw)
    entrada=Blob(len(raw),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)));salida=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True);kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    fn=crypt.CryptUnprotectData if descifrar else crypt.CryptProtectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wintypes.BOOL;kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    if not fn(ctypes.byref(entrada),None,None,None,None,1,ctypes.byref(salida)):
        raise ErrorGoogle('No se pudo abrir esta sesión de Google. Inicia sesión en esta PC.')
    try:return ctypes.string_at(salida.data,salida.size)
    finally:kernel.LocalFree(salida.data)

def validar_cliente(data):
    try:
        c=data['installed']
        if not re.fullmatch(r'[A-Za-z0-9_-]+\.apps\.googleusercontent\.com',c['client_id']):raise ValueError()
        if not isinstance(c['client_secret'],str) or not 1<=len(c['client_secret'])<=512:raise ValueError()
        if c['auth_uri'] not in ('https://accounts.google.com/o/oauth2/auth','https://accounts.google.com/o/oauth2/v2/auth'):raise ValueError()
        if c['token_uri']!=TOKEN_URI:raise ValueError()
        redirects=c.get('redirect_uris',[])
        if not redirects:raise ValueError()
        for uri in redirects:
            parts=urlsplit(uri)
            if parts.scheme!='http' or parts.hostname not in ('localhost','127.0.0.1','::1') or parts.username or parts.password or parts.query or parts.fragment:raise ValueError()
        return {'installed':{k:c[k] for k in ('client_id','client_secret','auth_uri','token_uri','redirect_uris')}}
    except (KeyError,TypeError,ValueError):
        raise ErrorGoogle('Selecciona el JSON OAuth de tipo Aplicación de escritorio emitido por Google.') from None

def cliente():
    try:return validar_cliente(json.loads(ruta_cliente().read_text(encoding='utf-8-sig')))
    except OSError:raise ErrorGoogle('Falta importar la configuración OAuth de escritorio de Mara Control.') from None

def importar_cliente(path):
    path=Path(path)
    if path.stat().st_size>65536:raise ErrorGoogle('El archivo de configuración es demasiado grande.')
    try:data=validar_cliente(json.loads(path.read_text(encoding='utf-8-sig')))
    except (ValueError,OSError):raise ErrorGoogle('El archivo no es un cliente OAuth de escritorio válido.') from None
    with _LOCK:
        if ruta_token().exists() and cliente()['installed']['client_id']!=data['installed']['client_id']:
            raise ErrorGoogle('Desconecta la cuenta de esta PC antes de cambiar el cliente OAuth.')
        atomico(ruta_cliente(),json.dumps(data).encode('utf-8'))
    return True

def componentes_disponibles():
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.oauth2.credentials import Credentials
        return True
    except ImportError:return False

def estado():
    result={'cliente_configurado':ruta_cliente().is_file(),'componentes':componentes_disponibles(),'conectado':False,'email':'','id':''}
    if ruta_token().is_file() and ruta_cuenta().is_file():
        try:
            data=json.loads(ruta_cuenta().read_text(encoding='utf-8'))
            result.update(conectado=True,email=data.get('email',''),id=data.get('id',''))
        except (OSError,ValueError):pass
    return result

def guardar_credenciales(credentials):
    if not credentials.has_scopes(SCOPES):raise ErrorGoogle('Google no concedió el acceso de Drive necesario.')
    with _LOCK:atomico(ruta_token(),_dpapi(credentials.to_json().encode('utf-8')))

def cargar_credenciales():
    if not componentes_disponibles():raise ErrorGoogle('Esta instalación necesita el componente Google del instalador actualizado.')
    from google.oauth2.credentials import Credentials
    try:
        with _LOCK:
            if ruta_token().stat().st_size>1_000_000:raise ValueError()
            data=json.loads(_dpapi(ruta_token().read_bytes(),True))
            c=cliente()['installed']
            if data.get('token_uri')!=TOKEN_URI or data.get('client_id')!=c['client_id']:raise ValueError()
            if not set(SCOPES).issubset(set(data.get('scopes',[]))):raise ValueError()
            credentials=Credentials.from_authorized_user_info(data)
            if not credentials.has_scopes(SCOPES):raise ValueError()
            return credentials
    except (OSError,ValueError,KeyError):raise ErrorGoogle('Inicia sesión con Google en esta PC para conectar las firmas.') from None

def _cuenta(session):
    response=session.get('https://www.googleapis.com/drive/v3/about',params={'fields':'user(emailAddress,displayName,permissionId)'},timeout=(10,30),allow_redirects=False)
    if response.status_code!=200:raise ErrorGoogle('No se pudo comprobar la cuenta. Revisa Google Drive API y la autorización.')
    user=response.json().get('user',{})
    if not user.get('permissionId') or not user.get('emailAddress'):raise ErrorGoogle('Google no devolvió una cuenta identificable.')
    return {'id':user['permissionId'],'email':user['emailAddress'],'nombre':user.get('displayName','')}

def conectar():
    if not componentes_disponibles():raise ErrorGoogle('Instala el paquete actualizado con el componente Google.')
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import AuthorizedSession
    flow=InstalledAppFlow.from_client_config(cliente(),scopes=SCOPES,autogenerate_code_verifier=True)
    original_request=flow.oauth2session.request
    def request(*args,**kwargs):
        kwargs.setdefault('timeout',(10,45));return original_request(*args,**kwargs)
    flow.oauth2session.request=request
    try:
        credentials=flow.run_local_server(host='127.0.0.1',bind_addr='127.0.0.1',port=0,open_browser=True,
            timeout_seconds=180,authorization_prompt_message='',success_message='Autorización recibida. Puedes volver a Mara Control.',
            access_type='offline',prompt='consent select_account')
        if not credentials.has_scopes(SCOPES):raise ErrorGoogle('No se concedió el acceso necesario a Drive.')
        with AuthorizedSession(credentials) as session:account=_cuenta(session)
        guardar_credenciales(credentials)
        atomico(ruta_cuenta(),json.dumps(account).encode('utf-8'))
        return account
    except ErrorGoogle:raise
    except Exception:raise ErrorGoogle('No se completó la autorización. Revisa el aviso de Google o vuelve a iniciar sesión.') from None

def desconectar():
    # Cierra solo esta PC: no revoca la sesión de otras instalaciones ni borra firmas.
    with _LOCK:
        ruta_token().unlink(missing_ok=True);ruta_cuenta().unlink(missing_ok=True)

class Sesion:
    def __init__(self):
        self.credentials=cargar_credenciales()
        from google.auth.transport.requests import AuthorizedSession
        self.http=AuthorizedSession(self.credentials)
    def request(self,method,url,**kwargs):
        if not url.startswith(('https://www.googleapis.com/drive/v3/','https://www.googleapis.com/upload/drive/v3/')):
            raise ErrorGoogle('Destino de Drive no permitido.')
        kwargs['allow_redirects']=False;kwargs.setdefault('timeout',(10,45))
        previous=self.credentials.token
        try:return self.http.request(method,url,**kwargs)
        except Exception as error:
            from google.auth.exceptions import RefreshError
            if isinstance(error,RefreshError):raise ErrorGoogle('La sesión de Google caducó o fue retirada. Inicia sesión nuevamente; tus firmas locales se conservan.') from None
            raise ErrorGoogle('No hay conexión con Google. Las firmas locales se conservan.') from None
        finally:
            if self.credentials.token and self.credentials.token!=previous:guardar_credenciales(self.credentials)
    def cuenta(self):
        previous=self.credentials.token
        try:return _cuenta(self.http)
        except ErrorGoogle:raise
        except Exception:raise ErrorGoogle('No se pudo verificar la cuenta. Revisa la conexión o inicia sesión nuevamente.') from None
        finally:
            if self.credentials.token and self.credentials.token!=previous:guardar_credenciales(self.credentials)
    def close(self):self.http.close()
