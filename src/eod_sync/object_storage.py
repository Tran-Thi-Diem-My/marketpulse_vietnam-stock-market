"""Private object storage transport. Financial/publication readiness remains upstream."""
from dataclasses import dataclass
import base64
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Protocol
from uuid import uuid4

import requests
from src.eod_sync.core import exclusive_lock,normalize_posix_ref,resolve_manifest_path


class StorageConflict(RuntimeError):
    """A conditional write lost a race; never retry by silently dropping its condition."""


class StorageIntegrityError(ValueError):
    pass


@dataclass(frozen=True)
class ObjectValue:
    body: bytes
    etag: str  # Opaque CAS token, never a SHA256 assumption.
    version_id: str | None = None


class ObjectStore(Protocol):
    def get(self,key: str) -> ObjectValue: ...
    def put(self,key: str,body: bytes,*,if_absent: bool=False,if_match: str|None=None) -> ObjectValue: ...


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def json_bytes(value) -> bytes:
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')


def object_key(key):
    key=normalize_posix_ref(key)
    if key.startswith('.') or any(part.startswith('.env') for part in key.split('/')):
        raise ValueError('Reserved/private configuration path cannot be an object key')
    return key


def check_condition(current,if_absent,if_match):
    if if_absent == (if_match is not None):
        raise ValueError('Exactly one write precondition is required')
    if if_absent and current is not None:raise StorageConflict('Object already exists')
    if if_match is not None and (current is None or current.etag!=if_match):
        raise StorageConflict('Object changed or is missing')


class LocalObjectStore:
    """OS-lock + fsync + atomic rename. Same transport interface, no cloud account."""
    def __init__(self,root):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)

    def get(self,key):
        path=resolve_manifest_path(self.root,object_key(key),self.root)
        body=path.read_bytes()
        return ObjectValue(body,sha256(body))

    def put(self,key,body,*,if_absent=False,if_match=None):
        key=object_key(key)
        if not isinstance(body,bytes):raise TypeError('Object body must be bytes')
        path=resolve_manifest_path(self.root,key,self.root)
        try:
            with exclusive_lock(self.root/'.storage.lock'):
                try:current=self.get(key)
                except FileNotFoundError:current=None
                check_condition(current,if_absent,if_match)
                path.parent.mkdir(parents=True,exist_ok=True)
                temp=path.with_name(path.name+'.'+uuid4().hex+'.tmp')
                try:
                    with temp.open('xb') as stream:
                        stream.write(body);stream.flush();os.fsync(stream.fileno())
                    os.replace(temp,path)
                finally:
                    if temp.exists():temp.unlink()
                return ObjectValue(body,sha256(body))
        except BlockingIOError as exc:
            raise StorageConflict('Another writer owns the local store lock') from exc


class S3ObjectStore:
    """AWS S3 private client. All writes disabled unless explicitly configured after approval."""
    def __init__(self,client,bucket,prefix='marketpulse',*,allow_remote_write=False):
        if not bucket or '/' in bucket:raise ValueError('Invalid S3 bucket name')
        self.client=client;self.bucket=bucket;self.prefix=object_key(prefix) if prefix else ''
        self.allow_remote_write=allow_remote_write

    def _key(self,key):
        key=object_key(key)
        return self.prefix+'/'+key if self.prefix else key

    def get(self,key):
        try:
            result=self.client.get_object(Bucket=self.bucket,Key=self._key(key),ChecksumMode='ENABLED')
        except Exception as exc:
            code=getattr(exc,'response',{}).get('Error',{}).get('Code')
            if code in ('NoSuchKey','NotFound','404'):raise FileNotFoundError(key) from exc
            raise
        stream=result['Body']
        try:body=stream.read()
        finally:stream.close()
        expected=result.get('Metadata',{}).get('sha256')
        if not expected or sha256(body)!=expected:
            raise StorageIntegrityError('S3 object SHA256 metadata missing or mismatch')
        checksum=result.get('ChecksumSHA256')
        if checksum and checksum!=base64.b64encode(hashlib.sha256(body).digest()).decode():
            raise StorageIntegrityError('S3 server checksum mismatch')
        return ObjectValue(body,result['ETag'],result.get('VersionId'))

    def put(self,key,body,*,if_absent=False,if_match=None):
        if not self.allow_remote_write:
            raise PermissionError('Remote writes require approved storage and SSI data migration configuration')
        if if_absent == (if_match is not None):raise ValueError('Exactly one write precondition is required')
        if not isinstance(body,bytes):raise TypeError('Object body must be bytes')
        if len(body)>5*1024**3:raise ValueError('Single-PUT object limit; split artifact before upload')
        query={'Bucket':self.bucket,'Key':self._key(key),'Body':body,
            'Metadata':{'sha256':sha256(body)},'ChecksumSHA256':base64.b64encode(hashlib.sha256(body).digest()).decode(),
            'ServerSideEncryption':'AES256'}
        if if_absent:query['IfNoneMatch']='*'
        else:query['IfMatch']=if_match
        try:result=self.client.put_object(**query)
        except Exception as exc:
            error=getattr(exc,'response',{})
            if error.get('Error',{}).get('Code') in ('PreconditionFailed','ConditionalRequestConflict','412','409'):
                raise StorageConflict('S3 conditional write failed') from exc
            raise
        checksum=result.get('ChecksumSHA256')
        if checksum and checksum!=query['ChecksumSHA256']:
            raise StorageIntegrityError('S3 PUT checksum response mismatch')
        return ObjectValue(body,result['ETag'],result.get('VersionId'))

    def inspect_private_configuration(self):
        """Read-only checks; this method does not create or modify a bucket."""
        version=self.client.get_bucket_versioning(Bucket=self.bucket)
        public=self.client.get_public_access_block(Bucket=self.bucket)['PublicAccessBlockConfiguration']
        encryption=self.client.get_bucket_encryption(Bucket=self.bucket)
        ownership=self.client.get_bucket_ownership_controls(Bucket=self.bucket)
        encrypted=any(r.get('ApplyServerSideEncryptionByDefault',{}).get('SSEAlgorithm')=='AES256'
            for r in encryption['ServerSideEncryptionConfiguration']['Rules'])
        private=all(public.get(k) is True for k in ['BlockPublicAcls','IgnorePublicAcls','BlockPublicPolicy','RestrictPublicBuckets'])
        owned=any(r.get('ObjectOwnership')=='BucketOwnerEnforced' for r in ownership['OwnershipControls']['Rules'])
        return {'versioning_enabled':version.get('Status')=='Enabled','public_access_blocked':private,
            'aes256_default_encryption':encrypted,'bucket_owner_enforced':owned,
            'status':'PASS' if version.get('Status')=='Enabled' and private and encrypted and owned else 'FAIL'}


class GoogleDriveObjectStore:
    """Google Drive REST v3 private object store with SHA-256 verification and CAS revision semantics."""
    TOKEN_URL='https://oauth2.googleapis.com/token'
    FILES_URL='https://www.googleapis.com/drive/v3/files'
    UPLOAD_URL='https://www.googleapis.com/upload/drive/v3/files'
    FOLDER_MIME='application/vnd.google-apps.folder'

    def __init__(self,root_folder_id: str,*,prefix: str='marketpulse',session: requests.Session|None=None,
                 access_token: str|None=None,client_id: str|None=None,client_secret: str|None=None,
                 refresh_token: str|None=None,service_account_info: dict|None=None,
                 allow_remote_write: bool=False):
        if not root_folder_id or '/' in root_folder_id or '..' in root_folder_id:
            raise ValueError('Invalid Google Drive root folder ID')
        self.root_folder_id=root_folder_id.strip()
        self.prefix=object_key(prefix) if prefix else ''
        self.session=session or requests.Session()
        self._access_token=access_token
        self._token_expiry=0.0
        self.client_id=client_id
        self.client_secret=client_secret
        self.refresh_token=refresh_token
        self.service_account_info=service_account_info
        self.allow_remote_write=allow_remote_write
        self._folder_cache: dict[str,str]={'':self.root_folder_id}

    def _key(self,key: str) -> str:
        key=object_key(key)
        return self.prefix+'/'+key if self.prefix else key

    def _auth_header(self) -> dict[str,str]:
        now=time.monotonic()
        if self._access_token and (self._token_expiry==0.0 or now<self._token_expiry):
            return {'Authorization':'Bearer '+self._access_token}
        if self.refresh_token and self.client_id and self.client_secret:
            resp=self.session.post(self.TOKEN_URL,data={
                'client_id':self.client_id,
                'client_secret':self.client_secret,
                'refresh_token':self.refresh_token,
                'grant_type':'refresh_token',
            },timeout=30)
            if resp.status_code>=400:
                raise PermissionError(f'Google Drive OAuth token refresh failed with HTTP {resp.status_code}')
            payload=resp.json()
            token=payload.get('access_token')
            if not token:
                raise PermissionError('Google Drive OAuth token response missing access_token')
            self._access_token=str(token)
            self._token_expiry=now+max(60.0,float(payload.get('expires_in',3600))-60.0)
            return {'Authorization':'Bearer '+self._access_token}
        if self.service_account_info:
            try:
                from google.oauth2 import service_account
                from google.auth.transport.requests import Request as GoogleAuthRequest
                creds=service_account.Credentials.from_service_account_info(
                    self.service_account_info,
                    scopes=['https://www.googleapis.com/auth/drive'],
                )
                creds.refresh(GoogleAuthRequest())
                self._access_token=str(creds.token)
                self._token_expiry=now+1800.0
                return {'Authorization':'Bearer '+self._access_token}
            except ImportError as exc:
                raise RuntimeError('google-auth is required for service_account_info authentication') from exc
        raise PermissionError('Google Drive authentication credentials are not configured')

    @staticmethod
    def _escape_q(value: str) -> str:
        return value.replace('\\','\\\\').replace("'","\\'")

    def _list_children(self,parent_id: str,name: str,mime_type: str|None=None) -> list[dict]:
        q=f"'{self._escape_q(parent_id)}' in parents and name = '{self._escape_q(name)}' and trashed = false"
        if mime_type:
            q+=f" and mimeType = '{self._escape_q(mime_type)}'"
        resp=self.session.get(self.FILES_URL,headers=self._auth_header(),params={
            'q':q,
            'fields':'files(id,name,mimeType,sha256Checksum,headRevisionId,version,createdTime,modifiedTime,appProperties)',
            'pageSize':50,
            'supportsAllDrives':'true',
            'includeItemsFromAllDrives':'true',
        },timeout=30)
        resp.raise_for_status()
        files=resp.json().get('files',[])
        return sorted(files,key=lambda f:(str(f.get('modifiedTime','')),str(f.get('id',''))))

    def _resolve_folder(self,folder_path: str,*,create: bool=False) -> str|None:
        if folder_path in self._folder_cache:
            return self._folder_cache[folder_path]
        parts=[p for p in folder_path.split('/') if p]
        parent_id=self.root_folder_id
        built=''
        for part in parts:
            built=f'{built}/{part}' if built else part
            if built in self._folder_cache:
                parent_id=self._folder_cache[built]
                continue
            matches=self._list_children(parent_id,part,self.FOLDER_MIME)
            if matches:
                parent_id=matches[-1]['id']
                self._folder_cache[built]=parent_id
            elif create:
                meta={'name':part,'mimeType':self.FOLDER_MIME,'parents':[parent_id]}
                resp=self.session.post(self.FILES_URL,headers={**self._auth_header(),'Content-Type':'application/json'},
                    params={'fields':'id','supportsAllDrives':'true'},data=json_bytes(meta),timeout=30)
                resp.raise_for_status()
                parent_id=resp.json()['id']
                self._folder_cache[built]=parent_id
            else:
                return None
        return parent_id

    @staticmethod
    def _etag_for(meta: dict,sha_hex: str) -> str:
        app_props=meta.get('appProperties') or {}
        rev=app_props.get('cas_etag') or meta.get('headRevisionId') or meta.get('version') or sha_hex
        return f"{meta['id']}:{rev}"

    def _lookup_file(self,full_key: str) -> dict|None:
        parts=full_key.split('/')
        folder_path='/'.join(parts[:-1])
        name=parts[-1]
        parent_id=self._resolve_folder(folder_path,create=False)
        if parent_id is None:
            return None
        files=[f for f in self._list_children(parent_id,name) if f.get('mimeType')!=self.FOLDER_MIME]
        if not files:
            return None
        return files[-1]

    def get(self,key: str) -> ObjectValue:
        full_key=self._key(key)
        meta=self._lookup_file(full_key)
        if meta is None:
            raise FileNotFoundError(key)
        file_id=meta['id']
        resp=self.session.get(f'{self.FILES_URL}/{file_id}',headers=self._auth_header(),
            params={'alt':'media','supportsAllDrives':'true'},timeout=(30,600))
        if resp.status_code==404:
            raise FileNotFoundError(key)
        resp.raise_for_status()
        body=resp.content
        actual_sha=sha256(body)
        app_props=meta.get('appProperties') or {}
        expected_sha=app_props.get('sha256') or meta.get('sha256Checksum')
        if not expected_sha or actual_sha!=expected_sha:
            raise StorageIntegrityError('Google Drive object SHA256 metadata missing or mismatch')
        return ObjectValue(body,self._etag_for(meta,actual_sha),str(meta.get('headRevisionId') or meta.get('version') or '1'))

    def put(self,key: str,body: bytes,*,if_absent: bool=False,if_match: str|None=None) -> ObjectValue:
        if not self.allow_remote_write:
            raise PermissionError('Remote writes require approved Google Drive storage configuration')
        if if_absent==(if_match is not None):
            raise ValueError('Exactly one write precondition is required')
        if not isinstance(body,bytes):
            raise TypeError('Object body must be bytes')
        full_key=self._key(key)
        current_meta=self._lookup_file(full_key)
        current_val: ObjectValue|None=None
        if current_meta is not None:
            c_sha=(current_meta.get('appProperties') or {}).get('sha256') or current_meta.get('sha256Checksum') or ''
            current_val=ObjectValue(b'',self._etag_for(current_meta,c_sha),str(current_meta.get('headRevisionId') or '1'))
        check_condition(current_val,if_absent,if_match)

        parts=full_key.split('/')
        folder_path='/'.join(parts[:-1])
        name=parts[-1]
        parent_id=self._resolve_folder(folder_path,create=True)
        assert parent_id is not None
        digest_hex=sha256(body)
        new_token=uuid4().hex
        boundary='===============marketpulse_'+uuid4().hex+'=='
        meta_obj: dict={
            'name':name,
            'appProperties':{
                'sha256':digest_hex,
                'cas_etag':new_token,
                'prev_etag':if_match or '',
            },
        }
        if current_meta is None:
            meta_obj['parents']=[parent_id]
            url=self.UPLOAD_URL
            method='POST'
        else:
            url=f"{self.UPLOAD_URL}/{current_meta['id']}"
            method='PATCH'
        multipart=(
            f'--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'.encode('utf-8')
            + json_bytes(meta_obj)
            + f'\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n'.encode('utf-8')
            + body
            + f'\r\n--{boundary}--\r\n'.encode('utf-8')
        )
        headers={**self._auth_header(),'Content-Type':f'multipart/related; boundary={boundary}'}
        params={'uploadType':'multipart','fields':'id,name,sha256Checksum,headRevisionId,version,appProperties','supportsAllDrives':'true'}
        resp=self.session.request(method,url,headers=headers,params=params,data=multipart,timeout=(30,600))
        resp.raise_for_status()
        saved=resp.json()
        remote_sha=saved.get('sha256Checksum') or (saved.get('appProperties') or {}).get('sha256')
        if remote_sha and remote_sha!=digest_hex:
            raise StorageIntegrityError('Google Drive PUT checksum response mismatch')
        # Post-write fence check for if_absent: ensure no concurrent duplicate file won an older slot
        if if_absent:
            siblings=[f for f in self._list_children(parent_id,name) if f.get('mimeType')!=self.FOLDER_MIME]
            if len(siblings)>1 and siblings[0]['id']!=saved['id']:
                raise StorageConflict('Concurrent Google Drive object creation conflict detected')
        return ObjectValue(body,self._etag_for(saved,digest_hex),str(saved.get('headRevisionId') or saved.get('version') or '1'))

    def inspect_private_configuration(self) -> dict:
        """Read-only check that the target Google Drive folder exists, is not trashed, and is not publicly shared."""
        resp=self.session.get(f'{self.FILES_URL}/{self.root_folder_id}',headers=self._auth_header(),params={
            'fields':'id,name,mimeType,trashed,shared,permissions(id,type,role)',
            'supportsAllDrives':'true',
        },timeout=30)
        resp.raise_for_status()
        info=resp.json()
        is_folder=info.get('mimeType')==self.FOLDER_MIME and not info.get('trashed')
        perms=info.get('permissions',[])
        public_shared=any(p.get('type') in ('anyone','domain') for p in perms)
        ok=bool(is_folder and not public_shared)
        return {
            'folder_id':info.get('id'),
            'folder_name':info.get('name'),
            'is_valid_folder':is_folder,
            'public_access_blocked':not public_shared,
            'status':'PASS' if ok else 'FAIL',
        }


def put_immutable(store,key,body):
    try:return store.put(key,body,if_absent=True)
    except StorageConflict:
        try:old=store.get(key)
        except FileNotFoundError as exc:raise StorageConflict('Concurrent object creation not yet committed') from exc
        if old.body!=body:raise StorageIntegrityError('Immutable object name/content conflict')
        return old


def configured_store(config):
    """Lazy SDK loading; the default configuration has no network or remote writes."""
    backend=config.get('backend')
    if backend=='local':return LocalObjectStore(config['local_root'])
    if backend=='google_drive_api':
        if config.get('account_configuration_approved') is not True:
            raise PermissionError('Google Drive cloud configuration is not approved')
        folder_id=config.get('drive_folder_id') or os.getenv('GDRIVE_FOLDER_ID','')
        client_id=config.get('client_id') or os.getenv('GDRIVE_CLIENT_ID','')
        client_secret=config.get('client_secret') or os.getenv('GDRIVE_CLIENT_SECRET','')
        refresh_token=config.get('refresh_token') or os.getenv('GDRIVE_REFRESH_TOKEN','')
        sa_raw=config.get('service_account_json') or os.getenv('GDRIVE_SERVICE_ACCOUNT_JSON','')
        sa_info=json.loads(sa_raw) if isinstance(sa_raw,str) and sa_raw.strip().startswith('{') else (sa_raw if isinstance(sa_raw,dict) else None)
        store=GoogleDriveObjectStore(
            folder_id,
            prefix=config.get('prefix','marketpulse'),
            client_id=client_id or None,
            client_secret=client_secret or None,
            refresh_token=refresh_token or None,
            service_account_info=sa_info,
            allow_remote_write=False,
        )
        if config.get('remote_writes_enabled') is True and config.get('ssi_storage_authorized') is True:
            if store.inspect_private_configuration()['status']!='PASS':
                raise PermissionError('Google Drive folder privacy/validity inspection did not pass')
            store.allow_remote_write=True
        return store
    if backend!='aws_s3':raise ValueError('Only tested local, google_drive_api, or aws_s3 backends are enabled')
    if config.get('account_configuration_approved') is not True:
        raise PermissionError('Cloud account configuration is not approved')
    import boto3
    from botocore.config import Config
    client=boto3.client('s3',region_name=config['region'],config=Config(
        signature_version='s3v4',retries={'mode':'standard','total_max_attempts':3}))
    store=S3ObjectStore(client,config['bucket'],config.get('prefix','marketpulse'))
    if config.get('remote_writes_enabled') is True and config.get('ssi_storage_authorized') is True:
        if store.inspect_private_configuration()['status']!='PASS':
            raise PermissionError('Bucket privacy/versioning/encryption configuration did not pass')
        store.allow_remote_write=True
    return store
