import hashlib
import json
import os
import re
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
from collections.abc import Iterable, Iterator

import numpy as np
import pandas as pd
from src.eod_history import normalize_dates, deduplicate_analysis_records, response_records

VN = ZoneInfo('Asia/Ho_Chi_Minh')
KEYS = ['board', 'symbol', 'tradingDate']
BOARDS = {'HOSE': 'VNINDEX', 'HNX': 'HNXINDEX', 'UPCOM': 'UPCOMINDEX'}
EXPECTED_SOURCES = ['catalog', 'masterdata', 'ohlcv', 'summary', 'index']
POLICY_VERSION = 'EOD_QUALITY_1C_V1'
SINGLE_DAY_PROVISIONAL_INDICATORS = [
    'net_breadth_pct',
    'median_return_pct',
    'ew_return_pct',
    'ad_ratio',
    'avg_absolute_return_pct',
    'up_down_value_ratio',
    'return_dispersion_pct',
]
HISTORICAL_DEPENDENT_INDICATORS = ['net_breadth_ma5', 'ad_line', 'market_regime']
ALL_SCOPED_INDICATORS = SINGLE_DAY_PROVISIONAL_INDICATORS + HISTORICAL_DEPENDENT_INDICATORS
SESSION_STATUSES = (
    'NON_TRADING_DAY',
    'MISSING',
    'PARTIAL',
    'COLLECTED',
    'VALIDATION_FAILED',
    'VALIDATED',
    'PUBLISHED',
)


def atomic_json(path: Path | str, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False, default=str)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def posix_relpath(path: Path | str, root: Path | str) -> str:
    """Return a canonical POSIX relative path inside root; reject escapes."""
    resolved_root = Path(root).resolve()
    resolved_path = Path(path).resolve()
    if not resolved_path.is_relative_to(resolved_root):
        raise ValueError(f'Path escapes allowed root: {path}')
    return resolved_path.relative_to(resolved_root).as_posix()


def normalize_posix_ref(raw_ref: str | Path) -> str:
    """Normalize a manifest path reference (including legacy Windows backslashes) to safe POSIX form."""
    if not isinstance(raw_ref, (str, Path)):
        raise ValueError('Manifest path reference must be a string or Path')
    text = str(raw_ref).strip()
    if not text:
        raise ValueError('Empty manifest path reference')
    if re.match(r'^[A-Za-z]:', text) or text.startswith(('/', '\\')):
        raise ValueError(f'Absolute or drive-qualified path is forbidden in manifest: {text}')
    normalized = text.replace('\\', '/')
    parts = [part for part in normalized.split('/') if part not in ('', '.')]
    if not parts or any(part == '..' for part in parts):
        raise ValueError(f'Path traversal is forbidden in manifest: {text}')
    return '/'.join(parts)


def resolve_manifest_path(root: Path | str, raw_ref: str | Path, allowed_root: Path | str | None = None) -> Path:
    """Resolve a POSIX or legacy Windows relative reference strictly inside allowed_root."""
    base = Path(root).resolve()
    allowed = Path(allowed_root).resolve() if allowed_root is not None else base
    rel_posix = normalize_posix_ref(raw_ref)
    candidate = (base / Path(*rel_posix.split('/'))).resolve()
    if not candidate.is_relative_to(allowed):
        raise ValueError(f'Resolved manifest path escapes allowed directory: {raw_ref}')
    return candidate


def normalize_manifest_dict(mapping: dict, base_dir: Path | str | None = None) -> dict[str, str]:
    """Normalize manifest dictionary keys from legacy Windows backslashes to POSIX relative keys."""
    if not isinstance(mapping, dict):
        raise ValueError('Manifest hash mapping must be a JSON object')
    normalized: dict[str, str] = {}
    for raw_key, digest_val in mapping.items():
        if base_dir is not None:
            resolved = resolve_manifest_path(base_dir, raw_key, base_dir)
            posix_key = posix_relpath(resolved, base_dir)
        else:
            posix_key = normalize_posix_ref(raw_key)
        if posix_key in normalized and normalized[posix_key] != digest_val:
            raise ValueError(f'Conflicting normalized manifest key: {posix_key}')
        normalized[posix_key] = str(digest_val)
    return dict(sorted(normalized.items()))


@contextmanager
def exclusive_lock(path: Path | str) -> Iterator[None]:
    """OS-owned byte lock: crash/reboot releases it without unsafe PID deletion."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open('a+b')
    stream.seek(0, 2)
    if stream.tell() == 0:
        stream.write(b'0'); stream.flush()
    stream.seek(0)
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        stream.close()
        raise BlockingIOError('Another EOD synchronization owns the lock') from exc
    try:
        yield
    finally:
        stream.seek(0)
        if os.name == 'nt':
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        stream.close()


def validate_calendar(calendar: dict) -> dict:
    """Validate bounded exchange calendar structure and holiday/trading invariants."""
    if not isinstance(calendar, dict):
        raise ValueError('CALENDAR_INVALID: calendar must be a JSON object')
    for required in ('valid_from', 'valid_through', 'trading_dates'):
        if required not in calendar:
            raise ValueError(f'CALENDAR_INVALID: missing required field {required}')
    valid_from = str(calendar['valid_from'])[:10]
    valid_through = str(calendar['valid_through'])[:10]
    datetime.strptime(valid_from, '%Y-%m-%d')
    datetime.strptime(valid_through, '%Y-%m-%d')
    if valid_from > valid_through:
        raise ValueError('CALENDAR_INVALID: valid_from exceeds valid_through')
    trading = {str(d)[:10] for d in calendar.get('trading_dates', [])}
    closed = {str(d)[:10] for d in calendar.get('closed_dates', [])}
    overlap = sorted(trading & closed)
    if overlap:
        raise ValueError(f'CALENDAR_INVALID: dates cannot be both trading and closed: {overlap}')
    for day in sorted(trading):
        dt = datetime.strptime(day, '%Y-%m-%d').date()
        if dt.weekday() >= 5:
            raise ValueError(f'CALENDAR_INVALID: weekend date declared as trading day: {day}')
    return calendar


def calendar_day_status(day: str, calendar: dict) -> str:
    """Classify a single YYYY-MM-DD date within the bounded verified calendar; fail closed outside bounds."""
    validate_calendar(calendar)
    text = str(day)[:10]
    dt = datetime.strptime(text, '%Y-%m-%d').date()
    if not (calendar['valid_from'] <= text <= calendar['valid_through']):
        raise ValueError(
            f"CALENDAR_COVERAGE_UNKNOWN: date {text} is outside verified exchange calendar "
            f"[{calendar['valid_from']}..{calendar['valid_through']}]; extend verified exchange calendar"
        )
    closed = set(calendar.get('closed_dates', []))
    trading = set(calendar.get('trading_dates', []))
    if text in closed or dt.weekday() >= 5 or text not in trading:
        return 'NON_TRADING_DAY'
    return 'TRADING_DAY'


def expected_sessions_in_range(start: str, end: str, calendar: dict) -> list[str]:
    """Return sorted verified trading sessions in [start, end]; fail closed if bounds exceed verified calendar."""
    validate_calendar(calendar)
    start_s, end_s = str(start)[:10], str(end)[:10]
    datetime.strptime(start_s, '%Y-%m-%d')
    datetime.strptime(end_s, '%Y-%m-%d')
    if start_s <= end_s:
        if start_s < calendar['valid_from'] or end_s > calendar['valid_through']:
            raise ValueError(
                f"CALENDAR_COVERAGE_UNKNOWN: range [{start_s}..{end_s}] exceeds verified exchange calendar "
                f"[{calendar['valid_from']}..{calendar['valid_through']}]; extend verified exchange calendar"
            )
    closed = set(calendar.get('closed_dates', []))
    return sorted(d for d in calendar.get('trading_dates', []) if start_s <= d <= end_s and d not in closed)


def latest_expected(now: datetime, calendar: dict, observed: Iterable[str] = ()) -> str:
    """Forecast only inside a bounded exchange calendar; observed sessions are evidence."""
    validate_calendar(calendar)
    now = now.astimezone(VN)
    cutoff = now.date() if now.time() >= time(15, 5) else now.date() - timedelta(days=1)
    observed = {str(d)[:10] for d in observed if str(d)[:10] <= cutoff.isoformat()}
    if not (calendar['valid_from'] <= cutoff.isoformat() <= calendar['valid_through']):
        raise ValueError(
            f"CALENDAR_COVERAGE_UNKNOWN: extend verified exchange calendar "
            f"(cutoff {cutoff.isoformat()} outside [{calendar['valid_from']}..{calendar['valid_through']}])"
        )
    declared = set(calendar['trading_dates']) - set(calendar.get('closed_dates', []))
    dates = {d for d in declared | observed if d <= cutoff.isoformat()}
    if not dates:
        raise ValueError('No verified completed trading session')
    return max(dates)


def resolve_eod_timing(
    now: datetime,
    calendar: dict,
    config: dict | None = None,
    scheduled: bool = False,
) -> dict:
    """Separate scheduler trigger time, trading session cutoff, EOD data readiness, and backfill eligibility."""
    validate_calendar(calendar)
    now_vn = now.astimezone(VN)
    today = now_vn.date().isoformat()
    cfg = config or {}
    cutoff_str = str(cfg.get('session_cutoff_vietnam', '15:05'))
    ready_str = str(cfg.get('scheduled_time_vietnam', '16:30'))
    cutoff_time = time.fromisoformat(cutoff_str)
    ready_time = time.fromisoformat(ready_str)

    expected = latest_expected(now_vn, calendar)
    declared = sorted(set(calendar['trading_dates']) - set(calendar.get('closed_dates', [])))
    today_in_bounds = calendar['valid_from'] <= today <= calendar['valid_through']
    today_status = calendar_day_status(today, calendar) if today_in_bounds else 'OUT_OF_CALENDAR_BOUNDS'

    if today_status == 'TRADING_DAY':
        if now_vn.time() < cutoff_time:
            current_session_state = 'IN_PROGRESS_OR_PRE_OPEN'
            data_readiness = 'PRIOR_SESSION_READY'
            eligible_through = expected
        elif now_vn.time() < ready_time:
            current_session_state = 'CLOSED_WAITING_EOD_PUBLICATION'
            if scheduled:
                data_readiness = 'WAITING_EOD_READY_CUTOFF'
                prior = [d for d in declared if d < today]
                eligible_through = prior[-1] if prior else None
            else:
                data_readiness = 'POST_CUTOFF_MANUAL_READY'
                eligible_through = expected
        else:
            current_session_state = 'CLOSED_EOD_READY'
            data_readiness = 'READY'
            eligible_through = expected
    else:
        current_session_state = 'NON_TRADING_DAY'
        data_readiness = 'READY'
        eligible_through = expected

    return {
        'timezone': 'Asia/Ho_Chi_Minh',
        'trigger_time_vn': now_vn.isoformat(),
        'current_date_vn': today,
        'current_day_calendar_status': today_status,
        'current_session_state': current_session_state,
        'session_cutoff_vietnam': cutoff_str,
        'eod_ready_time_vietnam': ready_str,
        'expected_eod_trading_date': expected,
        'backfill_eligible_through': eligible_through,
        'backfill_eligible': eligible_through is not None,
        'data_readiness': data_readiness,
        'scheduled_mode': bool(scheduled),
    }


def normalize(frame: pd.DataFrame, numeric: list[str]) -> pd.DataFrame:
    frame = normalize_dates(frame)
    for col in ['board', 'symbol']:
        frame[col] = frame[col].astype('string').str.strip().str.upper()
    if frame[KEYS].isna().any().any() or not frame.board.isin(BOARDS).all():
        raise ValueError('Invalid stock key/board')
    for col in numeric:
        frame[col] = pd.to_numeric(frame[col], errors='coerce')
    return deduplicate_analysis_records(frame, KEYS, numeric)[0]


def invalid_ohlcv(frame: pd.DataFrame) -> pd.Series:
    cols = ['open', 'high', 'low', 'close', 'volume', 'value']
    finite = np.isfinite(frame[cols]).all(axis=1)
    return ~(finite & frame[['open', 'high', 'low', 'close']].gt(0).all(axis=1)
             & frame[['volume', 'value']].ge(0).all(axis=1)
             & frame.high.ge(frame[['open', 'low', 'close']].max(axis=1))
             & frame.low.le(frame[['open', 'high', 'close']].min(axis=1)))


def upsert(old: pd.DataFrame, new: pd.DataFrame, numeric: list[str], allow_refresh: bool = False) -> tuple[pd.DataFrame, int]:
    """Reject unexpected changes to old valid rows. Immutable versions retain revisions."""
    old, new = normalize(old, numeric), normalize(new, numeric)
    overlap = old.merge(new, on=KEYS, suffixes=('_old', '_new'))
    changed = np.zeros(len(overlap), dtype=bool)
    for name in numeric:
        a, b = overlap[name + '_old'], overlap[name + '_new']
        changed |= ~(a.eq(b) | (a.isna() & b.isna()))
    if changed.any() and not allow_refresh:
        raise ValueError('Historical revision requires explicit --refresh-from/--refresh-to')
    prior = old.merge(new[KEYS], on=KEYS, how='left', indicator=True)
    result = pd.concat([prior.loc[prior._merge.eq('left_only'), old.columns], new], ignore_index=True)
    return result.sort_values(KEYS).reset_index(drop=True), int(changed.sum())


def digest(path: Path | str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _inspect_runs_for_ledger(root: Path) -> dict[tuple[str, str], dict]:
    """Extract per-(board, trading_date) evidence across immutable collection runs."""
    runs_dir = root / 'data/eod_sync/runs'
    evidence: dict[tuple[str, str], dict] = {}
    if not runs_dir.exists():
        return evidence
    run_dirs = sorted(
        [p for p in runs_dir.iterdir() if p.is_dir()],
        key=lambda p: (p.stat().st_mtime_ns, p.name),
    )
    for run in run_dirs:
        rel_run = posix_relpath(run, root)
        attempt_ts = datetime.fromtimestamp(run.stat().st_mtime, tz=VN).isoformat()
        plan = json.loads((run / 'plan.json').read_text(encoding='utf-8')) if (run / 'plan.json').is_file() else {}
        col = json.loads((run / 'collection.json').read_text(encoding='utf-8')) if (run / 'collection.json').is_file() else None
        val = json.loads((run / 'validation.json').read_text(encoding='utf-8')) if (run / 'validation.json').is_file() else None

        has_catalog = (run / 'raw/catalog.csv').is_file()
        master_days_by_board: dict[str, dict[str, int]] = {b: {} for b in BOARDS}
        if (run / 'universe_daily.csv').is_file():
            try:
                uni = pd.read_csv(run / 'universe_daily.csv', dtype=str)
                uni['tradingDate'] = uni['tradingDate'].astype(str).str.replace('/', '-', regex=False).str.slice(0, 10)
                for (b, d), grp in uni.groupby(['board', 'tradingDate']):
                    if b in master_days_by_board:
                        master_days_by_board[b][str(d)] = int(grp['symbol'].nunique())
            except Exception:
                pass
        elif (run / 'raw/masterdata.csv').is_file():
            try:
                m_df = pd.read_csv(run / 'raw/masterdata.csv', dtype=str)
                m_df['tradingDate'] = m_df['tradingDate'].astype(str).str.replace('/', '-', regex=False).str.slice(0, 10)
                for (b, d), grp in m_df.groupby(['board', 'tradingDate']):
                    if b in master_days_by_board:
                        master_days_by_board[b][str(d)] = int(grp['symbol'].nunique())
            except Exception:
                pass

        index_days_by_board: dict[str, set[str]] = {b: set() for b in BOARDS}
        for b in BOARDS:
            for idx_file in sorted((run / 'raw/indices').glob(f'{b}_page*.json')) if (run / 'raw/indices').is_dir() else []:
                try:
                    rows = response_records(json.loads(idx_file.read_text(encoding='utf-8'))['response'])
                    for r in rows:
                        if r.get('tradingDate'):
                            index_days_by_board[b].add(str(r['tradingDate']).replace('/', '-')[:10])
                except Exception:
                    pass

        planned_days = set(plan.get('expected_sessions', []))
        for b in BOARDS:
            planned_days.update(master_days_by_board[b].keys())
            planned_days.update(index_days_by_board[b])
        if val and isinstance(val.get('coverage'), list):
            for c in val['coverage']:
                if c.get('trading_date'):
                    planned_days.add(str(c['trading_date'])[:10])

        cov_lookup: dict[tuple[str, str], dict] = {}
        if val and isinstance(val.get('coverage'), list):
            for c in val['coverage']:
                cov_lookup[(str(c.get('board')), str(c.get('trading_date'))[:10])] = c

        has_ohlcv_dir = (run / 'raw/ohlcv').is_dir() and any((run / 'raw/ohlcv').glob('*_page1.json'))
        has_summary_dir = (run / 'raw/summary').is_dir() and any((run / 'raw/summary').glob('*_page1.json'))

        for day in sorted(planned_days):
            for b in BOARDS:
                key = (b, day)
                prev = evidence.get(key, {'retry_count': 0})
                retry_count = int(prev.get('retry_count', 0)) + 1
                completed_sources = []
                if has_catalog:
                    completed_sources.append('catalog')
                if day in master_days_by_board[b]:
                    completed_sources.append('masterdata')
                if has_ohlcv_dir and (col is not None or day in master_days_by_board[b]):
                    completed_sources.append('ohlcv')
                if has_summary_dir and (col is not None or day in master_days_by_board[b]):
                    completed_sources.append('summary')
                if day in index_days_by_board[b]:
                    completed_sources.append('index')

                cov = cov_lookup.get(key)
                expected_symbols = cov['eligible'] if cov else master_days_by_board[b].get(day)
                observed_symbols = (
                    int(cov.get('valid_prices', 0)) + int(cov.get('explicit_no_trade', 0))
                    if cov else (expected_symbols if col is not None and not col.get('failures') and len(completed_sources) == 5 else 0)
                )
                coverage_pct = (
                    float(cov.get('price_coverage_pct', 0.0))
                    if cov else (100.0 if expected_symbols and observed_symbols == expected_symbols else 0.0)
                )

                errors: list[str] = []
                if val is not None:
                    val_reasons = list(val.get('reasons', []))
                    board_unresolved = int(cov.get('unresolved', 0)) if cov else 0
                    board_reasons = [
                        r for r in val_reasons
                        if r.endswith('_' + b) or r in (
                            'MISSING_EXPECTED_MASTERDATA_DATES',
                            'UNKNOWN_INSTRUMENT_TYPES',
                            'NO_VALID_OBSERVATIONS',
                            'NO_TRADE_CONFLICTS_WITH_RETAINED_PRICE',
                            'INVALID_RETAINED_HISTORY_REQUIRES_REFRESH',
                            'RETURN_COVERAGE_BELOW_EXISTING_THRESHOLD',
                        )
                    ]
                    if board_unresolved > 0 and 'UNRESOLVED_STOCK_DAYS' not in board_reasons:
                        board_reasons.append('UNRESOLVED_STOCK_DAYS')
                    if cov is None:
                        board_reasons.append(f'MISSING_UNIVERSE_BOARD_DATES_{b}')
                    if day not in index_days_by_board[b] and f'INCOMPLETE_INDEX_CALENDAR_{b}' not in board_reasons:
                        board_reasons.append(f'INCOMPLETE_INDEX_CALENDAR_{b}')
                    if not board_reasons and val.get('status') == 'PASS':
                        s_status = 'VALIDATED'
                        c_status = 'COLLECTED'
                        v_status = 'VALIDATED'
                        i_status = 'COMPUTED'
                        r_status = 'COMPUTED'
                    elif not board_reasons and board_unresolved == 0 and len(completed_sources) == 5:
                        # This specific board/day validated cleanly even if another day/board in the multi-day run failed.
                        s_status = 'VALIDATED'
                        c_status = 'COLLECTED'
                        v_status = 'VALIDATED'
                        i_status = 'COMPUTED'
                        r_status = 'COMPUTED'
                    else:
                        errors = sorted(set(board_reasons or val_reasons or ['VALIDATION_FAILED']))
                        s_status = 'VALIDATION_FAILED'
                        c_status = 'COLLECTED' if len(completed_sources) == 5 else 'PARTIAL'
                        v_status = 'VALIDATION_FAILED'
                        i_status = 'COMPUTED' if val.get('candidate') else 'PENDING'
                        r_status = 'COMPUTED' if val.get('candidate') else 'PENDING'
                elif col is not None:
                    col_failures = col.get('failures', [])
                    if not col_failures and len(completed_sources) == 5 and expected_symbols:
                        s_status = 'COLLECTED'
                        c_status = 'COLLECTED'
                        v_status = 'NOT_VALIDATED'
                        i_status = 'PENDING'
                        r_status = 'PENDING'
                    else:
                        if col_failures:
                            errors.append('COLLECTION_SYMBOL_FAILURES')
                        if len(completed_sources) < 5:
                            errors.append('INCOMPLETE_COLLECTION_SOURCES')
                        s_status = 'PARTIAL'
                        c_status = 'PARTIAL'
                        v_status = 'NOT_VALIDATED'
                        i_status = 'PENDING'
                        r_status = 'PENDING'
                else:
                    errors.append('INTERRUPTED_COLLECTION_RUN')
                    s_status = 'PARTIAL'
                    c_status = 'PARTIAL'
                    v_status = 'NOT_VALIDATED'
                    i_status = 'PENDING'
                    r_status = 'PENDING'

                evidence[key] = {
                    'session_status': s_status,
                    'collection_status': c_status,
                    'validation_status': v_status,
                    'indicator_status': i_status,
                    'regime_status': r_status,
                    'completed_sources': completed_sources,
                    'expected_symbols': expected_symbols,
                    'observed_symbols': observed_symbols,
                    'coverage': round(float(coverage_pct), 4),
                    'last_attempt_at': attempt_ts,
                    'retry_count': retry_count,
                    'error_summary': errors,
                    'run': rel_run,
                    'scoped_readiness': (
                        val.get('scoped_readiness_by_session', {}).get(day, {}).get(b)
                        if isinstance(val, dict) else None
                    ),
                    'valid_prices': int(cov.get('valid_prices', 0)) if cov else observed_symbols,
                    'can_replay_without_network': (
                        s_status in ('COLLECTED', 'VALIDATED')
                        and len(completed_sources) == 5
                        and (col is None or not col.get('failures'))
                    ),
                }
    return evidence


def _inspect_provisional_channel(root: Path) -> tuple[str | None, set[str], dict[tuple[str, str], dict]]:
    """Inspect optional provisional active pointer or research/candidate scoped readiness."""
    provisional_release_id: str | None = None
    provisional_sessions: set[str] = set()
    prov_pointer = root / 'data/eod_sync/provisional_active.json'
    scoped_map: dict[tuple[str, str], dict] = {}
    readiness_paths: list[Path] = []
    if prov_pointer.is_file():
        try:
            p_info = json.loads(prov_pointer.read_text(encoding='utf-8'))
            if p_info.get('release'):
                provisional_release_id = normalize_posix_ref(p_info['release'])
                provisional_sessions = {str(d)[:10] for d in p_info.get('provisional_sessions', [])}
                rel_dir = resolve_manifest_path(root, provisional_release_id, root / 'data/eod_sync')
                if (rel_dir / 'scoped_readiness.csv').is_file():
                    readiness_paths.append(rel_dir / 'scoped_readiness.csv')
                elif (rel_dir / 'scope_readiness.csv').is_file():
                    readiness_paths.append(rel_dir / 'scope_readiness.csv')
        except Exception:
            pass
    c5_readiness = root / 'data/eod_sync/research/phase1c_20261125/C5_SCOPED/scoped_readiness.csv'
    if c5_readiness.is_file():
        readiness_paths.append(c5_readiness)
    for r_path in readiness_paths:
        try:
            df = pd.read_csv(r_path, dtype=str)
            for (b, d), grp in df.groupby(['board', 'tradingDate']):
                day = str(d)[:10]
                if (str(b), day) in scoped_map:
                    continue
                v_inds = sorted(grp.loc[grp.publication_status.eq('VERIFIED'), 'indicator'].tolist())
                p_inds = sorted(grp.loc[grp.publication_status.eq('PROVISIONAL'), 'indicator'].tolist())
                b_inds = sorted(grp.loc[grp.publication_status.eq('BLOCKED'), 'indicator'].tolist())
                mr = grp[grp.indicator.eq('market_regime')]
                mr_status = mr.iloc[0]['result_status'] if len(mr) else 'BLOCKED'
                scoped_map[(str(b), day)] = {
                    'verified_indicators': v_inds,
                    'provisional_indicators': p_inds,
                    'blocked_indicators': b_inds,
                    'market_regime_status': mr_status,
                }
        except Exception:
            pass
    return provisional_release_id, provisional_sessions, scoped_map


def evaluate_retry_eligibility(
    entry: dict,
    now_vn: datetime,
    config: dict | None = None,
    force_retry: bool = False,
    latest_evidence_at: str | None = None,
) -> dict:
    """Bounded retry policy: prevent infinite re-collection of EMPTY_UNRESOLVED while allowing valid retries."""
    cfg = config or {}
    max_retries = int(cfg.get('retry_count', 4))
    retry_minutes = float(cfg.get('retry_minutes', 30))
    st = entry.get('session_status')
    if st in ('PUBLISHED', 'NON_TRADING_DAY'):
        return {'eligible': False, 'status': 'NOT_NEEDED', 'next_eligible_retry_at': None, 'reason': 'ALREADY_COMPLETE_OR_CLOSED'}
    if st in ('MISSING', 'COLLECTED', 'VALIDATED'):
        return {'eligible': True, 'status': 'ELIGIBLE_NOW', 'next_eligible_retry_at': now_vn.isoformat(), 'reason': f'STATUS_{st}_ACTIONABLE'}

    retry_count = int(entry.get('retry_count', 0))
    last_attempt = entry.get('last_attempt_at')
    next_retry_iso: str | None = None
    if last_attempt and retry_minutes > 0:
        try:
            next_dt = pd.Timestamp(last_attempt).tz_convert(VN) + pd.Timedelta(minutes=retry_minutes)
            next_retry_iso = next_dt.isoformat()
        except Exception:
            next_retry_iso = None

    if force_retry:
        return {'eligible': True, 'status': 'ELIGIBLE_NOW', 'next_eligible_retry_at': next_retry_iso, 'reason': 'FORCED_MANUAL_RETRY'}
    if latest_evidence_at and last_attempt:
        try:
            if pd.Timestamp(latest_evidence_at) > pd.Timestamp(last_attempt):
                return {'eligible': True, 'status': 'ELIGIBLE_NOW', 'next_eligible_retry_at': now_vn.isoformat(), 'reason': 'NEW_VERIFIED_EVIDENCE'}
        except Exception:
            pass

    if retry_count >= max_retries:
        return {
            'eligible': False,
            'status': 'RETRY_BUDGET_EXHAUSTED',
            'next_eligible_retry_at': None,
            'reason': f'MAX_RETRY_COUNT_REACHED ({retry_count}/{max_retries})',
        }
    if next_retry_iso is not None:
        try:
            if now_vn < pd.Timestamp(next_retry_iso).tz_convert(VN):
                return {
                    'eligible': False,
                    'status': 'COOLDOWN_ACTIVE',
                    'next_eligible_retry_at': next_retry_iso,
                    'reason': f'WAITING_UNTIL_{next_retry_iso}',
                }
        except Exception:
            pass
    return {'eligible': True, 'status': 'ELIGIBLE_NOW', 'next_eligible_retry_at': next_retry_iso, 'reason': 'WITHIN_RETRY_BUDGET_AND_COOLDOWN_ELAPSED'}


def build_session_ledger(
    root: Path | str,
    calendar: dict,
    through_date: str | None = None,
    now: datetime | None = None,
    persist: bool = True,
) -> dict:
    """Build or refresh the session-level and board-level EOD ledger from active release and run evidence."""
    from src.eod_active import active_base
    validate_calendar(calendar)
    root = Path(root).resolve()
    now_vn = (now or datetime.now(VN)).astimezone(VN)
    base = active_base(root)
    proc = base / 'processed'

    pointer_path = root / 'data/eod_sync/active.json'
    if pointer_path.is_file():
        pointer_info = json.loads(pointer_path.read_text(encoding='utf-8'))
        active_release_id = normalize_posix_ref(pointer_info['release'])
        committed_at = pointer_info.get('committed_at')
    else:
        active_release_id = posix_relpath(proc, root)
        committed_at = None

    ohlcv_cols = ['open', 'high', 'low', 'close', 'volume', 'value']
    ohlcv = normalize(pd.read_csv(proc / 'market_ohlcv_full.csv'), ohlcv_cols) if (proc / 'market_ohlcv_full.csv').is_file() else pd.DataFrame(columns=KEYS + ohlcv_cols)
    summary_cols = ['close', 'priceChange', 'priceChangePercentage', 'totalMatch', 'totalMatchValue']
    summary = normalize(pd.read_csv(proc / 'securities_summary_full.csv'), summary_cols) if (proc / 'securities_summary_full.csv').is_file() else pd.DataFrame(columns=KEYS + summary_cols)
    master_path = base / 'raw/masterdata.csv'
    if not master_path.is_file():
        master_path = root / 'data/raw/masterdata.csv'
    if master_path.is_file():
        master_raw = normalize_dates(pd.read_csv(master_path))
        master_raw = master_raw[master_raw.board.isin(BOARDS)].copy()
        master = normalize(master_raw, ['refPrice', 'ceiling', 'floor']) if len(master_raw) else pd.DataFrame(columns=KEYS)
    else:
        master = pd.DataFrame(columns=KEYS)

    indices = normalize_dates(pd.read_csv(proc / 'market_index_returns.csv')) if (proc / 'market_index_returns.csv').is_file() else pd.DataFrame(columns=['board', 'tradingDate'])
    levels = normalize_dates(pd.read_csv(proc / 'market_index_levels_daily.csv')) if (proc / 'market_index_levels_daily.csv').is_file() else pd.DataFrame(columns=['board', 'tradingDate'])
    indicators = normalize_dates(pd.read_csv(proc / 'market_indicators_daily.csv')) if (proc / 'market_indicators_daily.csv').is_file() else None
    regimes = normalize_dates(pd.read_csv(proc / 'market_regimes_daily.csv')) if (proc / 'market_regimes_daily.csv').is_file() else None
    catalog_path = proc / 'stock_universe.csv'
    catalog_boards = set(pd.read_csv(catalog_path, dtype=str)['board'].dropna().unique()) if catalog_path.is_file() else set()

    # Pre-index active release data by (board, YYYY-MM-DD)
    ohlcv_by_bd: dict[tuple[str, str], set[str]] = {}
    bad_ohlcv_by_bd: set[tuple[str, str]] = set()
    if len(ohlcv):
        bad_mask = invalid_ohlcv(ohlcv)
        ohlcv_dates = ohlcv.assign(_day=ohlcv.tradingDate.dt.strftime('%Y-%m-%d'), _bad=bad_mask)
        for (b, d), grp in ohlcv_dates.groupby(['board', '_day']):
            ohlcv_by_bd[(str(b), str(d))] = set(grp['symbol'])
            if grp['_bad'].any():
                bad_ohlcv_by_bd.add((str(b), str(d)))

    summary_by_bd: dict[tuple[str, str], set[str]] = {}
    if len(summary):
        sum_dates = summary.assign(_day=summary.tradingDate.dt.strftime('%Y-%m-%d'))
        for (b, d), grp in sum_dates.groupby(['board', '_day']):
            summary_by_bd[(str(b), str(d))] = set(grp['symbol'])

    master_by_bd: dict[tuple[str, str], set[str]] = {}
    if len(master):
        mas_dates = master.assign(_day=master.tradingDate.dt.strftime('%Y-%m-%d'))
        for (b, d), grp in mas_dates.groupby(['board', '_day']):
            master_by_bd[(str(b), str(d))] = set(grp['symbol'])

    index_pairs: set[tuple[str, str]] = set()
    if len(indices) and len(levels):
        idx_set = set( zip(indices['board'].astype(str), indices['tradingDate'].dt.strftime('%Y-%m-%d')) )
        lvl_set = set( zip(levels['board'].astype(str), levels['tradingDate'].dt.strftime('%Y-%m-%d')) )
        index_pairs = idx_set & lvl_set

    ind_by_bd: dict[tuple[str, str], float] = {}
    if indicators is not None and len(indicators):
        for row in indicators[indicators.board.isin(BOARDS)].itertuples(index=False):
            ind_by_bd[(str(row.board), row.tradingDate.strftime('%Y-%m-%d'))] = float(row.coverage_pct)

    reg_pairs: set[tuple[str, str]] = set()
    if regimes is not None and len(regimes):
        reg_pairs = set(
            zip(
                regimes[regimes.board.isin(BOARDS)]['board'].astype(str),
                regimes[regimes.board.isin(BOARDS)]['tradingDate'].dt.strftime('%Y-%m-%d'),
            )
        )

    run_evidence = _inspect_runs_for_ledger(root)
    provisional_release_id, provisional_sessions, prov_scoped_map = _inspect_provisional_channel(root)
    cfg_path = root / 'configs/daily_ohlcv_sync.json'
    sync_cfg = json.loads(cfg_path.read_text(encoding='utf-8')) if cfg_path.is_file() else {}

    observed_days = sorted({d for (_, d) in ohlcv_by_bd} | {d for (_, d) in master_by_bd} | {d for (_, d) in index_pairs})
    target_end = through_date or (
        latest_expected(now_vn, calendar)
        if calendar['valid_from'] <= (now_vn.date() if now_vn.time() >= time(15, 5) else now_vn.date() - timedelta(days=1)).isoformat() <= calendar['valid_through']
        else calendar['valid_through']
    )
    if observed_days:
        window_start = min(observed_days[0], calendar['valid_from'])
    else:
        window_start = calendar['valid_from']

    all_dates_to_check = sorted(
        {d for d in calendar.get('trading_dates', []) if window_start <= d <= target_end}
        | {d for d in calendar.get('closed_dates', []) if window_start <= d <= target_end}
        | {d for d in observed_days if window_start <= d <= target_end}
        | {d for (_, d) in run_evidence if window_start <= d <= target_end}
    )

    sessions_map: dict[str, dict] = {}
    board_entries: list[dict] = []
    summary_counts = {status: 0 for status in SESSION_STATUSES}
    latest_published_date: str | None = None

    for day in all_dates_to_check:
        in_cal = calendar['valid_from'] <= day <= calendar['valid_through']
        cal_status = calendar_day_status(day, calendar) if in_cal else ('TRADING_DAY' if day in observed_days else 'NON_TRADING_DAY')
        if cal_status == 'NON_TRADING_DAY':
            per_board = {}
            for b in BOARDS:
                b_entry = {
                    'trading_date': day,
                    'calendar_status': 'NON_TRADING_DAY',
                    'board': b,
                    'session_status': 'NON_TRADING_DAY',
                    'expected_sources': [],
                    'completed_sources': [],
                    'expected_symbols': 0,
                    'observed_symbols': 0,
                    'coverage': None,
                    'collection_status': 'NON_TRADING_DAY',
                    'validation_status': 'NON_TRADING_DAY',
                    'historical_publication_status': 'NON_TRADING_DAY',
                    'provisional_publication_status': 'NON_TRADING_DAY',
                    'indicator_status': 'NON_TRADING_DAY',
                    'regime_status': 'NON_TRADING_DAY',
                    'indicator_readiness': {'verified': [], 'provisional': [], 'blocked': [], 'status': 'NON_TRADING_DAY'},
                    'market_regime_readiness': 'NON_TRADING_DAY',
                    'release_id': None,
                    'release_ids': {'historical_verified': None, 'provisional': None},
                    'policy_version': POLICY_VERSION,
                    'last_attempt_at': None,
                    'last_success_at': None,
                    'next_eligible_retry_at': None,
                    'retry_eligibility': 'NOT_NEEDED',
                    'retry_count': 0,
                    'error_summary': [],
                }
                per_board[b] = b_entry
                board_entries.append(b_entry)
            sessions_map[day] = {
                'trading_date': day,
                'calendar_status': 'NON_TRADING_DAY',
                'session_status': 'NON_TRADING_DAY',
                'collection_status': 'NON_TRADING_DAY',
                'validation_status': 'NON_TRADING_DAY',
                'historical_publication_status': 'NON_TRADING_DAY',
                'provisional_publication_status': 'NON_TRADING_DAY',
                'indicator_status': 'NON_TRADING_DAY',
                'regime_status': 'NON_TRADING_DAY',
                'indicator_readiness': {'verified': [], 'provisional': [], 'blocked': [], 'status': 'NON_TRADING_DAY'},
                'market_regime_readiness': 'NON_TRADING_DAY',
                'release_id': None,
                'release_ids': {'historical_verified': None, 'provisional': None},
                'policy_version': POLICY_VERSION,
                'last_attempt_at': None,
                'last_success_at': None,
                'next_eligible_retry_at': None,
                'retry_eligibility': 'NOT_NEEDED',
                'retry_count': 0,
                'error_summary': [],
                'boards': per_board,
            }
            summary_counts['NON_TRADING_DAY'] += 1
            continue

        per_board = {}
        for b in BOARDS:
            key = (b, day)
            o_syms = ohlcv_by_bd.get(key, set())
            s_syms = summary_by_bd.get(key, set())
            m_syms = master_by_bd.get(key, set())
            has_idx = key in index_pairs
            has_bad = key in bad_ohlcv_by_bd

            active_sources = []
            if b in catalog_boards:
                active_sources.append('catalog')
            if m_syms:
                active_sources.append('masterdata')
            if o_syms:
                active_sources.append('ohlcv')
            if s_syms:
                active_sources.append('summary')
            if has_idx:
                active_sources.append('index')

            ind_cov = ind_by_bd.get(key)
            ind_ok = True if indicators is None else (ind_cov is not None and np.isfinite(ind_cov))
            reg_ok = True if regimes is None else (key in reg_pairs)

            active_complete = (
                len(active_sources) == 5
                and len(o_syms) > 0
                and o_syms == s_syms
                and not has_bad
                and ind_ok
                and reg_ok
            )

            rev = run_evidence.get(key)
            if active_complete:
                exp_count = len(o_syms)
                obs_count = len(o_syms)
                b_entry = {
                    'trading_date': day,
                    'calendar_status': 'TRADING_DAY',
                    'board': b,
                    'session_status': 'PUBLISHED',
                    'expected_sources': list(EXPECTED_SOURCES),
                    'completed_sources': list(EXPECTED_SOURCES),
                    'expected_symbols': exp_count,
                    'observed_symbols': obs_count,
                    'coverage': 100.0,
                    'collection_status': 'PUBLISHED',
                    'validation_status': 'PUBLISHED',
                    'indicator_status': 'PUBLISHED',
                    'regime_status': 'PUBLISHED',
                    'release_id': active_release_id,
                    'last_attempt_at': (rev['last_attempt_at'] if rev else committed_at),
                    'last_success_at': committed_at or (rev['last_attempt_at'] if rev else now_vn.isoformat()),
                    'retry_count': int(rev['retry_count']) if rev else 0,
                    'error_summary': [],
                }
            elif has_bad:
                b_entry = {
                    'trading_date': day,
                    'calendar_status': 'TRADING_DAY',
                    'board': b,
                    'session_status': 'VALIDATION_FAILED',
                    'expected_sources': list(EXPECTED_SOURCES),
                    'completed_sources': active_sources,
                    'expected_symbols': len(m_syms) or len(o_syms),
                    'observed_symbols': len(o_syms),
                    'coverage': round(len(o_syms) / max(1, len(m_syms) or len(o_syms)) * 100.0, 4),
                    'collection_status': 'COLLECTED' if len(active_sources) == 5 else 'PARTIAL',
                    'validation_status': 'VALIDATION_FAILED',
                    'indicator_status': 'PUBLISHED' if ind_cov is not None else 'PENDING',
                    'regime_status': 'PUBLISHED' if key in reg_pairs else 'PENDING',
                    'release_id': None,
                    'last_attempt_at': (rev['last_attempt_at'] if rev else committed_at),
                    'last_success_at': None,
                    'retry_count': int(rev['retry_count']) if rev else 0,
                    'error_summary': ['INVALID_RETAINED_HISTORY_REQUIRES_REFRESH'],
                }
            elif rev is not None:
                b_entry = {
                    'trading_date': day,
                    'calendar_status': 'TRADING_DAY',
                    'board': b,
                    'session_status': rev['session_status'],
                    'expected_sources': list(EXPECTED_SOURCES),
                    'completed_sources': rev['completed_sources'],
                    'expected_symbols': rev['expected_symbols'],
                    'observed_symbols': rev['observed_symbols'],
                    'coverage': rev['coverage'],
                    'collection_status': rev['collection_status'],
                    'validation_status': rev['validation_status'],
                    'indicator_status': rev['indicator_status'],
                    'regime_status': rev['regime_status'],
                    'release_id': None,
                    'last_attempt_at': rev['last_attempt_at'],
                    'last_success_at': None,
                    'retry_count': rev['retry_count'],
                    'error_summary': rev['error_summary'],
                    'latest_run': rev['run'],
                    'can_replay_without_network': rev['can_replay_without_network'],
                }
            else:
                non_static_sources = [s for s in active_sources if s != 'catalog']
                if non_static_sources:
                    errs = []
                    if not m_syms:
                        errs.append(f'MISSING_MASTERDATA_{b}')
                    if not o_syms:
                        errs.append(f'MISSING_OHLCV_{b}')
                    if not s_syms:
                        errs.append(f'MISSING_SUMMARY_{b}')
                    if o_syms and s_syms and o_syms != s_syms:
                        errs.append(f'UNPAIRED_OHLCV_SUMMARY_{b}')
                    if not has_idx:
                        errs.append(f'MISSING_INDEX_{b}')
                    if not ind_ok:
                        errs.append(f'INCOMPLETE_INDICATORS_{b}')
                    b_entry = {
                        'trading_date': day,
                        'calendar_status': 'TRADING_DAY',
                        'board': b,
                        'session_status': 'PARTIAL',
                        'expected_sources': list(EXPECTED_SOURCES),
                        'completed_sources': active_sources,
                        'expected_symbols': len(m_syms) or len(o_syms) or None,
                        'observed_symbols': len(o_syms & s_syms),
                        'coverage': round(len(o_syms & s_syms) / max(1, len(m_syms) or len(o_syms)) * 100.0, 4) if (m_syms or o_syms) else 0.0,
                        'collection_status': 'PARTIAL',
                        'validation_status': 'NOT_VALIDATED',
                        'indicator_status': 'PENDING',
                        'regime_status': 'PENDING',
                        'release_id': None,
                        'last_attempt_at': None,
                        'last_success_at': None,
                        'retry_count': 0,
                        'error_summary': errs or ['INCOMPLETE_BOARD_DATA'],
                    }
                else:
                    b_entry = {
                        'trading_date': day,
                        'calendar_status': 'TRADING_DAY',
                        'board': b,
                        'session_status': 'MISSING',
                        'expected_sources': list(EXPECTED_SOURCES),
                        'completed_sources': [],
                        'expected_symbols': None,
                        'observed_symbols': 0,
                        'coverage': 0.0,
                        'collection_status': 'MISSING',
                        'validation_status': 'NOT_VALIDATED',
                        'indicator_status': 'PENDING',
                        'regime_status': 'PENDING',
                        'release_id': None,
                        'last_attempt_at': None,
                        'last_success_at': None,
                        'retry_count': 0,
                        'error_summary': [f'MISSING_SESSION_BOARD_{b}'],
                    }
            per_board[b] = b_entry
            # Attach dual-channel publication & scoped readiness metadata (TASK-A04)
            scoped_info = (rev.get('scoped_readiness') if rev else None) or prov_scoped_map.get(key)
            if b_entry['session_status'] == 'PUBLISHED':
                hist_pub = 'PUBLISHED'
                prov_pub = 'NOT_APPLICABLE_HISTORICAL_PUBLISHED'
                ind_ready = {
                    'verified': list(ALL_SCOPED_INDICATORS),
                    'provisional': [],
                    'blocked': [],
                    'status': 'PUBLISHED',
                }
                mr_ready = 'PUBLISHED'
                rel_ids = {'historical_verified': active_release_id, 'provisional': None}
            else:
                hist_pub = 'VALIDATED_PENDING_PUBLISH' if b_entry['session_status'] == 'VALIDATED' else 'NOT_PUBLISHED'
                has_valid_obs = (
                    int(rev.get('valid_prices', 0)) >= 2
                    if rev else (int(b_entry.get('observed_symbols') or 0) >= 2)
                )
                if scoped_info:
                    v_list = list(scoped_info.get('verified_indicators', []))
                    p_list = list(scoped_info.get('provisional_indicators', []))
                    b_list = list(scoped_info.get('blocked_indicators', []))
                    mr_ready = str(scoped_info.get('market_regime_status', 'INDETERMINATE'))
                elif b_entry['session_status'] == 'VALIDATED':
                    v_list = list(ALL_SCOPED_INDICATORS)
                    p_list = []
                    b_list = []
                    mr_ready = 'VERIFIED'
                elif has_valid_obs and 'index' in b_entry.get('completed_sources', []):
                    v_list = []
                    p_list = list(SINGLE_DAY_PROVISIONAL_INDICATORS)
                    b_list = list(HISTORICAL_DEPENDENT_INDICATORS)
                    mr_ready = 'INDETERMINATE'
                else:
                    v_list = []
                    p_list = []
                    b_list = list(ALL_SCOPED_INDICATORS)
                    mr_ready = 'BLOCKED'
                if provisional_release_id and (not provisional_sessions or day in provisional_sessions) and (p_list or v_list):
                    prov_pub = 'PUBLISHED'
                elif p_list or v_list:
                    prov_pub = 'ELIGIBLE_PROVISIONAL'
                elif b_entry['session_status'] in ('VALIDATION_FAILED', 'PARTIAL', 'MISSING'):
                    prov_pub = 'BLOCKED'
                else:
                    prov_pub = 'NOT_PUBLISHED'
                ind_ready = {
                    'verified': v_list,
                    'provisional': p_list,
                    'blocked': b_list,
                    'status': 'VERIFIED' if len(v_list) == len(ALL_SCOPED_INDICATORS) else ('PROVISIONAL' if p_list else 'BLOCKED'),
                }
                rel_ids = {
                    'historical_verified': None,
                    'provisional': provisional_release_id if prov_pub == 'PUBLISHED' else None,
                }
            retry_eval = evaluate_retry_eligibility(b_entry, now_vn, config=sync_cfg)
            b_entry.update(
                historical_publication_status=hist_pub,
                provisional_publication_status=prov_pub,
                indicator_readiness=ind_ready,
                market_regime_readiness=mr_ready,
                release_ids=rel_ids,
                policy_version=POLICY_VERSION,
                next_eligible_retry_at=retry_eval['next_eligible_retry_at'],
                retry_eligibility=retry_eval['status'],
            )
            board_entries.append(b_entry)

        b_statuses = {per_board[b]['session_status'] for b in BOARDS}
        if b_statuses == {'PUBLISHED'}:
            sess_status = 'PUBLISHED'
            c_stat, v_stat, i_stat, r_stat = 'PUBLISHED', 'PUBLISHED', 'PUBLISHED', 'PUBLISHED'
            rel_id = active_release_id
            latest_published_date = day
        elif b_statuses.issubset({'PUBLISHED', 'VALIDATED'}) and 'VALIDATED' in b_statuses:
            sess_status = 'VALIDATED'
            c_stat, v_stat, i_stat, r_stat = 'COLLECTED', 'VALIDATED', 'COMPUTED', 'COMPUTED'
            rel_id = None
        elif 'VALIDATION_FAILED' in b_statuses:
            sess_status = 'VALIDATION_FAILED'
            c_stat = 'COLLECTED' if all(len(per_board[b]['completed_sources']) == 5 for b in BOARDS) else 'PARTIAL'
            v_stat = 'VALIDATION_FAILED'
            i_stat = 'PENDING'
            r_stat = 'PENDING'
            rel_id = None
        elif b_statuses.issubset({'PUBLISHED', 'VALIDATED', 'COLLECTED'}) and 'COLLECTED' in b_statuses:
            sess_status = 'COLLECTED'
            c_stat, v_stat, i_stat, r_stat = 'COLLECTED', 'NOT_VALIDATED', 'PENDING', 'PENDING'
            rel_id = None
        elif b_statuses == {'MISSING'}:
            sess_status = 'MISSING'
            c_stat, v_stat, i_stat, r_stat = 'MISSING', 'NOT_VALIDATED', 'PENDING', 'PENDING'
            rel_id = None
        else:
            sess_status = 'PARTIAL'
            c_stat, v_stat, i_stat, r_stat = 'PARTIAL', 'NOT_VALIDATED', 'PENDING', 'PENDING'
            rel_id = None

        all_errors = sorted({err for b in BOARDS for err in per_board[b]['error_summary']})
        attempts = [per_board[b]['last_attempt_at'] for b in BOARDS if per_board[b]['last_attempt_at']]
        successes = [per_board[b]['last_success_at'] for b in BOARDS if per_board[b]['last_success_at']]
        prov_statuses = {per_board[b]['provisional_publication_status'] for b in BOARDS}
        if sess_status == 'PUBLISHED':
            sess_hist_pub = 'PUBLISHED'
            sess_prov_pub = 'NOT_APPLICABLE_HISTORICAL_PUBLISHED'
            sess_mr_ready = 'PUBLISHED'
        else:
            sess_hist_pub = 'VALIDATED_PENDING_PUBLISH' if sess_status == 'VALIDATED' else 'NOT_PUBLISHED'
            if 'PUBLISHED' in prov_statuses:
                sess_prov_pub = 'PUBLISHED'
            elif 'ELIGIBLE_PROVISIONAL' in prov_statuses:
                sess_prov_pub = 'ELIGIBLE_PROVISIONAL'
            elif prov_statuses == {'BLOCKED'}:
                sess_prov_pub = 'BLOCKED'
            else:
                sess_prov_pub = 'NOT_PUBLISHED'
            mr_set = {per_board[b]['market_regime_readiness'] for b in BOARDS}
            sess_mr_ready = 'VERIFIED' if mr_set == {'VERIFIED'} else ('INDETERMINATE' if 'INDETERMINATE' in mr_set else 'BLOCKED')

        common_prov_inds = sorted(set.intersection(*(set(per_board[b]['indicator_readiness']['provisional']) for b in BOARDS)))
        common_ver_inds = sorted(set.intersection(*(set(per_board[b]['indicator_readiness']['verified']) for b in BOARDS)))
        union_blk_inds = sorted(set.union(*(set(per_board[b]['indicator_readiness']['blocked']) for b in BOARDS)))

        sess_entry = {
            'trading_date': day,
            'calendar_status': 'TRADING_DAY',
            'session_status': sess_status,
            'collection_status': c_stat,
            'validation_status': v_stat,
            'historical_publication_status': sess_hist_pub,
            'provisional_publication_status': sess_prov_pub,
            'indicator_status': i_stat,
            'regime_status': r_stat,
            'indicator_readiness': {
                'verified': common_ver_inds,
                'provisional': common_prov_inds,
                'blocked': union_blk_inds,
                'status': 'PUBLISHED' if sess_status == 'PUBLISHED' else ('VERIFIED' if len(common_ver_inds) == len(ALL_SCOPED_INDICATORS) else ('PROVISIONAL' if common_prov_inds else 'BLOCKED')),
            },
            'market_regime_readiness': sess_mr_ready,
            'release_id': rel_id,
            'release_ids': {
                'historical_verified': rel_id,
                'provisional': provisional_release_id if sess_prov_pub == 'PUBLISHED' else None,
            },
            'policy_version': POLICY_VERSION,
            'last_attempt_at': max(attempts) if attempts else None,
            'last_success_at': min(successes) if len(successes) == len(BOARDS) else None,
            'retry_count': max(per_board[b]['retry_count'] for b in BOARDS),
            'error_summary': all_errors,
            'boards': per_board,
        }
        sess_retry = evaluate_retry_eligibility(sess_entry, now_vn, config=sync_cfg)
        sess_entry['next_eligible_retry_at'] = sess_retry['next_eligible_retry_at']
        sess_entry['retry_eligibility'] = sess_retry['status']
        sessions_map[day] = sess_entry
        summary_counts[sess_status] += 1

    ledger = {
        'schema_version': 2,
        'policy_version': POLICY_VERSION,
        'updated_at': now_vn.isoformat(),
        'timezone': 'Asia/Ho_Chi_Minh',
        'active_release': active_release_id,
        'provisional_active_release': provisional_release_id,
        'latest_published_trading_date': latest_published_date,
        'evaluated_through': target_end,
        'summary_counts': summary_counts,
        'sessions': sessions_map,
        'board_entries': board_entries,
    }
    if persist:
        atomic_json(root / 'data/eod_sync/session_ledger.json', ledger)
    return ledger


def build_update_plan(
    root: Path | str,
    calendar: dict,
    now: datetime | None = None,
    config: dict | None = None,
    scheduled: bool = False,
    from_date: str | None = None,
    to_date: str | None = None,
    refresh_from: str | None = None,
    refresh_to: str | None = None,
    replay: Path | str | None = None,
    persist_ledger: bool = True,
    force_retry: bool = False,
    enforce_retry_policy: bool | None = None,
    latest_evidence_at: str | None = None,
) -> dict:
    """Reconcile Trading Calendar -> Expected Sessions -> Session Ledger -> Update Plan."""
    root = Path(root).resolve()
    now_vn = (now or datetime.now(VN)).astimezone(VN)
    if bool(refresh_from) != bool(refresh_to):
        raise ValueError('Both --refresh-from and --refresh-to are required')

    timing = resolve_eod_timing(now_vn, calendar, config=config, scheduled=scheduled)
    expected = timing['expected_eod_trading_date']
    eligible_through = timing['backfill_eligible_through']

    if replay is not None:
        runs_root = (root / 'data/eod_sync/runs').resolve()
        replay_path = Path(replay).resolve() if Path(replay).is_absolute() else (root / replay).resolve()
        if not replay_path.is_relative_to(runs_root):
            raise ValueError('Replay path must belong to data/eod_sync/runs')
        ledger = build_session_ledger(root, calendar, through_date=expected, now=now_vn, persist=persist_ledger)
        return {
            'action': 'OFFLINE_REPLAY',
            'timing': timing,
            'latest_published_trading_date': ledger['latest_published_trading_date'],
            'latest_expected_trading_date': expected,
            'allow_refresh': bool(refresh_from),
            'replay_run': posix_relpath(replay_path, root),
            'fetch_windows': [],
            'target_sessions': [],
            'missing_latest_sessions': [],
            'missing_mid_series_sessions': [],
            'partial_sessions': [],
            'incomplete_board_sessions': {},
            'retryable_validation_failed_sessions': [],
            'deferred_retry_sessions': [],
            'unpublished_ready_sessions': [],
            'invalid_retained_sessions': [],
            'recompute_indicators_from': None,
        }

    # Explicit manual range or refresh range
    if refresh_from or from_date or to_date:
        start = str(refresh_from or from_date or (eligible_through or expected))[:10]
        end = str(refresh_to or to_date or (eligible_through or expected))[:10]
        for value in (start, end):
            datetime.strptime(value, '%Y-%m-%d')
        if end > expected:
            raise ValueError('Requested session has not closed or calendar is unverified')
        planned_sessions = expected_sessions_in_range(start, end, calendar) if start <= end else []
        ledger = build_session_ledger(root, calendar, through_date=max(expected, end), now=now_vn, persist=persist_ledger)
        if not planned_sessions:
            return {
                'action': 'NO_OP',
                'timing': timing,
                'latest_published_trading_date': ledger['latest_published_trading_date'],
                'latest_expected_trading_date': expected,
                'allow_refresh': bool(refresh_from),
                'fetch_windows': [],
                'target_sessions': [],
                'missing_latest_sessions': [],
                'missing_mid_series_sessions': [],
                'partial_sessions': [],
                'incomplete_board_sessions': {},
                'retryable_validation_failed_sessions': [],
                'deferred_retry_sessions': [],
                'unpublished_ready_sessions': [],
                'invalid_retained_sessions': [],
                'recompute_indicators_from': None,
            }
        return {
            'action': 'COLLECT_AND_BUILD',
            'timing': timing,
            'latest_published_trading_date': ledger['latest_published_trading_date'],
            'latest_expected_trading_date': expected,
            'allow_refresh': bool(refresh_from),
            'fetch_windows': [{'start': start, 'end': end, 'expected_sessions': planned_sessions, 'mode': 'COLLECT'}],
            'target_sessions': planned_sessions,
            'missing_latest_sessions': planned_sessions,
            'missing_mid_series_sessions': [],
            'partial_sessions': [],
            'incomplete_board_sessions': {},
            'retryable_validation_failed_sessions': [],
            'deferred_retry_sessions': [],
            'unpublished_ready_sessions': [],
            'invalid_retained_sessions': [],
            'recompute_indicators_from': planned_sessions[0],
        }

    ledger = build_session_ledger(root, calendar, through_date=expected, now=now_vn, persist=persist_ledger)
    latest_pub = ledger['latest_published_trading_date']

    if eligible_through is None:
        return {
            'action': 'NOT_DUE',
            'timing': timing,
            'latest_published_trading_date': latest_pub,
            'latest_expected_trading_date': expected,
            'allow_refresh': False,
            'fetch_windows': [],
            'target_sessions': [],
            'missing_latest_sessions': [],
            'missing_mid_series_sessions': [],
            'partial_sessions': [],
            'incomplete_board_sessions': {},
            'retryable_validation_failed_sessions': [],
            'deferred_retry_sessions': [],
            'unpublished_ready_sessions': [],
            'invalid_retained_sessions': [],
            'recompute_indicators_from': None,
        }

    missing_latest: list[str] = []
    missing_mid: list[str] = []
    partial_sessions: list[str] = []
    incomplete_boards: dict[str, list[str]] = {}
    retryable_failed: list[str] = []
    deferred_retry: list[str] = []
    unpublished_ready: list[str] = []
    invalid_retained: list[str] = []
    actionable: list[str] = []

    use_retry_gate = bool(enforce_retry_policy) if enforce_retry_policy is not None else (config is not None or scheduled)
    rem_policy = None
    if latest_evidence_at is None:
        from src.eod_sync.scoped_quality import load_approved_remediation_policy
        rem_policy = load_approved_remediation_policy(root)
        if rem_policy and rem_policy.get('approved_at'):
            latest_evidence_at = str(rem_policy['approved_at'])
    has_approved_quarantine = bool(rem_policy and rem_policy.get('approved_quarantine_events'))
    eff_cfg = config if config is not None else (
        json.loads((root / 'configs/daily_ohlcv_sync.json').read_text(encoding='utf-8'))
        if (root / 'configs/daily_ohlcv_sync.json').is_file() else {}
    )

    trading_days = sorted(
        d for d, info in ledger['sessions'].items()
        if info['calendar_status'] == 'TRADING_DAY' and d <= eligible_through
    )

    for day in trading_days:
        info = ledger['sessions'][day]
        st = info['session_status']
        if st == 'PUBLISHED':
            continue
        remediated_after_attempt = False
        if (
            has_approved_quarantine
            and latest_evidence_at
            and info.get('last_attempt_at')
            and (not latest_pub or day > latest_pub)
        ):
            try:
                remediated_after_attempt = pd.Timestamp(latest_evidence_at) > pd.Timestamp(info['last_attempt_at'])
            except Exception:
                remediated_after_attempt = False
        if (
            not remediated_after_attempt
            and 'INVALID_RETAINED_HISTORY_REQUIRES_REFRESH' in info.get('error_summary', [])
            and all(info['boards'][b]['completed_sources'] == EXPECTED_SOURCES for b in BOARDS)
        ):
            invalid_retained.append(day)
            continue

        if use_retry_gate and st in ('VALIDATION_FAILED', 'PARTIAL') and int(info.get('retry_count', 0)) > 0:
            r_eval = evaluate_retry_eligibility(
                info, now_vn, config=eff_cfg, force_retry=force_retry, latest_evidence_at=latest_evidence_at
            )
            if not r_eval['eligible']:
                deferred_retry.append(day)
                continue

        actionable.append(day)
        bad_boards = [b for b in BOARDS if info['boards'][b]['session_status'] != 'PUBLISHED']
        if 0 < len(bad_boards) < len(BOARDS):
            incomplete_boards[day] = bad_boards
        if latest_pub and day < latest_pub:
            missing_mid.append(day)
        elif st == 'MISSING':
            missing_latest.append(day)
        if st == 'PARTIAL':
            partial_sessions.append(day)
        elif st == 'VALIDATION_FAILED':
            retryable_failed.append(day)
        elif st in ('COLLECTED', 'VALIDATED'):
            unpublished_ready.append(day)

    if not actionable:
        action = 'NOT_DUE' if (scheduled and eligible_through < expected) else 'NO_OP'
        return {
            'action': action,
            'timing': timing,
            'latest_published_trading_date': latest_pub,
            'latest_expected_trading_date': expected,
            'allow_refresh': False,
            'fetch_windows': [],
            'target_sessions': [],
            'missing_latest_sessions': missing_latest,
            'missing_mid_series_sessions': missing_mid,
            'partial_sessions': partial_sessions,
            'incomplete_board_sessions': incomplete_boards,
            'retryable_validation_failed_sessions': retryable_failed,
            'deferred_retry_sessions': deferred_retry,
            'unpublished_ready_sessions': unpublished_ready,
            'invalid_retained_sessions': invalid_retained,
            'recompute_indicators_from': None,
        }

    # Group actionable trading days into contiguous windows where no PUBLISHED trading day sits in between
    windows: list[list[str]] = []
    idx_map = {d: i for i, d in enumerate(trading_days)}
    for day in actionable:
        if not windows:
            windows.append([day])
        else:
            prev_day = windows[-1][-1]
            # Contiguous in trading_days sequence means only non-trading days (if any) exist between prev_day and day
            if idx_map[day] == idx_map[prev_day] + 1:
                windows[-1].append(day)
            else:
                windows.append([day])

    fetch_windows = []
    for win in windows:
        w_start, w_end = win[0], win[-1]
        # Check if all days/boards in this window can be replayed from a single existing COLLECTED/VALIDATED run
        candidate_runs = set()
        can_replay_all = True
        for d in win:
            for b in BOARDS:
                b_info = ledger['sessions'][d]['boards'][b]
                if b_info.get('can_replay_without_network') and b_info.get('latest_run'):
                    candidate_runs.add(b_info['latest_run'])
                else:
                    can_replay_all = False
        if can_replay_all and len(candidate_runs) == 1:
            fetch_windows.append({
                'start': w_start,
                'end': w_end,
                'expected_sessions': win,
                'mode': 'REPLAY_READY_RUN',
                'run': next(iter(candidate_runs)),
            })
        else:
            fetch_windows.append({
                'start': w_start,
                'end': w_end,
                'expected_sessions': win,
                'mode': 'COLLECT',
            })

    all_replay = all(w['mode'] == 'REPLAY_READY_RUN' for w in fetch_windows)
    return {
        'action': 'REPLAY_EXISTING_RUN' if all_replay else 'COLLECT_AND_BUILD',
        'timing': timing,
        'latest_published_trading_date': latest_pub,
        'latest_expected_trading_date': expected,
        'allow_refresh': False,
        'fetch_windows': fetch_windows,
        'target_sessions': actionable,
        'missing_latest_sessions': missing_latest,
        'missing_mid_series_sessions': missing_mid,
        'partial_sessions': partial_sessions,
        'incomplete_board_sessions': incomplete_boards,
        'retryable_validation_failed_sessions': retryable_failed,
        'deferred_retry_sessions': deferred_retry,
        'unpublished_ready_sessions': unpublished_ready,
        'invalid_retained_sessions': invalid_retained,
        'recompute_indicators_from': actionable[0],
    }
