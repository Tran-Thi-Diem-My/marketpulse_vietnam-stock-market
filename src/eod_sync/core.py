import hashlib
import json
import os
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
from collections.abc import Iterable, Iterator

import numpy as np
import pandas as pd
from src.eod_history import normalize_dates, deduplicate_analysis_records

VN = ZoneInfo('Asia/Ho_Chi_Minh')
KEYS = ['board', 'symbol', 'tradingDate']
BOARDS = {'HOSE': 'VNINDEX', 'HNX': 'HNXINDEX', 'UPCOM': 'UPCOMINDEX'}


def atomic_json(path: Path | str, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False, default=str)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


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


def latest_expected(now: datetime, calendar: dict, observed: Iterable[str] = ()) -> str:
    """Forecast only inside a bounded exchange calendar; observed sessions are evidence."""
    now = now.astimezone(VN)
    cutoff = now.date() if now.time() >= time(15, 5) else now.date() - timedelta(days=1)
    observed = {str(d)[:10] for d in observed if str(d)[:10] <= cutoff.isoformat()}
    if not (calendar['valid_from'] <= cutoff.isoformat() <= calendar['valid_through']):
        raise ValueError('CALENDAR_COVERAGE_UNKNOWN: extend verified exchange calendar')
    declared = set(calendar['trading_dates']) - set(calendar.get('closed_dates', []))
    dates = {d for d in declared | observed if d <= cutoff.isoformat()}
    if not dates:
        raise ValueError('No verified completed trading session')
    return max(dates)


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
