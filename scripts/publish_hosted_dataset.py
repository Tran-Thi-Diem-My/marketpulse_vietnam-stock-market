"""Publish an immutable dataset to Supabase; credentials stay in environment variables."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request

CHUNK_BYTES = 512_000


def rows(file):
    payload = Path(file).read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    release = digest[:24]
    parts = [payload[i:i + CHUNK_BYTES] for i in range(0, len(payload), CHUNK_BYTES)]
    return {'id': release, 'sha256': digest, 'chunks': len(parts)}, [
        {'release_id': release, 'ordinal': i, 'content': base64.b64encode(part).decode('ascii')}
        for i, part in enumerate(parts)]


def publish(file):
    base = os.environ['SUPABASE_URL'].rstrip('/')
    secret = os.environ['SUPABASE_SECRET_KEY']
    headers = {'apikey': secret, 'Content-Type': 'application/json', 'Prefer': 'resolution=merge-duplicates,return=minimal'}
    if secret.startswith('eyJ'):
        headers['Authorization'] = f'Bearer {secret}'

    def write(table, value):
        request = urllib.request.Request(f'{base}/rest/v1/{table}', data=json.dumps(value).encode(), headers=headers, method='POST')
        with urllib.request.urlopen(request, timeout=120) as response:
            response.read()

    metadata, chunks = rows(file)
    write('dashboard_releases', metadata)
    for chunk in chunks:
        write('dashboard_chunks', chunk)
    # The public pointer changes only after every immutable chunk was uploaded.
    write('dashboard_current', {'id': 1, 'release_id': metadata['id']})
    return metadata


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', nargs='?', default='.tmp/hosted/dataset.zip')
    parser.add_argument('--sql-part', type=int, help='Emit one SQL bootstrap statement for authenticated management tooling.')
    parser.add_argument('--metadata', action='store_true')
    args = parser.parse_args()
    if args.sql_part is not None or args.metadata:
        metadata, chunks = rows(args.file)
        if args.metadata:
            print(json.dumps(metadata))
        elif args.sql_part == -1:
            print("insert into public.dashboard_releases (id,sha256,chunks) values ('%s','%s',%s) on conflict (id) do nothing;" % (metadata['id'], metadata['sha256'], metadata['chunks']))
        elif args.sql_part == len(chunks):
            print("insert into public.dashboard_current (id,release_id) values (1,'%s') on conflict (id) do update set release_id=excluded.release_id;" % metadata['id'])
        else:
            row = chunks[args.sql_part]
            print("insert into public.dashboard_chunks (release_id,ordinal,content) values ('%s',%s,'%s') on conflict (release_id,ordinal) do nothing;" % (row['release_id'], row['ordinal'], row['content']))
    else:
        try:
            print(json.dumps(publish(args.file)))
        except Exception as error:
            print(f'Publish failed: {type(error).__name__}. Check credentials and connectivity.', file=sys.stderr)
            raise SystemExit(1)
