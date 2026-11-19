"""Explicit one-shot collection of the public page supplied by the user."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sys
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.vn30_reference import SOURCE_URL, parse_basket

if __name__ == '__main__':
    response = requests.get(SOURCE_URL, timeout=(5, 25), headers={'User-Agent': 'VietPulse local academic reference reader'})
    response.raise_for_status()
    raw = response.content
    symbols = parse_basket(raw.decode('utf-8-sig'))
    observed = datetime.now(timezone(timedelta(hours=7))).isoformat()
    digest = hashlib.sha256(raw).hexdigest()
    directory = ROOT / 'data/reference/vn30'
    directory.mkdir(parents=True, exist_ok=True)
    raw_path = directory / f'{digest}.html'
    if not raw_path.exists():
        raw_path.write_bytes(raw)
    snapshot = {'symbols': symbols, 'sourceUrl': SOURCE_URL, 'observedAt': observed,
        'status': 'VERIFIED_PAGE_SNAPSHOT', 'rawSha256': digest,
        'effectiveFrom': None, 'effectiveTo': None,
        'usage': 'Observed basket filter only; historical membership and effective dates not established.'}
    archive = directory / (observed[:19].replace(':', '').replace('-', '') + '.json')
    archive.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf-8')
    temp = directory / 'snapshot.tmp'
    temp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(directory / 'snapshot.json')
    print(json.dumps(snapshot, ensure_ascii=False))
