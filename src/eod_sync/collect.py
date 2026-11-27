"""Dated instrument universe and resumable per-symbol OHLC/Summary acquisition."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import hashlib
from pathlib import Path
import pandas as pd
from src.eod_history import normalize_dates, response_records
from src.eod_sync.core import BOARDS, KEYS, atomic_json, normalize


def collect(client, root: Path, run: Path, start: str, end: str, workers: int = 4) -> list[dict]:
    from src.eod_active import processed_dir
    raw = run / 'raw'
    uni_path = processed_dir(root) / 'stock_universe.csv'
    if not uni_path.exists():
        uni_path = root / 'data/processed/stock_universe.csv'
    old_universe = pd.read_csv(uni_path, dtype=str)
    catalogs = []
    for board in BOARDS:
        rows = client.pages('/api/v3/data/securitiesByBoard', {'board': board}, raw / 'catalog', board)
        frame = pd.DataFrame(rows)
        frame['board'] = board
        catalogs.append(frame)
    catalog = pd.concat(catalogs, ignore_index=True)
    catalog.to_csv(raw / 'catalog.csv', index=False, encoding='utf-8-sig')
    known = set(catalog.loc[catalog.stockType.eq('Stock'), 'symbol']) | set(old_universe.symbol)
    nonstocks = set(catalog.loc[catalog.stockType.notna() & ~catalog.stockType.eq('Stock'), 'symbol'])
    dates = {'from': start.replace('-', '/'), 'to': end.replace('-', '/')}
    master = normalize_dates(pd.DataFrame(client.pages('/api/v3/data/masterdata', dates, raw / 'master', 'master')))
    if 'exchange' in master and 'board' not in master:
        master = master.rename(columns={'exchange': 'board'})
    master = master[master.board.isin(BOARDS)].copy()  # SSI also returns derivative/bond boards.
    master = normalize(master, ['refPrice', 'ceiling', 'floor'])
    master.to_csv(raw / 'masterdata.csv', index=False, encoding='utf-8-sig')
    unresolved = sorted(set(master.symbol) - known - nonstocks)
    universe = master[master.symbol.isin(known)][KEYS].drop_duplicates().copy()
    if universe.duplicated(['symbol', 'tradingDate']).any():
        raise ValueError('Ambiguous same-day stock board membership')
    universe['source'] = 'SSI_MASTERDATA_SAME_DATE_AND_STOCK_TYPE_CATALOG_OR_LEGACY'
    universe['observed_at_utc'] = datetime.now(timezone.utc).isoformat()
    universe.to_csv(run / 'universe_daily.csv', index=False, encoding='utf-8-sig')
    atomic_json(run / 'universe_audit.json', {'unresolved_instrument_types': unresolved,
        'limitation': 'Snapshot observed at fetch time. Historical-only delisted instruments absent from both catalogs cannot be reconstructed.'})
    symbols = sorted(set(universe.symbol))
    failures = []

    def one(symbol):
        for kind, endpoint in [('ohlcv', '/api/v3/data/ohlc'), ('summary', '/api/v3/data/securitiesSummary')]:
            query = dict(dates, symbol=symbol)
            if kind == 'ohlcv':
                query.update(timeFrame='1d', **{'from': dates['from'] + ' 00:00:00', 'to': dates['to'] + ' 23:59:59'})
            client.pages(endpoint, query, raw / kind, symbol)
        return symbol

    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(one, symbol): symbol for symbol in symbols}
        for count, future in enumerate(as_completed(jobs), 1):
            try:
                future.result()
            except Exception as exc:
                failures.append({'symbol': jobs[future], 'error_type': type(exc).__name__})
            if count % 25 == 0 or count == len(symbols):
                atomic_json(run / 'progress.json', {'stage': 'COLLECT', 'completed': count,
                    'total': len(symbols), 'failures': failures})
                print(f'STOCKS {count}/{len(symbols)} failed={len(failures)}', flush=True)
    indices = {}
    for board, code in BOARDS.items():
        indices[board] = client.pages('/api/v3/data/securitiesSummary', dict(dates, index=code), raw / 'indices', board)
    atomic_json(run / 'collection.json', {'start': start, 'end': end, 'failures': failures,
        'symbols': len(symbols), 'unresolved_instrument_types': unresolved})
    return failures


def read_pages(folder: Path, symbol: str) -> list[dict] | None:
    first_path = folder / f'{symbol}_page1.json'
    if not first_path.exists():
        return None
    first = json.loads(first_path.read_text(encoding='utf-8'))
    response = first['response']
    pages = response.get('pagesCount', response.get('pageCount')) if isinstance(response, dict) else None
    if pages is None:
        pages = 1
        while (folder / f'{symbol}_page{pages + 1}.json').exists():
            pages += 1
            if pages > 10000: raise ValueError('Pagination limit')
    if not 0 <= int(pages) <= 10000: raise ValueError('Pagination limit')
    paths = [folder / f'{symbol}_page{page}.json' for page in range(1, max(1, int(pages)) + 1)]
    if any(not path.exists() for path in paths): raise ValueError('Incomplete stored pagination')
    records = []
    for path in paths:
        envelope = json.loads(path.read_text(encoding='utf-8'))
        if envelope['params'].get('symbol') != symbol:
            raise ValueError('Checkpoint symbol mismatch')
        records.extend(response_records(envelope['response']))
    supplement_path = folder / (symbol + '_supplements.json')
    if supplement_path.exists():
        supplemental = json.loads(supplement_path.read_text(encoding='utf-8'))
        if supplemental.get('schema_version') != 1 or supplemental.get('symbol') != symbol:
            raise ValueError('Invalid supplemental checkpoint manifest')
        expected_endpoint = {'ohlcv':'/api/v3/data/ohlc', 'summary':'/api/v3/data/securitiesSummary'}.get(folder.name)
        if expected_endpoint is None:
            raise ValueError('Unsupported supplemental source type')
        seen_paths = set()
        for source in supplemental['sources']:
            path = (folder / source['path']).resolve()
            if not path.is_relative_to(folder.resolve()) or str(path) in seen_paths:
                raise ValueError('Unsafe or duplicate supplemental path')
            seen_paths.add(str(path))
            with path.open('rb') as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != source['sha256']:
                raise ValueError('Supplemental raw checksum mismatch')
            envelope = json.loads(path.read_text(encoding='utf-8'))
            day = source['trading_date']
            query = envelope['params']
            if (envelope.get('endpoint') != expected_endpoint or query.get('symbol') != symbol
                    or str(query.get('from','')).replace('/','-')[:10] != day
                    or str(query.get('to','')).replace('/','-')[:10] != day
                    or (folder.name == 'ohlcv' and query.get('timeFrame') != '1d')):
                raise ValueError('Supplemental checkpoint query identity mismatch')
            additions = response_records(envelope['response'])
            if any(row.get('symbol') != symbol or str(row.get('tradingDate','')).replace('/','-')[:10] != day for row in additions):
                raise ValueError('Supplemental payload identity mismatch')
            # Native records only. Existing observations() rejects conflicts and handles
            # exact duplicates; a successful/empty supplement never fabricates no-trade.
            records.extend(additions)
    return records
