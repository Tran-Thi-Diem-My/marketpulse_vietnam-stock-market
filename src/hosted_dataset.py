"""Read immutable dashboard datasets from Supabase using a read-only publishable key."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import urllib.parse
import urllib.error
import urllib.request
import zipfile

_lock = threading.Lock()
_checked = 0.0
_current = None


def read_api(table, **filters):
    url = os.environ['SUPABASE_URL'].rstrip('/')
    key = os.environ['SUPABASE_PUBLISHABLE_KEY']
    query = urllib.parse.urlencode(filters)
    request = urllib.request.Request(f'{url}/rest/v1/{table}?{query}', headers={'apikey': key})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except urllib.error.URLError:
            if attempt == 2:
                raise
        time.sleep(attempt + 1)


def dataset_root():
    global _checked, _current
    # Explicit local override is useful for smoke tests; production always uses Supabase.
    if os.environ.get('VIETPULSE_DATA_ROOT') and not os.environ.get('VERCEL'):
        return Path(os.environ['VIETPULSE_DATA_ROOT']).resolve()
    with _lock:
        if _current and time.monotonic() - _checked < 60:
            return _current
        pointers = read_api('dashboard_current', select='release_id', id='eq.1')
        if not pointers:
            raise RuntimeError('No published dashboard dataset')
        release_id = pointers[0]['release_id']
        metadata = read_api('dashboard_releases', select='sha256,chunks', id=f'eq.{release_id}')[0]
        digest = metadata['sha256']
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise RuntimeError('Invalid dataset digest')
        destination = Path(tempfile.gettempdir()) / 'vietpulse' / digest
        if not (destination / '.ready').exists():
            chunks = []
            for offset in range(0, metadata['chunks'], 8):
                chunks.extend(read_api('dashboard_chunks', select='ordinal,content', release_id=f'eq.{release_id}', order='ordinal', limit='8', offset=str(offset)))
            if [row['ordinal'] for row in chunks] != list(range(metadata['chunks'])):
                raise RuntimeError('Incomplete dashboard dataset')
            payload = b''.join(base64.b64decode(row['content'], validate=True) for row in chunks)
            if hashlib.sha256(payload).hexdigest() != digest:
                raise RuntimeError('Dashboard dataset integrity failure')
            destination.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                if sum(item.file_size for item in archive.infolist()) > 450_000_000:
                    raise RuntimeError('Dataset too large')
                for item in archive.infolist():
                    target = (destination / item.filename).resolve()
                    if not target.is_relative_to(destination.resolve()) or '\\' in item.filename:
                        raise RuntimeError('Unsafe dataset path')
                archive.extractall(destination)
            (destination / '.ready').touch()
        _current, _checked = destination, time.monotonic()
        return destination
