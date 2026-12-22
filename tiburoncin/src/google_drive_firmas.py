"""Drive directo: solo firmas PNG por DNI dentro de una carpeta elegida."""
from collections import Counter
from datetime import datetime,timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4
from PIL import Image
from src import config
from src.google_drive_auth import ErrorGoogle,seguro,atomico,Sesion

FOLDER='application/vnd.google-apps.folder'
NAME=re.compile(r'firma_[0-9]{8}\.png',re.I)
VERSION=re.compile(r'firma_([0-9]{8})__mara_([0-9a-f]{64})\.png',re.I)
ID=re.compile(r'[A-Za-z0-9_-]{8,200}')
MAX_SIZE=20_000_000
FIELDS='id,name,mimeType,parents,size,sha256Checksum,version,trashed,properties,capabilities(canEdit,canDownload)'

def identificar_carpeta(value):
    value=str(value).strip()
    if value.startswith('https://'):
        parts=urlsplit(value)
        if parts.hostname!='drive.google.com' or parts.username or parts.password:raise ErrorGoogle('Pega el enlace de una carpeta de Google Drive.')
        match=re.search(r'/folders/([A-Za-z0-9_-]+)',parts.path)
        if not match:raise ErrorGoogle('El enlace debe corresponder a una carpeta de Drive.')
        value=match.group(1)
    if not ID.fullmatch(value):raise ErrorGoogle('El identificador de carpeta no es válido.')
    return value

def png(data):
    if len(data)>MAX_SIZE:raise ErrorGoogle('La firma supera 20 MB.')
    try:
        with Image.open(BytesIO(data)) as im:
            if im.format!='PNG' or im.width*im.height>40_000_000:raise ValueError()
            im.verify()
    except (OSError,ValueError,Image.DecompressionBombError):raise ErrorGoogle('La firma no es un PNG válido.') from None
    return hashlib.sha256(data).hexdigest()

class Api:
    def __init__(self,session=None):self.session=session or Sesion()
    def close(self):self.session.close()
    def request(self,method,path,upload=False,**kwargs):
        if method not in ('GET','POST'):raise ErrorGoogle('Operación no permitida por el sincronizador de firmas.')
        base='https://www.googleapis.com/upload/drive/v3/' if upload else 'https://www.googleapis.com/drive/v3/'
        response=self.session.request(method,base+path,**kwargs)
        code=response.status_code
        if code in (200,201,204,409):return response
        response.close()
        if code==404:raise FileNotFoundError('Google no encuentra el archivo o la carpeta autorizada.')
        if code==412:raise ErrorGoogle('La firma cambió en Google mientras se sincronizaba. Se conserva la copia local.')
        if code in (401,403):raise ErrorGoogle('Google rechazó el acceso. Revisa la cuenta, Drive API y los permisos de la carpeta.')
        if code==429:raise ErrorGoogle('Google ha limitado temporalmente las consultas. Reintenta más tarde.')
        raise ErrorGoogle('Google no completó la operación. No se eliminó ninguna firma.')
    def account(self):return self.session.cuenta()
    def folder(self,folder):
        folder=identificar_carpeta(folder)
        response=self.request('GET','files/'+folder,params={'fields':'id,name,mimeType,trashed,capabilities(canAddChildren,canListChildren),shortcutDetails','supportsAllDrives':'true'})
        data=response.json();response.close()
        if data.get('mimeType')=='application/vnd.google-apps.shortcut':
            detail=data.get('shortcutDetails',{})
            if detail.get('targetMimeType')!=FOLDER:raise ErrorGoogle('El acceso directo no apunta a una carpeta.')
            return self.folder(detail.get('targetId',''))
        if data.get('mimeType')!=FOLDER or data.get('trashed') or not data.get('id'):
            raise ErrorGoogle('Selecciona una carpeta disponible en Drive.')
        return data
    def folders(self):
        result=[];page=None
        for _ in range(20):
            params={'q':"trashed=false and (mimeType='application/vnd.google-apps.folder' or mimeType='application/vnd.google-apps.shortcut') and name contains 'Mara'",'fields':'nextPageToken,files(id,name,mimeType,shortcutDetails)','pageSize':100,'supportsAllDrives':'true','includeItemsFromAllDrives':'true'}
            if page:params['pageToken']=page
            r=self.request('GET','files',params=params);data=r.json();r.close()
            result.extend(x for x in data.get('files',[]) if x.get('mimeType')==FOLDER or x.get('shortcutDetails',{}).get('targetMimeType')==FOLDER)
            page=data.get('nextPageToken')
            if not page:return result
        raise ErrorGoogle('Hay demasiadas carpetas coincidentes. Pega el enlace exacto.')
    def files(self,folder):
        folder=identificar_carpeta(folder);result=[];page=None
        for _ in range(10):
            params={'q':"'"+folder+"' in parents and trashed=false",'fields':'nextPageToken,files('+FIELDS+')','pageSize':500,'supportsAllDrives':'true','includeItemsFromAllDrives':'true'}
            if page:params['pageToken']=page
            r=self.request('GET','files',params=params);data=r.json();r.close();result.extend(data.get('files',[]))
            page=data.get('nextPageToken')
            if not page:return result
        raise ErrorGoogle('La carpeta supera el límite de esta sincronización. Elige una carpeta dedicada a firmas.')
    def metadata(self,file_id):
        file_id=identificar_carpeta(file_id)
        r=self.request('GET','files/'+file_id,params={'fields':FIELDS,'supportsAllDrives':'true'})
        data,etag=r.json(),r.headers.get('ETag','');r.close();return data,etag
    @staticmethod
    def comprobar(meta,folder,name):
        identificar_carpeta(meta.get('id',''))
        actual=str(meta.get('name','')).lower()
        version=VERSION.fullmatch(actual)
        valid=actual==name.lower()
        if version:
            properties=meta.get('properties',{})
            parent=properties.get('padre_sha256')
            if parent=='base':parent=''
            valid=('firma_'+version[1]+'.png'==name.lower() and properties.get('mara_control')=='firmas-v1' and isinstance(parent,str) and (not parent or re.fullmatch('[a-f0-9]{64}',parent)))
        if not valid or meta.get('trashed') or meta.get('mimeType')!='image/png' or folder not in meta.get('parents',[]):
            raise ErrorGoogle('La firma ya no pertenece a la carpeta o identidad elegida.')
        try: size=int(meta.get('size',MAX_SIZE+1))
        except (TypeError,ValueError):raise ErrorGoogle('Google no indicó un tamaño válido para la firma.') from None
        if size>MAX_SIZE:raise ErrorGoogle('La firma de Drive supera 20 MB.')
        if not meta.get('version'):raise ErrorGoogle('No se pudo comprobar la versión de la firma en Drive.')
    def read(self,meta,folder,name):
        before,etag=self.metadata(meta['id']);self.comprobar(before,folder,name)
        r=self.request('GET','files/'+before['id'],params={'alt':'media','supportsAllDrives':'true'},stream=True)
        try:
            data=bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data)>MAX_SIZE:raise ErrorGoogle('La firma supera 20 MB.')
        finally:r.close()
        digest=png(data)
        version_name=VERSION.fullmatch(before.get('name','').lower())
        if version_name and version_name[2]!=digest:raise ErrorGoogle('La versión de firma no coincide con su contenido.')
        after,_=self.metadata(before['id']);self.comprobar(after,folder,name)
        if after['version']!=before['version'] or (before.get('sha256Checksum') and before['sha256Checksum']!=digest):
            raise ErrorGoogle('La firma cambió durante la descarga. Reintenta sin sobrescribir la copia local.')
        return bytes(data),after,etag
    def generate_id(self):
        r=self.request('GET','files/generateIds',params={'count':1,'space':'drive','type':'files'})
        data=r.json();r.close();return identificar_carpeta(data['ids'][0])
    def create(self,file_id,folder,name,data,parent_hash=None):
        identificar_carpeta(file_id);identificar_carpeta(folder)
        if not NAME.fullmatch(name):raise ErrorGoogle('Nombre de firma no válido.')
        digest=png(data)
        metadata={'id':file_id,'name':name,'parents':[folder],'mimeType':'image/png'}
        if parent_hash is not None:
            if not isinstance(parent_hash,str) or (parent_hash and not re.fullmatch('[a-f0-9]{64}',parent_hash)):raise ErrorGoogle('La referencia de versión no es válida.')
            metadata['name']=name[:-4]+'__mara_'+digest+'.png'
            metadata['properties']={'mara_control':'firmas-v1','padre_sha256':parent_hash or 'base'}
        boundary='mara_'+uuid4().hex
        meta=json.dumps(metadata).encode()
        payload=(b'--'+boundary.encode()+b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'+meta+b'\r\n--'+boundary.encode()+b'\r\nContent-Type: image/png\r\n\r\n'+data+b'\r\n--'+boundary.encode()+b'--\r\n')
        r=self.request('POST','files',upload=True,params={'uploadType':'multipart','supportsAllDrives':'true','fields':'id'},headers={'Content-Type':'multipart/related; boundary='+boundary},data=payload);r.close()
        return self.metadata(file_id)[0]


def _logical_entries(entries,folder,api,state):
    """Reduce versiones inmutables a una firma por DNI; dos cabezas son conflicto."""
    groups={};cache=state.setdefault('objetos',{})
    for meta in entries:
        actual=str(meta.get('name','')).lower();version=VERSION.fullmatch(actual)
        if NAME.fullmatch(actual):name=actual;parent=''
        elif version:
            name='firma_'+version[1]+'.png';parent=meta.get('properties',{}).get('padre_sha256')
            if parent=='base':parent=''
        else:continue
        group=groups.setdefault(name,{'nodes':{},'parents':set(),'error':None})
        try:
            Api.comprobar(meta,folder,name)
            digest=meta.get('sha256Checksum')
            if not digest:
                previous=cache.get(meta['id'],{})
                if previous.get('version')==meta['version']:digest=previous.get('sha256')
            if not digest:
                data,meta,_=api.read(meta,folder,name);digest=png(data)
            if not re.fullmatch('[a-f0-9]{64}',digest):raise ErrorGoogle('No se pudo comprobar el contenido de la versión.')
            if version and (version[2]!=digest or parent==digest):raise ErrorGoogle('La versión de firma tiene una referencia o contenido inválido.')
            cache[meta['id']]={'version':meta['version'],'sha256':digest}
            if parent:group['parents'].add(parent)
            old=group['nodes'].get(digest)
            if old is None or (VERSION.fullmatch(actual) and not VERSION.fullmatch(old.get('name','').lower())):
                group['nodes'][digest]={**meta,'_logical_name':name,'_logical_sha':digest}
        except (OSError,ValueError,KeyError,TypeError) as error:group['error']=str(error)
    result=[]
    for name,group in groups.items():
        if group['error']:
            result.append({'_logical_name':name,'_error':group['error']});continue
        heads=set(group['nodes'])-group['parents']
        if not heads:
            result.append({'_logical_name':name,'_error':'El historial de firma requiere revisión.'});continue
        for digest in sorted(heads):result.append(group['nodes'][digest])
    return result


def _state_path(account,folder):
    key=hashlib.sha256((account+'|'+folder).encode()).hexdigest()
    return seguro(config.DATA_DIR/'google_drive'/'estados'/(key+'.json'))

def _backup(name,data):
    digest=png(data);target=seguro(config.DATA_DIR/'respaldos_firmas'/(Path(name).stem+'_'+digest+'.png'))
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists():
        with target.open('xb') as stream:stream.write(data)
    if target.read_bytes()!=data:raise ErrorGoogle('El respaldo de firma no coincide. No se reemplazó el archivo.')

def sincronizar(connection,api=None):
    own=api is None;api=api or Api()
    try:return _sincronizar(connection,api)
    finally:
        if own:api.close()

def _sincronizar(connection,api):
    account=api.account()
    if account['id']!=connection.get('google_account_id'):raise ErrorGoogle('La cuenta cambió. Vuelve a elegir la carpeta antes de sincronizar.')
    folder=api.folder(connection.get('google_folder_id',''));folder_id=folder['id']
    write=bool(folder.get('capabilities',{}).get('canAddChildren'))
    path=_state_path(account['id'],folder_id)
    state=json.loads(path.read_text()) if path.exists() else {'huellas':{},'pendientes':{}}
    if not isinstance(state.get('huellas'),dict) or not isinstance(state.get('pendientes'),dict):raise ErrorGoogle('El estado local de conexión requiere revisión.')
    def save():atomico(path,json.dumps(state).encode('utf-8'))
    def limpiar_pendientes(name):
        for key in list(state['pendientes']):
            if key==name or key.startswith(name+'|'):state['pendientes'].pop(key,None)
    def subir(name,data,parent_hash):
        digest=png(data);key=name+'|'+digest+'|'+('nuevo' if parent_hash is None else parent_hash or 'base')
        pending=state['pendientes'].get(key)
        if not pending and parent_hash is None:pending=state['pendientes'].get(name)
        if not pending:
            pending=api.generate_id();state['pendientes'][key]=pending;save()
        try:
            existing,_=api.metadata(pending);uploaded,meta,_=api.read(existing,folder_id,name)
        except FileNotFoundError:
            meta=api.create(pending,folder_id,name,data,parent_hash=parent_hash)
            uploaded,meta,_=api.read(meta,folder_id,name)
        if png(uploaded)!=digest:raise ErrorGoogle('Hay una subida pendiente distinta. Se conserva para revisión.')
        state['pendientes'].pop(key,None);save();return meta
    target=seguro(config.CARPETA_FIRMAS);target.mkdir(parents=True,exist_ok=True)
    entries=_logical_entries(api.files(folder_id),folder_id,api,state)
    counts=Counter(x['_logical_name'] for x in entries)
    remote={x['_logical_name']:x for x in entries}
    result={'nuevas':0,'actualizadas':0,'publicadas':0,'omitidas':0,'conflictos':[],'errores':[],'ultima_sync':'','proveedor':'google','email':account['email']}
    names=set(remote)|{p.name.lower() for p in target.iterdir() if p.is_file() and NAME.fullmatch(p.name)}
    for name in sorted(names):
        try:
            if counts[name]>1:
                result['conflictos'].append(name+': hay versiones simultáneas en Drive; se conservan todas sin elegir una automáticamente.');continue
            local=seguro(target/name)
            if local.exists() and local.stat().st_size>MAX_SIZE:raise ErrorGoogle('La firma local supera 20 MB.')
            raw=local.read_bytes() if local.exists() else None;lh=png(raw) if raw is not None else None
            meta=remote.get(name);known=state['huellas'].get(name,{});baseline=known.get('sha256')
            if meta:
                if meta.get('_error'):raise ErrorGoogle(meta['_error'])
                rh=meta['_logical_sha']
                if lh==rh:
                    state['huellas'][name]={'id':meta['id'],'sha256':rh,'version':meta['version']};limpiar_pendientes(name);result['omitidas']+=1;save();continue
                cloud,meta,_=api.read(meta,folder_id,name)
                if png(cloud)!=rh:raise ErrorGoogle('La firma cambió durante la consulta. Reintenta.')
                if raw is None or (baseline and lh==baseline):
                    if raw is not None:_backup(name,raw)
                    atomico(local,cloud,anterior=raw)
                    state['huellas'][name]={'id':meta['id'],'sha256':rh,'version':meta['version']};save()
                    result['nuevas' if raw is None else 'actualizadas']+=1;continue
                if not baseline or rh!=baseline:
                    result['conflictos'].append(name+': ambas copias difieren; se conservan sin reemplazar.');continue
                if not write:
                    result['conflictos'].append(name+': tu cuenta solo puede leer la carpeta; se conserva el cambio local.');continue
                _backup(name,cloud)
                # Conservar también en Drive la base antigua antes de la primera versión.
                if not VERSION.fullmatch(meta['name'].lower()):subir(name,cloud,'')
                meta=subir(name,raw,rh)
            else:
                if raw is None:continue
                if baseline:
                    result['conflictos'].append(name+': la firma ya no está en Drive; se conserva localmente.');continue
                if not write:
                    result['conflictos'].append(name+': cuenta sin permiso para añadir firmas.');continue
                meta=subir(name,raw,None)
            # Una carrera no pierde datos: dos versiones de contenido distinto quedan como conflicto.
            heads=[m for m in _logical_entries(api.files(folder_id),folder_id,api,state) if m['_logical_name']==name]
            if len(heads)!=1 or heads[0].get('_logical_sha')!=lh:
                result['conflictos'].append(name+': hubo un cambio simultáneo en Drive; revisa las versiones conservadas.');save();continue
            meta=heads[0]
            state['huellas'][name]={'id':meta['id'],'sha256':lh,'version':meta['version']};limpiar_pendientes(name);save();result['publicadas']+=1
            if png(local.read_bytes())!=lh:result['conflictos'].append(name+': quedó un cambio local posterior pendiente de subir.')
        except (OSError,ValueError,KeyError,TypeError) as error:result['errores'].append(name+': '+str(error))
    if not result['errores'] and not result['conflictos']:
        state['ultima_sync']=datetime.now(timezone.utc).isoformat();save()
    result['ultima_sync']=state.get('ultima_sync','');return result
