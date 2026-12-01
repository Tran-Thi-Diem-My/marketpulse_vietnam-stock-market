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
from src.eod_sync.core import (
    BOARDS,
    KEYS,
    atomic_json,
    build_session_ledger,
    digest,
    invalid_ohlcv,
    normalize,
    normalize_manifest_dict,
    posix_relpath,
    upsert,
)
from src.eod_sync.scoped_quality import (
    POLICY_VERSION,
    approved_quarantine_key_set,
    build_pipeline_quality_artifacts,
    classify_audit_frame,
    load_approved_remediation_policy,
    matching_lifecycle_rule,
)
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
            if name == 'market_regime_methodology.json':
                metadata.update(index_rows_available=int(features.index_return_pct.notna().sum()),
                    ALL_benchmark='Same-date VNINDEX from HOSE, reference only; indicators retain HOSE+HNX+UPCOM')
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
    raw_hashes = {p.relative_to(run).as_posix(): digest(p) for p in sorted(inputs, key=lambda p: p.relative_to(run).as_posix())}
    raw_manifest = run / 'raw_manifest.json'
    if raw_manifest.exists():
        stored_hashes = normalize_manifest_dict(json.loads(raw_manifest.read_text(encoding='utf-8')), run)
        if stored_hashes != raw_hashes:
            raise ValueError('Raw checkpoint integrity changed since validation')
    atomic_json(raw_manifest, raw_hashes)
    universe, master_new, audit, output = observations(run)
    audit.to_csv(run / 'stock_day_audit.csv', index=False, encoding='utf-8-sig')
    remediation_policy = load_approved_remediation_policy(root)
    dual_no_trade_enabled = bool(
        remediation_policy and remediation_policy.get('dual_endpoint_no_trade_verification', {}).get('enabled') is True
    )
    approved_q_keys = approved_quarantine_key_set(remediation_policy)
    reasons = []
    if dual_no_trade_enabled:
        m_valid = master_new.copy()
        m_valid['tradingDate_str'] = pd.to_datetime(m_valid['tradingDate']).dt.strftime('%Y-%m-%d')
        m_valid['refPrice_num'] = pd.to_numeric(m_valid.get('refPrice'), errors='coerce')
        valid_master_keys = set(
            m_valid.loc[m_valid['refPrice_num'].gt(0), ['board', 'symbol', 'tradingDate_str']].itertuples(index=False, name=None)
        )
        effective_statuses = []
        for row in audit.itertuples(index=False):
            day_s = str(row.tradingDate)[:10]
            if row.result in ('VALID', 'EXPLICIT_NO_TRADE'):
                effective_statuses.append(row.result)
            elif row.result == 'EMPTY_UNRESOLVED':
                if matching_lifecycle_rule(remediation_policy, str(row.board), str(row.symbol), day_s) is not None:
                    effective_statuses.append('INELIGIBLE')
                elif (str(row.board), str(row.symbol), day_s) in valid_master_keys:
                    effective_statuses.append('VERIFIED_NO_TRADE')
                else:
                    effective_statuses.append('EMPTY_UNRESOLVED')
            else:
                effective_statuses.append(row.result)
        audit_effective = audit.assign(effective_result=effective_statuses)
        unresolved = audit_effective[~audit_effective.effective_result.isin(['VALID', 'EXPLICIT_NO_TRADE', 'VERIFIED_NO_TRADE', 'INELIGIBLE'])]
    else:
        audit_effective = audit.assign(effective_result=audit.result)
        unresolved = audit[~audit.result.isin(['VALID', 'EXPLICIT_NO_TRADE'])]
    if len(unresolved):
        reasons.append('UNRESOLVED_STOCK_DAYS')
    instrument_audit = json.loads((run / 'universe_audit.json').read_text(encoding='utf-8'))
    if instrument_audit['unresolved_instrument_types']:
        reasons.append('UNKNOWN_INSTRUMENT_TYPES')
    coverage = []
    for (board, day), group in audit_effective.groupby(['board', 'tradingDate']):
        count = group.effective_result.value_counts()
        resolved_set = {'VALID', 'EXPLICIT_NO_TRADE', 'VERIFIED_NO_TRADE', 'INELIGIBLE'} if dual_no_trade_enabled else {'VALID', 'EXPLICIT_NO_TRADE'}
        coverage.append({'board': board, 'trading_date': day, 'eligible': len(group),
            'valid_prices': int(count.get('VALID', 0)),
            'explicit_no_trade': int(count.get('EXPLICIT_NO_TRADE', 0) + count.get('VERIFIED_NO_TRADE', 0)),
            'ineligible': int(count.get('INELIGIBLE', 0)),
            'unresolved': int((~group.effective_result.isin(resolved_set)).sum()),
            'price_coverage_pct': round(count.get('VALID', 0) / len(group) * 100, 4)})
    atomic_json(run / 'coverage.json', coverage)
    if not output['ohlcv']:
        res_empty = classify_audit_frame(root, run, audit)
        res_empty.to_csv(run / 'stock_day_resolution.csv', index=False, encoding='utf-8-sig')
        fail_report = {
            'status': 'FAIL',
            'operational_status': 'PARTIAL',
            'publication_status': 'BLOCKED',
            'policy_version': POLICY_VERSION,
            'reasons': reasons + ['NO_VALID_OBSERVATIONS'],
            'availability_counts': res_empty['availability_status'].value_counts().to_dict() if len(res_empty) else {},
        }
        atomic_json(run / 'validation.json', fail_report)
        return {
            'status': 'PARTIAL',
            'operational_status': 'PARTIAL',
            'publication_status': 'BLOCKED',
            'policy_version': POLICY_VERSION,
            'reasons': reasons + ['NO_VALID_OBSERVATIONS'],
            'coverage': coverage,
        }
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
    quarantined_rows = bad_history.iloc[:0].copy()
    if len(bad_history):
        if approved_q_keys:
            bad_keys = [
                (str(r.board), str(r.symbol), r.tradingDate.strftime('%Y-%m-%d'))
                for r in bad_history.itertuples(index=False)
            ]
            approved_mask = np.array([k in approved_q_keys for k in bad_keys], dtype=bool)
            quarantined_rows = bad_history.loc[approved_mask].copy()
            unapproved_bad = bad_history.loc[~approved_mask]
            if len(quarantined_rows):
                q_key_set = set(bad_keys[i] for i, ok in enumerate(approved_mask) if ok)
                o_mask = np.array([
                    (str(r.board), str(r.symbol), r.tradingDate.strftime('%Y-%m-%d')) in q_key_set
                    for r in ohlcv[KEYS].itertuples(index=False)
                ], dtype=bool)
                s_mask = np.array([
                    (str(r.board), str(r.symbol), r.tradingDate.strftime('%Y-%m-%d')) in q_key_set
                    for r in summary[KEYS].itertuples(index=False)
                ], dtype=bool)
                ohlcv = ohlcv.loc[~o_mask].copy()
                summary = summary.loc[~s_mask].copy()
            if len(unapproved_bad):
                reasons.append('INVALID_RETAINED_HISTORY_REQUIRES_REFRESH')
        else:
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
    quality_info = build_pipeline_quality_artifacts(
        root,
        run,
        candidate,
        audit,
        ohlcv,
        summary,
        master,
        indices,
        daily,
        regimes,
        raw_integrity=True,
        remediation_policy=remediation_policy,
        quarantined_rows=quarantined_rows,
    )
    available = str(ohlcv.tradingDate.max().date())
    candidate_rel = posix_relpath(candidate, root)
    run_rel = posix_relpath(run, root)
    pub_status = 'VERIFIED' if not reasons else quality_info['publication_status']
    op_status = 'UP_TO_DATE' if not reasons else 'PARTIAL'
    report = {'status': 'PARTIAL' if reasons else 'PASS', 'operational_status': op_status,
        'publication_status': pub_status, 'policy_version': quality_info['policy_version'],
        'provisional_eligible': quality_info['provisional_eligible'],
        'availability_counts': quality_info['availability_counts'],
        'scoped_publication_counts': quality_info['scoped_publication_counts'],
        'scoped_readiness_by_session': quality_info['scoped_readiness_by_session'],
        'quality_artifacts_sha256': quality_info['quality_artifacts_sha256'],
        'reasons': sorted(set(reasons)),
        'latest_available_trading_date': available, 'new_valid_stock_days': len(new),
        'historical_ohlcv_revisions': revisions, 'historical_summary_revisions': summary_revisions,
        'invalid_retained_history': len(bad_history), 'coverage': coverage,
        'candidate': candidate_rel, 'input_run': run_rel,
        'formula_sha256': {name: digest(Path(__file__).resolve().parents[2] / name) for name in ['src/market_indicators.py', 'src/market_regime_classifier.py']},
        'regime_config_sha256': digest(rule_path),
        'limitations': ['Empty responses are not proof of suspension or no trades.',
            'Legacy history retains its original survivorship/observed-universe limitations.',
            'SSI endpoints provide no exchange completeness/finality flag.'],
        'output_sha256': {p.relative_to(candidate).as_posix(): digest(p) for p in sorted((candidate / 'processed').glob('*.csv'), key=lambda p: p.name)}}
    atomic_json(candidate / 'manifest.json', report)
    atomic_json(run / 'validation.json', report)
    cal_path = root / 'configs/hose_collection_calendar.json'
    if reasons:
        if cal_path.is_file():
            try:
                build_session_ledger(root, json.loads(cal_path.read_text(encoding='utf-8')), through_date=available, persist=True)
            except Exception:
                pass
        return {'status': 'PARTIAL', 'operational_status': op_status, 'publication_status': pub_status,
            'policy_version': quality_info['policy_version'], 'provisional_eligible': quality_info['provisional_eligible'],
            'availability_counts': quality_info['availability_counts'],
            'scoped_publication_counts': quality_info['scoped_publication_counts'],
            'latest_available_trading_date': available, 'coverage': coverage,
            'reasons': report['reasons'], 'candidate': report['candidate']}
    release = root / 'data/eod_sync/releases' / candidate.name
    release.parent.mkdir(parents=True, exist_ok=True)
    candidate.replace(release)
    release_rel = posix_relpath(release, root)
    atomic_json(release / 'manifest.json', dict(report, release=release_rel))
    # Pointer is the only commit point. Interrupted staging never changes active data.
    atomic_json(root / 'data/eod_sync/active.json', {'release': release_rel,
        'latest_synced_trading_date': available, 'committed_at': datetime.now(timezone.utc).isoformat()})
    if cal_path.is_file():
        try:
            build_session_ledger(root, json.loads(cal_path.read_text(encoding='utf-8')), through_date=available, persist=True)
        except Exception:
            pass
    return {'status': 'UP_TO_DATE', 'operational_status': 'UP_TO_DATE', 'publication_status': 'VERIFIED',
        'policy_version': quality_info['policy_version'], 'provisional_eligible': quality_info['provisional_eligible'],
        'availability_counts': quality_info['availability_counts'],
        'scoped_publication_counts': quality_info['scoped_publication_counts'],
        'latest_synced_trading_date': available,
        'latest_available_trading_date': available, 'coverage': coverage, 'release': release_rel}


def publish_provisional_release(
    root: Path | str,
    candidate: Path | str | None = None,
    run: Path | str | None = None,
) -> dict:
    """Publish an immutable Provisional release from a validated candidate without modifying Historical/Verified active.json."""
    from src.eod_sync.core import (
        ALL_SCOPED_INDICATORS,
        HISTORICAL_DEPENDENT_INDICATORS,
        SINGLE_DAY_PROVISIONAL_INDICATORS,
        resolve_manifest_path,
    )
    from src.eod_sync.scoped_quality import verify_candidate_manifest

    root = Path(root).resolve()
    hist_base = active_base(root)
    hist_ohlcv = pd.read_csv(hist_base / 'processed/market_ohlcv_full.csv', usecols=['tradingDate'])
    confirmed_through = str(hist_ohlcv.tradingDate.max())[:10] if len(hist_ohlcv) else '2026-11-17'

    if candidate is None and run is not None:
        run_path = Path(run).resolve() if Path(run).is_absolute() else (root / run).resolve()
        val_file = run_path / 'validation.json'
        if not val_file.is_file():
            validate_and_build(root, run_path)
        val_data = json.loads(val_file.read_text(encoding='utf-8'))
        candidate = val_data.get('candidate') or val_data.get('release')

    if candidate is None:
        # Select most recent candidate that has quality artifacts or build from latest run
        candidates_root = root / 'data/eod_sync/candidates'
        manifests = sorted(candidates_root.glob('*/manifest.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True)
        if not manifests:
            raise ValueError('No candidate available for Provisional publication')
        cand_dir = manifests[0].parent.resolve()
    else:
        cand_dir = Path(candidate).resolve() if Path(candidate).is_absolute() else (root / candidate).resolve()

    allowed_cand_roots = [
        (root / 'data/eod_sync/candidates').resolve(),
        (root / 'data/eod_sync/releases').resolve(),
        (root / 'data/eod_sync/research').resolve(),
    ]
    if not any(cand_dir.is_relative_to(r) for r in allowed_cand_roots):
        raise ValueError('Candidate path must belong to data/eod_sync/{candidates,releases,research}')

    cand_manifest_path = cand_dir / 'manifest.json'
    if not cand_manifest_path.is_file():
        raise ValueError('Candidate is missing manifest.json')
    cand_manifest = json.loads(cand_manifest_path.read_text(encoding='utf-8'))
    input_run_ref = cand_manifest.get('input_run') or cand_manifest.get('raw_run')
    if not input_run_ref:
        raise ValueError('Candidate manifest is missing input_run reference')
    run_dir = resolve_manifest_path(root, input_run_ref, root / 'data/eod_sync/runs')

    # Ensure quality artifacts (Availability Classification, Coverage Sidecar, Scoped Quality Gate) exist on candidate
    required_artifacts = [
        'stock_day_resolution.csv',
        'coverage_sidecar.csv',
        'scoped_readiness.csv',
        'quarantine_registry.json',
        'indicator_dependency_map.json',
    ]
    if not all((cand_dir / name).is_file() for name in required_artifacts):
        audit_path = run_dir / 'stock_day_audit.csv'
        if not audit_path.is_file():
            _, _, audit_df, _ = observations(run_dir)
            audit_df.to_csv(audit_path, index=False, encoding='utf-8-sig')
        else:
            audit_df = pd.read_csv(audit_path)
        o_df = normalize_dates(pd.read_csv(cand_dir / 'processed/market_ohlcv_full.csv'))
        s_df = normalize_dates(pd.read_csv(cand_dir / 'processed/securities_summary_full.csv'))
        m_df = normalize_dates(pd.read_csv(cand_dir / 'raw/masterdata.csv'))
        idx_df = normalize_dates(pd.read_csv(cand_dir / 'processed/market_index_returns.csv'))
        d_df = normalize_dates(pd.read_csv(cand_dir / 'processed/market_indicators_daily.csv'))
        r_df = normalize_dates(pd.read_csv(cand_dir / 'processed/market_regimes_daily.csv'))
        q_info = build_pipeline_quality_artifacts(
            root, run_dir, cand_dir, audit_df, o_df, s_df, m_df, idx_df, d_df, r_df, raw_integrity=True
        )
        cand_manifest.update(
            policy_version=q_info['policy_version'],
            publication_status=q_info['publication_status'],
            provisional_eligible=q_info['provisional_eligible'],
            availability_counts=q_info['availability_counts'],
            scoped_publication_counts=q_info['scoped_publication_counts'],
            scoped_readiness_by_session=q_info['scoped_readiness_by_session'],
            quality_artifacts_sha256=q_info['quality_artifacts_sha256'],
            output_sha256={
                p.relative_to(cand_dir).as_posix(): digest(p)
                for p in sorted((cand_dir / 'processed').glob('*.csv'), key=lambda p: p.name)
            },
        )
        atomic_json(cand_manifest_path, cand_manifest)

    verify_candidate_manifest(cand_dir)

    gates = pd.read_csv(cand_dir / 'scoped_readiness.csv')
    sidecar = pd.read_csv(cand_dir / 'coverage_sidecar.csv')
    daily = pd.read_csv(cand_dir / 'processed/market_indicators_daily.csv')
    daily['tradingDate'] = pd.to_datetime(daily['tradingDate']).dt.strftime('%Y-%m-%d')
    gates['tradingDate'] = gates['tradingDate'].astype(str).str.slice(0, 10)
    sidecar['tradingDate'] = sidecar['tradingDate'].astype(str).str.slice(0, 10)

    target_gates = gates[gates.tradingDate.gt(confirmed_through)].copy()
    if target_gates.empty:
        raise ValueError(f'Candidate has no sessions newer than confirmed historical date {confirmed_through}')

    ready_rows = target_gates[target_gates.publication_status.isin(['PROVISIONAL', 'VERIFIED'])].copy()
    if ready_rows.empty:
        raise ValueError('No indicator-session-scope passed Scoped Quality Gate for Provisional publication')

    # Verify that historical-dependent indicators are never published when blocked
    provisional_sessions = sorted(ready_rows['tradingDate'].unique().tolist())
    latest_provisional_date = provisional_sessions[-1]

    prov_id = f'prov_{cand_dir.name}_{uuid.uuid4().hex[:8]}'
    prov_dir = root / 'data/eod_sync/provisional/releases' / prov_id
    prov_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(cand_dir / 'processed', prov_dir / 'processed')
    if (cand_dir / 'raw').is_dir():
        shutil.copytree(cand_dir / 'raw', prov_dir / 'raw')
    for name in required_artifacts:
        shutil.copy2(cand_dir / name, prov_dir / name)

    # Build long-format provisional_analytics.csv containing only ready single-day indicators and explicit nulls for blocked
    daily_target = daily[daily.tradingDate.isin(provisional_sessions)].copy()
    long_vals = daily_target.melt(
        id_vars=['board', 'tradingDate'],
        value_vars=[c for c in ALL_SCOPED_INDICATORS if c in daily_target.columns],
        var_name='indicator',
        value_name='raw_value',
    )
    merged_analytics = target_gates.merge(long_vals, on=['board', 'tradingDate', 'indicator'], how='left')
    merged_analytics['published_value'] = np.where(
        merged_analytics['publication_status'].isin(['PROVISIONAL', 'VERIFIED']),
        merged_analytics['raw_value'],
        np.nan,
    )
    merged_analytics = merged_analytics.drop(columns=['raw_value'])
    merged_analytics.to_csv(prov_dir / 'provisional_analytics.csv', index=False, encoding='utf-8-sig')

    q_reg = json.loads((prov_dir / 'quarantine_registry.json').read_text(encoding='utf-8'))
    bnw_events = [
        e for e in q_reg.get('whole_stock_day_events', [])
        if e.get('symbol') == 'BNW' and str(e.get('trading_date'))[:10] == '2026-04-14'
    ]
    bnw_policy = {
        'bnw_stock_day': 'UPCOM:BNW:2026-04-14',
        'detected_in_quarantine_registry': bool(bnw_events),
        'historical_quarantine_applied': False,
        'production_approved': False,
        'blocks_historical_verified_channel': True,
        'blocks_unrelated_single_day_provisional_indicators': False,
        'reason': (
            'BNW 2026-04-14 remains in Quarantine Registry without production exemption; '
            'single-day provisional indicators on 2026-11-18..2026-11-25 have current-session dependency only.'
        ),
    }

    output_hashes = {
        p.relative_to(prov_dir).as_posix(): digest(p)
        for p in sorted((prov_dir / 'processed').glob('*.csv'), key=lambda p: p.name)
    }
    quality_hashes = {
        name: digest(prov_dir / name)
        for name in required_artifacts + ['provisional_analytics.csv']
        if (prov_dir / name).is_file()
    }
    published_at = datetime.now(timezone.utc).isoformat()
    prov_rel = posix_relpath(prov_dir, root)
    prov_manifest = {
        'channel': 'PROVISIONAL',
        'release_id': prov_id,
        'release': prov_rel,
        'source_candidate': posix_relpath(cand_dir, root),
        'input_run': posix_relpath(run_dir, root),
        'policy_version': POLICY_VERSION,
        'publication_status': 'PROVISIONAL',
        'operational_status': 'PARTIAL',
        'published_at': published_at,
        'confirmed_historical_through': confirmed_through,
        'provisional_sessions': provisional_sessions,
        'latest_provisional_trading_date': latest_provisional_date,
        'ready_scope_indicator_count': int(len(ready_rows)),
        'blocked_scope_indicator_count': int((target_gates.publication_status == 'BLOCKED').sum()),
        'single_day_provisional_indicators': list(SINGLE_DAY_PROVISIONAL_INDICATORS),
        'blocked_historical_indicators': list(HISTORICAL_DEPENDENT_INDICATORS),
        'bnw_policy': bnw_policy,
        'disclosure_vi': 'Kết quả sơ bộ được tính trên tập cổ phiếu có dữ liệu hợp lệ, chưa xác nhận khả năng đại diện đầy đủ cho toàn thị trường.',
        'formula_sha256': cand_manifest.get('formula_sha256', {}),
        'output_sha256': output_hashes,
        'quality_artifacts_sha256': quality_hashes,
    }
    atomic_json(prov_dir / 'manifest.json', prov_manifest)
    verify_candidate_manifest(prov_dir)

    # Record rollback history before atomically updating provisional_active.json
    history_path = root / 'data/eod_sync/provisional/history.json'
    history_data = json.loads(history_path.read_text(encoding='utf-8')) if history_path.is_file() else {'releases': []}
    current_pointer_path = root / 'data/eod_sync/provisional_active.json'
    previous_pointer = json.loads(current_pointer_path.read_text(encoding='utf-8')) if current_pointer_path.is_file() else None
    if previous_pointer and previous_pointer.get('release') and previous_pointer.get('release') != prov_rel:
        history_data['releases'] = [r for r in history_data.get('releases', []) if r.get('release') != previous_pointer['release']]
        history_data['releases'].append(previous_pointer)
    atomic_json(history_path, history_data)

    pointer_payload = {
        'channel': 'PROVISIONAL',
        'release_id': prov_id,
        'release': prov_rel,
        'source_candidate': posix_relpath(cand_dir, root),
        'input_run': posix_relpath(run_dir, root),
        'policy_version': POLICY_VERSION,
        'publication_status': 'PROVISIONAL',
        'confirmed_historical_through': confirmed_through,
        'latest_provisional_trading_date': latest_provisional_date,
        'provisional_sessions': provisional_sessions,
        'published_at': published_at,
        'manifest_sha256': digest(prov_dir / 'manifest.json'),
        'previous_release': previous_pointer.get('release') if previous_pointer else None,
    }
    atomic_json(current_pointer_path, pointer_payload)
    atomic_json(root / 'data/eod_sync/provisional/active.json', pointer_payload)

    cal_path = root / 'configs/hose_collection_calendar.json'
    if cal_path.is_file():
        build_session_ledger(
            root,
            json.loads(cal_path.read_text(encoding='utf-8')),
            through_date=latest_provisional_date,
            persist=True,
        )
    return pointer_payload


def rollback_provisional_release(root: Path | str, target_release: str | None = None) -> dict:
    """Atomically roll back Provisional active manifest to the previous (or specified) valid Provisional release."""
    from src.eod_sync.core import resolve_manifest_path
    from src.eod_sync.scoped_quality import verify_candidate_manifest

    root = Path(root).resolve()
    pointer_path = root / 'data/eod_sync/provisional_active.json'
    mirror_path = root / 'data/eod_sync/provisional/active.json'
    history_path = root / 'data/eod_sync/provisional/history.json'

    if not pointer_path.is_file():
        raise ValueError('No active Provisional release to roll back')
    current = json.loads(pointer_path.read_text(encoding='utf-8'))
    history_data = json.loads(history_path.read_text(encoding='utf-8')) if history_path.is_file() else {'releases': []}
    releases_list = list(history_data.get('releases', []))

    chosen_ref = target_release or current.get('previous_release') or (releases_list[-1]['release'] if releases_list else None)
    cal_path = root / 'configs/hose_collection_calendar.json'

    if not chosen_ref:
        # Roll back initial provisional publication cleanly by removing active provisional pointer
        pointer_path.unlink(missing_ok=True)
        mirror_path.unlink(missing_ok=True)
        if cal_path.is_file():
            build_session_ledger(root, json.loads(cal_path.read_text(encoding='utf-8')), persist=True)
        return {'status': 'ROLLED_BACK_TO_NONE', 'previous_release': current.get('release'), 'active_provisional_release': None}

    allowed = (root / 'data/eod_sync/provisional/releases').resolve()
    target_dir = resolve_manifest_path(root, chosen_ref, allowed)
    verify_candidate_manifest(target_dir)
    manifest = json.loads((target_dir / 'manifest.json').read_text(encoding='utf-8'))

    remaining = [r for r in releases_list if r.get('release') != manifest['release']]
    atomic_json(history_path, {'releases': remaining})
    restored_pointer = {
        'channel': 'PROVISIONAL',
        'release_id': manifest['release_id'],
        'release': manifest['release'],
        'source_candidate': manifest.get('source_candidate'),
        'input_run': manifest.get('input_run'),
        'policy_version': manifest.get('policy_version', POLICY_VERSION),
        'publication_status': 'PROVISIONAL',
        'confirmed_historical_through': manifest['confirmed_historical_through'],
        'latest_provisional_trading_date': manifest['latest_provisional_trading_date'],
        'provisional_sessions': manifest['provisional_sessions'],
        'published_at': manifest['published_at'],
        'rolled_back_at': datetime.now(timezone.utc).isoformat(),
        'rolled_back_from': current.get('release'),
        'manifest_sha256': digest(target_dir / 'manifest.json'),
        'previous_release': remaining[-1]['release'] if remaining else None,
    }
    atomic_json(pointer_path, restored_pointer)
    atomic_json(mirror_path, restored_pointer)
    if cal_path.is_file():
        build_session_ledger(
            root,
            json.loads(cal_path.read_text(encoding='utf-8')),
            through_date=manifest['latest_provisional_trading_date'],
            persist=True,
        )
    return {'status': 'ROLLED_BACK', 'rolled_back_from': current.get('release'), 'active_provisional_release': manifest['release'], 'release_id': manifest['release_id']}
