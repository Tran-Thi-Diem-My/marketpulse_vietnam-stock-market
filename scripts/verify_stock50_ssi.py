"""Read-only SSI securities/masterdata verification. Never connects a WebSocket."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
import requests
from src.intraday.protocol import now_vn
from src.intraday.trial_readiness import validate_ssi_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', type=date.fromisoformat, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if not args.output.is_relative_to(ROOT / 'report'):
        parser.error('Verification evidence must stay under report/, outside collector data')
    args.output.mkdir(parents=True, exist_ok=True)
    if any((args.output / name).exists() for name in
           ('ssi_verification.json', 'securities_response.json', 'masterdata_rows.json')):
        parser.error('Use a fresh evidence directory; never overwrite prior verification')
    load_dotenv(ROOT / '.env')
    base = os.getenv('SSI_BASE_URL', 'https://api.ssi.com.vn').rstrip('/')
    if base != 'https://api.ssi.com.vn':
        parser.error('Unexpected SSI endpoint')
    key, secret = os.getenv('SSI_API_KEY'), os.getenv('SSI_API_SECRET')
    if not key or not secret:
        parser.error('Missing SSI credentials; values hidden')
    candidate = json.loads((ROOT / 'report/vn100_vndirect_20261120/constituents_and_candidate50.json').read_text(encoding='utf-8'))
    symbols = candidate['candidate_50']
    # Do not log auth responses or request headers, including on error.
    try:
        with requests.Session() as session:
            auth = session.post(base + '/api/v3/auth/token', json={'apiKey': key, 'apiSecret': secret}, timeout=20)
            if auth.status_code != 200:
                raise RuntimeError('SSI_AUTH_HTTP_' + str(auth.status_code))
            token = auth.json().get('accessToken')
            if not isinstance(token, str) or not token:
                raise RuntimeError('SSI_AUTH_MISSING_TOKEN')
            session.headers.update({'Authorization': 'Bearer ' + token})
            def get(endpoint, params):
                response = session.get(base + endpoint, params=params, timeout=20)
                if response.status_code != 200:
                    raise RuntimeError('SSI_DATA_HTTP_' + str(response.status_code))
                return response.json()
            securities = get('/api/v3/data/securitiesByBoard', {'board': 'HOSE'})
            stocks = securities if isinstance(securities, list) else securities.get('data', [])
            master, pages = [], []
            for page in range(1, 11):
                value = get('/api/v3/data/masterdata', {'from': args.date.strftime('%Y/%m/%d'),
                            'to': args.date.strftime('%Y/%m/%d'), 'pageIndex': page, 'pageSize': 1000})
                rows = value if isinstance(value, list) else value.get('data', [])
                pages.append({'page': page, 'row_count': len(rows)})
                master.extend(rows)
                if page >= (int(value.get('pagesCount', 1)) if isinstance(value, dict) else 1):
                    break
            else:
                raise RuntimeError('SSI_PAGE_LIMIT')
    except Exception as exc:
        # Exception types are safe; requests exceptions can contain sensitive URLs/headers.
        print(json.dumps({'status': 'ERROR', 'type': type(exc).__name__}))
        return 2
    verification = validate_ssi_rows(symbols, stocks, master, str(args.date))
    extra = set(candidate['additional_30'])
    result = {'session_date': str(args.date), 'observed_at': now_vn().isoformat(),
              'source': 'SSI_SECURITIES_AND_MASTERDATA', 'symbols': symbols,
              'status': 'PASS' if all(r['status'] == 'PASS' for r in verification) else 'FAIL',
              'verified_count': sum(r['status'] == 'PASS' for r in verification),
              'additional_verified_count': sum(r['symbol'] in extra and r['status'] == 'PASS' for r in verification),
              'rows': verification, 'pages': pages,
              'note': 'Reference verification only. Re-fetch 23 November references; do not reuse these for trading that session.'}
    for name, payload in [('securities_response.json', securities), ('masterdata_rows.json', master), ('ssi_verification.json', result)]:
        (args.output / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('status', 'verified_count', 'additional_verified_count', 'session_date')}))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
