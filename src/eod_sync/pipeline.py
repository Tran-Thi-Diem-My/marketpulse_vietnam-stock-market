"""Validate raw evidence, recompute original formulas, publish one atomic generation."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import shutil
import uuid
import numpy as np
import pandas as pd

from src.eod_active import active_base
from src.eod_history import normalize_dates, response_records
from src.eod_sync.collect import read_pages
from src.eod_sync.core import BOARDS, KEYS, atomic_json, digest, invalid_ohlcv, normalize, upsert
from src.market_indicators import prepare_market_data, calculate_market_indicators
from src.market_regime_classifier import RegimeConfig, prepare_regime_features, classify_market_regimes
from src.dashboard_data import make_eod_view

OHLC = ['open', 'high', 'low', 'close', 'volume', 'value']
SUMMARY = ['close', 'priceChange', 'priceChangePercentage', 'totalMatch', 'totalMatchValue']


def validate_pair(ohlc: list[dict] | None, summary: list[dict] | None) -> str:
    """Zero-price/no-trade sentinels are accounted separately, never emitted as candles."""
    if ohlc is None or summary is None:
        return 'REQUEST_FAILED'
    if not ohlc and not summary:
        return 'EMPTY_UNRESOLVED'
    if len(ohlc) != 1 or len(summary) != 1:
        return 'UNPAIRED_OR_CONFLICTING'
    o, s = ohlc[0], summary[0]
    try:
        if float(o['volume']) == 0 and float(o['value']) == 0 and float(s['totalMatch']) == 0 and float(s['totalMatchValue']) == 0:
            zero = [float(o[k]) for k in ['open', 'high', 'low', 'close']]
            if all(v == 0 for v in zero):
                return 'EXPLICIT_NO_TRADE'
        frame = pd.DataFrame([{k: float(o[k]) for k in OHLC}])
        if invalid_ohlcv(frame).any():
            return 'INVALID_OHLCV'
        required = [float(s[k]) for k in ['close', 'totalMatch', 'totalMatchValue']]
        if not np.isfinite(required).all() or required[0] <= 0 or min(required[1:]) < 0:
            return 'INVALID_SUMMARY'
        if not np.isclose(float(o['close']), required[0], rtol=1e-9, atol=1e-8):
            return 'CLOSE_MISMATCH'
        if float(o['volume']) != required[1]:
            return 'VOLUME_MISMATCH'
        return 'VALID'
    except (KeyError, TypeError, ValueError):
        return 'INVALID_SCHEMA'


def observations(run: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    universe = normalize_dates(pd.read_csv(run / 'universe_daily.csv'))
    if universe.duplicated(KEYS).any() or universe.duplicated(['symbol', 'tradingDate']).any():
        raise ValueError('Duplicate or ambiguous dated universe')
    master = normalize_dates(pd.read_csv(run / 'raw/masterdata.csv'))
    audit, output = [], {'ohlcv': [], 'summary': []}
    for symbol, group in universe.groupby('symbol', sort=True):
        by_kind = {}
        for kind in output:
            rows = read_pages(run / 'raw' / kind, symbol)
            if rows is None:
                by_kind[kind] = None; continue
            dates = {}
            for record in rows:
                if record.get('symbol') != symbol:
                    raise ValueError('Unexpected raw payload symbol')
                day = str(record.get('tradingDate', '')).replace('/', '-')[:10]
                # Identical duplicate payloads collapse; conflicting copies remain invalid.
                if record not in dates.setdefault(day, []):
                    dates[day].append(record)
            by_kind[kind] = dates
        for row in group.itertuples(index=False):
            day = row.tradingDate.strftime('%Y-%m-%d')
            o = None if by_kind['ohlcv'] is None else by_kind['ohlcv'].get(day, [])
            s = None if by_kind['summary'] is None else by_kind['summary'].get(day, [])
            reason = validate_pair(o, s)
            audit.append({'board': row.board, 'symbol': symbol, 'tradingDate': day, 'result': reason,
                'ohlcv_raw': f'raw/ohlcv/{symbol}_page1.json', 'summary_raw': f'raw/summary/{symbol}_page1.json'})
            if reason == 'VALID':
                for kind, record in [('ohlcv', o[0]), ('summary', s[0])]:
                    output[kind].append(dict(record, board=row.board, tradingDate=day,
                                             board_source='SSI_MASTERDATA_SAME_DATE'))
    return universe, master, pd.DataFrame(audit), output


def recalculate(root: Path, destination: Path, ohlcv: pd.DataFrame, summary: pd.DataFrame,
                master: pd.DataFrame, indices: pd.DataFrame, levels: pd.DataFrame,
                rule_path: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Entire retained history is supplied: MA5 windows and A/D origin never reset."""
    out = destination / 'processed'
    with redirect_stdout(io.StringIO()):
        panel = prepare_market_data(ohlcv, summary, master)
    daily = calculate_market_indicators(panel)
    cfg = RegimeConfig(**json.loads((rule_path or root / 'configs/market_regime.json').read_text(encoding='utf-8')))
    features = prepare_regime_features(daily, panel, indices, cfg)
    regimes = classify_market_regimes(features, cfg)
    view = make_eod_view(daily, regimes, levels, cfg.min_history)
    if not (daily.n_up + daily.n_down + daily.n_flat).eq(daily.n_valid).all():
        raise ValueError('Indicator count invariant failed')
    if not daily.net_breadth_pct.dropna().between(-100, 100).all():
        raise ValueError('Breadth range failed')
    vn = levels[levels.board.eq('HOSE')].rename(columns={'tradingDate': 'trading_date', 'index_points': 'vnindex_points'})
    vn = vn[['trading_date', 'vnindex_points', 'source', 'source_file']].sort_values('trading_date')
    vb = vn.merge(daily[daily.board.eq('HOSE')][['tradingDate', 'net_breadth_pct', 'coverage_pct']].rename(columns={'tradingDate': 'trading_date'}), on='trading_date', validate='one_to_one')
    calendar = indices[['board', 'tradingDate']].sort_values(['board', 'tradingDate']).copy()
    calendar['calendar_source'], calendar['officially_verified'] = 'SSI_INDEX_OBSERVED', False
    calendar['previous_session'] = calendar.groupby('board').tradingDate.shift()
    frames = {'market_ohlcv_full.csv': ohlcv, 'securities_summary_full.csv': summary,
        'market_stock_daily.csv': panel, 'market_indicators_daily.csv': daily,
        'market_regime_features.csv': features, 'market_regimes_daily.csv': regimes,
        'market_index_returns.csv': indices, 'market_index_levels_daily.csv': levels,
        'market_eod_dashboard.csv': view, 'vnindex_daily.csv': vn, 'vnindex_net_breadth_daily.csv': vb,
        'trading_calendar.csv': calendar,
        'market_regime_summary.csv': regimes.groupby(['board', 'regime', 'classification_reason']).size().rename('sessions').reset_index()}
    for name, frame in frames.items():
        frame.to_csv(out / name, index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
    atomic_json(out / 'dashboard_data_manifest.json', {'mode': 'EOD', 'source': 'SSI REST',
        'start_date': str(panel.tradingDate.min().date()), 'end_date': str(panel.tradingDate.max().date()),
        'sessions': int(panel.tradingDate.nunique()), 'rows': len(view), 'intraday_joined': False})
    for name in ['market_indicator_methodology.json', 'market_regime_methodology.json']:
        path = out / name
        if path.exists():
            metadata = json.loads(path.read_text(encoding='utf-8'))
            metadata.update(history_sessions=int(panel.tradingDate.nunique()), rows=len(panel),
                            unknown_rows=int(panel.return_pct.isna().sum()))
            atomic_json(path, metadata)
    master.to_csv(destination / 'raw/masterdata.csv', index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
    return daily, regimes


def validate_and_build(root: Path | str, run: Path | str, allow_refresh: bool = False) -> dict:
    root, run = Path(root), Path(run)
    base = active_base(root)
    rule_path = run / 'rule_config.json'
    if not rule_path.exists():
        shutil.copy2(root / 'configs/market_regime.json', rule_path)
    inputs = [p for p in (run / 'raw').rglob('*') if p.is_file()]
    inputs += [run / name for name in ['universe_daily.csv', 'universe_audit.json', 'plan.json', 'rule_config.json'] if (run / name).exists()]
    raw_hashes = {str(p.relative_to(run)): digest(p) for p in sorted(inputs)}
    raw_manifest = run / 'raw_manifest.json'
    if raw_manifest.exists() and json.loads(raw_manifest.read_text(encoding='utf-8')) != raw_hashes:
        raise ValueError('Raw checkpoint integrity changed since validation')
    atomic_json(raw_manifest, raw_hashes)
    universe, master_new, audit, output = observations(run)
    audit.to_csv(run / 'stock_day_audit.csv', index=False, encoding='utf-8-sig')
    reasons = []
    unresolved = audit[~audit.result.isin(['VALID', 'EXPLICIT_NO_TRADE'])]
    if len(unresolved):
        reasons.append('UNRESOLVED_STOCK_DAYS')
    instrument_audit = json.loads((run / 'universe_audit.json').read_text(encoding='utf-8'))
    if instrument_audit['unresolved_instrument_types']:
        reasons.append('UNKNOWN_INSTRUMENT_TYPES')
    coverage = []
    for (board, day), group in audit.groupby(['board', 'tradingDate']):
        count = group.result.value_counts()
        coverage.append({'board': board, 'trading_date': day, 'eligible': len(group),
            'valid_prices': int(count.get('VALID', 0)), 'explicit_no_trade': int(count.get('EXPLICIT_NO_TRADE', 0)),
            'unresolved': int((~group.result.isin(['VALID', 'EXPLICIT_NO_TRADE'])).sum()),
            'price_coverage_pct': round(count.get('VALID', 0) / len(group) * 100, 4)})
    atomic_json(run / 'coverage.json', coverage)
    if not output['ohlcv']:
        atomic_json(run / 'validation.json', {'status': 'FAIL', 'reasons': reasons + ['NO_VALID_OBSERVATIONS']})
        return {'status': 'PARTIAL', 'reasons': reasons + ['NO_VALID_OBSERVATIONS'], 'coverage': coverage}
    old = normalize(pd.read_csv(base / 'processed/market_ohlcv_full.csv'), OHLC)
    zero_trade = audit[audit.result.eq('EXPLICIT_NO_TRADE')][KEYS].copy()
    if not zero_trade.empty:
        zero_trade = normalize_dates(zero_trade)
        if not old.merge(zero_trade, on=KEYS).empty:
            reasons.append('NO_TRADE_CONFLICTS_WITH_RETAINED_PRICE')
    new = normalize(pd.DataFrame(output['ohlcv']), OHLC)
    ohlcv, revisions = upsert(old, new[KEYS + OHLC + ['board_source']], OHLC, allow_refresh)
    old_summary = normalize(pd.read_csv(base / 'processed/securities_summary_full.csv'), SUMMARY)
    new_summary = normalize(pd.DataFrame(output['summary']), SUMMARY)
    summary, summary_revisions = upsert(old_summary, new_summary[KEYS + SUMMARY + ['board_source']], SUMMARY, allow_refresh)
    bad_history = ohlcv[invalid_ohlcv(ohlcv)]
    bad_history.to_csv(run / 'invalid_history.csv', index=False, encoding='utf-8-sig')
    if len(bad_history):
        reasons.append('INVALID_RETAINED_HISTORY_REQUIRES_REFRESH')
    master_all = normalize_dates(pd.read_csv(base / 'raw/masterdata.csv'))
    master_old = normalize(master_all[master_all.board.isin(BOARDS)], ['refPrice', 'ceiling', 'floor'])
    master, _ = upsert(master_old, master_new, ['refPrice', 'ceiling', 'floor'], allow_refresh)
    master = pd.concat([master, master_all[~master_all.board.isin(BOARDS)]], ignore_index=True)
    indices = normalize_dates(pd.read_csv(base / 'processed/market_index_returns.csv'))
    levels = normalize_dates(pd.read_csv(base / 'processed/market_index_levels_daily.csv'))
    source_dates, incoming_indices, incoming_levels = {}, [], []
    for board, code in BOARDS.items():
        paths = sorted((run / 'raw/indices').glob(f'{board}_page*.json'))
        rows = []
        for path in paths:
            rows.extend(response_records(json.loads(path.read_text(encoding='utf-8'))['response']))
        if not rows:
            reasons.append('MISSING_INDEX_' + board); continue
        frame = normalize_dates(pd.DataFrame(rows))
        frame = frame.drop_duplicates()
        if not frame.symbol.eq(code).all() or frame.tradingDate.duplicated().any():
            raise ValueError('Invalid index calendar')
        source_dates[board] = set(frame.tradingDate.dt.strftime('%Y-%m-%d'))
        for row in frame.itertuples(index=False):
            points, ret = float(row.close), float(row.priceChangePercentage)
            if not np.isfinite([points, ret]).all() or points <= 0:
                raise ValueError('Invalid index observation')
            incoming_indices.append({'board': board, 'tradingDate': row.tradingDate,
                'index_symbol': code, 'index_points': points, 'index_return_pct': ret})
            incoming_levels.append({'board': board, 'tradingDate': row.tradingDate,
                'index_symbol': code, 'index_points': points, 'source': 'SSI_REST_EOD',
                'source_file': run.name + '/' + board + '_page1.json'})
    expected_days = set(universe.tradingDate.dt.strftime('%Y-%m-%d'))
    plan_path = run / 'plan.json'
    if plan_path.exists():
        planned = set(json.loads(plan_path.read_text(encoding='utf-8'))['expected_sessions'])
        if not planned.issubset(expected_days):
            reasons.append('MISSING_EXPECTED_MASTERDATA_DATES')
    for board in BOARDS:
        if source_dates.get(board, set()) != expected_days:
            reasons.append('INCOMPLETE_INDEX_CALENDAR_' + board)
        if set(universe.loc[universe.board.eq(board), 'tradingDate'].dt.strftime('%Y-%m-%d')) != expected_days:
            reasons.append('MISSING_UNIVERSE_BOARD_DATES_' + board)
    # New index source records are versioned alongside the CSVs that refer to them.
    for target_name, incoming in [('indices', incoming_indices), ('levels', incoming_levels)]:
        old_frame = indices if target_name == 'indices' else levels
        new_frame = pd.DataFrame(incoming)
        if new_frame.empty:
            continue
        keys = ['board', 'tradingDate']
        keep = old_frame.merge(new_frame[keys], on=keys, how='left', indicator=True)
        combined = pd.concat([keep.loc[keep._merge.eq('left_only'), old_frame.columns], new_frame], ignore_index=True).sort_values(keys)
        if target_name == 'indices': indices = combined
        else: levels = combined
    candidate = root / 'data/eod_sync/candidates' / (run.name + '_' + uuid.uuid4().hex[:10])
    shutil.copytree(base / 'processed', candidate / 'processed')
    (candidate / 'raw').mkdir(parents=True)
    if (base / 'raw/regime_indices').exists():
        shutil.copytree(base / 'raw/regime_indices', candidate / 'raw/regime_indices')
    shutil.copytree(run / 'raw/indices', candidate / 'raw/regime_indices' / run.name, dirs_exist_ok=True)
    # Keep the sector mapping of old symbols fixed; append genuinely new stock identities.
    old_catalog = pd.read_csv(candidate / 'processed/stock_universe.csv', dtype=str)
    current_catalog = pd.read_csv(run / 'raw/catalog.csv', dtype=str)
    additions = current_catalog[current_catalog.stockType.eq('Stock') & ~current_catalog.symbol.isin(old_catalog.symbol)]
    pd.concat([old_catalog, additions], ignore_index=True).drop_duplicates('symbol').to_csv(candidate / 'processed/stock_universe.csv', index=False, encoding='utf-8-sig')
    daily, regimes = recalculate(root, candidate, ohlcv, summary, master, indices, levels, rule_path)
    recent = daily[daily.tradingDate.isin(universe.tradingDate)]
    if recent.coverage_pct.lt(95).any(): reasons.append('RETURN_COVERAGE_BELOW_EXISTING_THRESHOLD')
    available = str(ohlcv.tradingDate.max().date())
    report = {'status': 'PARTIAL' if reasons else 'PASS', 'reasons': sorted(set(reasons)),
        'latest_available_trading_date': available, 'new_valid_stock_days': len(new),
        'historical_ohlcv_revisions': revisions, 'historical_summary_revisions': summary_revisions,
        'invalid_retained_history': len(bad_history), 'coverage': coverage,
        'candidate': str(candidate.relative_to(root)), 'input_run': str(run.relative_to(root)),
        'formula_sha256': {name: digest(Path(__file__).resolve().parents[2] / name) for name in ['src/market_indicators.py', 'src/market_regime_classifier.py']},
        'regime_config_sha256': digest(rule_path),
        'limitations': ['Empty responses are not proof of suspension or no trades.',
            'Legacy history retains its original survivorship/observed-universe limitations.',
            'SSI endpoints provide no exchange completeness/finality flag.'],
        'output_sha256': {str(p.relative_to(candidate)): digest(p) for p in sorted((candidate / 'processed').glob('*.csv'))}}
    atomic_json(candidate / 'manifest.json', report)
    atomic_json(run / 'validation.json', report)
    if reasons:
        return {'status': 'PARTIAL', 'latest_available_trading_date': available, 'coverage': coverage,
            'reasons': report['reasons'], 'candidate': report['candidate']}
    release = root / 'data/eod_sync/releases' / candidate.name
    release.parent.mkdir(parents=True, exist_ok=True)
    candidate.replace(release)
    atomic_json(release / 'manifest.json', dict(report, release=str(release.relative_to(root))))
    # Pointer is the only commit point. Interrupted staging never changes active data.
    atomic_json(root / 'data/eod_sync/active.json', {'release': str(release.relative_to(root)),
        'latest_synced_trading_date': available, 'committed_at': datetime.now(timezone.utc).isoformat()})
    return {'status': 'UP_TO_DATE', 'latest_synced_trading_date': available,
        'latest_available_trading_date': available, 'coverage': coverage, 'release': str(release.relative_to(root))}
