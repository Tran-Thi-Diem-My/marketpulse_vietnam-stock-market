"""Dated instrument universe and resumable per-symbol OHLC/Summary acquisition."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import hashlib
import re
from pathlib import Path
import pandas as pd
from src.eod_history import normalize_dates, response_records
from src.eod_sync.core import BOARDS, KEYS, atomic_json, normalize


def resolve_instrument_types(
    catalog: pd.DataFrame,
    master: pd.DataFrame,
    old_universe: pd.DataFrame,
    reference_catalog: pd.DataFrame | None = None,
) -> tuple[set[str], set[str], list[str], dict[str, dict]]:
    """Deterministic 4-tier instrument classifier preventing false UNKNOWN_INSTRUMENT_TYPES when SSI omits stockType."""
    type_map: dict[str, tuple[str, str]] = {}
    if reference_catalog is not None and 'stockType' in reference_catalog:
        for r in reference_catalog.dropna(subset=['symbol', 'stockType']).itertuples(index=False):
            sym = str(r.symbol).strip()
            st = str(r.stockType).strip()
            if sym and st and st != 'nan':
                type_map[sym] = (st, 'REFERENCE_SECURITIES_CATALOG')
    if 'stockType' in catalog:
        for r in catalog.dropna(subset=['symbol', 'stockType']).itertuples(index=False):
            sym = str(r.symbol).strip()
            st = str(r.stockType).strip()
            if sym and st and st != 'nan':
                type_map[sym] = (st, 'CURRENT_RUN_CATALOG_STOCKTYPE')
    if 'symbol' in old_universe:
        for sym_raw in old_universe['symbol'].dropna().unique():
            sym = str(sym_raw).strip()
            if sym:
                type_map.setdefault(sym, ('Stock', 'CONFIRMED_STOCK_UNIVERSE'))

    for df, src_label in ((reference_catalog, 'REFERENCE_CATALOG_METADATA'), (catalog, 'CURRENT_CATALOG_METADATA')):
        if df is None:
            continue
        for r in df.itertuples(index=False):
            sym = str(getattr(r, 'symbol', '') or '').strip()
            if not sym or sym in type_map:
                continue
            icb = str(getattr(r, 'icbCode', '') or '').strip()
            cw = str(getattr(r, 'cwUnderlyingSymbol', '') or '').strip()
            name_vi = str(getattr(r, 'symbolNameVi', '') or '').strip()
            if cw and cw != 'nan':
                type_map[sym] = ('CW Product', src_label)
            elif icb == '8985' or name_vi.startswith(('Quỹ ETF', 'Quỹ đầu tư', 'Quỹ Đầu tư')):
                type_map[sym] = ('ETF Product', src_label)
            elif re.match(r'^[A-Z0-9]{3}$', sym) and icb and icb not in ('nan', '8985') and name_vi and name_vi != 'nan':
                type_map[sym] = ('Stock', src_label)

    resolutions: dict[str, dict] = {}
    unresolved: list[str] = []
    master_symbols = sorted(set(master['symbol'].dropna().astype(str).str.strip())) if 'symbol' in master else []
    for sym in master_symbols:
        if sym in type_map:
            st, src = type_map[sym]
            resolutions[sym] = {'stockType': st, 'resolution_source': src}
        elif re.match(r'^(FUE[A-Z0-9]{5}|E1VF[A-Z0-9]{4})$', sym):
            resolutions[sym] = {'stockType': 'ETF Product', 'resolution_source': 'VSD_ETF_TICKER_GRAMMAR'}
        elif re.match(r'^C[A-Z0-9]{3}[0-9]{4}$', sym):
            resolutions[sym] = {'stockType': 'CW Product', 'resolution_source': 'HOSE_CW_TICKER_GRAMMAR'}
        elif re.match(r'^[A-Z0-9]{3,4}1[0-9]{4,5}$', sym):
            resolutions[sym] = {'stockType': 'Bond', 'resolution_source': 'EXCHANGE_CORPORATE_BOND_GRAMMAR'}
        else:
            unresolved.append(sym)

    known_stocks = {sym for sym, info in type_map.items() if info[0] == 'Stock'} | {
        sym for sym, info in resolutions.items() if info['stockType'] == 'Stock'
    }
    nonstocks = {sym for sym, info in type_map.items() if info[0] != 'Stock'} | {
        sym for sym, info in resolutions.items() if info['stockType'] != 'Stock'
    }
    return known_stocks, nonstocks, unresolved, resolutions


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
    ref_cat_path = root / 'data/raw/securities_universe.csv'
    ref_catalog = pd.read_csv(ref_cat_path, dtype=str) if ref_cat_path.is_file() else None
    known, nonstocks, unresolved_initial, _ = resolve_instrument_types(catalog, pd.DataFrame(), old_universe, ref_catalog)
    dates = {'from': start.replace('-', '/'), 'to': end.replace('-', '/')}
    master = normalize_dates(pd.DataFrame(client.pages('/api/v3/data/masterdata', dates, raw / 'master', 'master')))
    if 'exchange' in master and 'board' not in master:
        master = master.rename(columns={'exchange': 'board'})
    master = master[master.board.isin(BOARDS)].copy()  # SSI also returns derivative/bond boards.
    master = normalize(master, ['refPrice', 'ceiling', 'floor'])
    master.to_csv(raw / 'masterdata.csv', index=False, encoding='utf-8-sig')
    known, nonstocks, unresolved, instrument_resolutions = resolve_instrument_types(catalog, master, old_universe, ref_catalog)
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
