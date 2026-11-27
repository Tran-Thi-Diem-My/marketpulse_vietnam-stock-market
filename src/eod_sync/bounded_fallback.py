"""Opt-in research and bounded operational fallback using DailySSI; negative/reserved checkpoints survive restart."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4

import pandas as pd

from src.eod_sync.core import atomic_json, digest, exclusive_lock, resolve_manifest_path
from src.eod_sync.pipeline import validate_pair


def fallback_pairs(
    client,
    targets,
    folder,
    hypothesis_id,
    max_pairs=3,
    cooldown_minutes: float | None = None,
    max_retries: int = 2,
    force_retry: bool = False,
    evidence_token: str | None = None,
    now: datetime | None = None,
):
    """Explicit finite hypothesis only. No timer automatically retries negative stock-days without cooldown/evidence/force."""
    if not hypothesis_id or len(hypothesis_id) > 160:
        raise ValueError('A bounded technical hypothesis is required')
    if not 1 <= max_pairs <= 10 or len(targets) > max_pairs:
        raise ValueError('Fallback pair budget exceeded')
    if getattr(client, 'attempts', 2) > 2:
        raise ValueError('Use DailySSI with at most two transient attempts')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    with exclusive_lock(folder / 'fallback.lock'):
        path = folder / 'negative_checkpoints.json'
        ledger = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'schema_version': 1, 'records': {}}
        results = []
        for target in targets:
            board, symbol, day = target['board'], target['symbol'], target['trading_date']
            if board not in ('HOSE', 'HNX', 'UPCOM') or not re.fullmatch('[A-Z][A-Z0-9]{1,9}', symbol):
                raise ValueError('Unsafe fallback identity')
            datetime.strptime(day, '%Y-%m-%d')
            token = hashlib.sha256(json.dumps([board, symbol, day, hypothesis_id]).encode()).hexdigest()
            previous = ledger['records'].get(token)
            retry_count = 1
            history = []
            if previous:
                for name, sha in previous.get('source_sha256', {}).items():
                    try:
                        source = resolve_manifest_path(folder, name, folder)
                    except ValueError as exc:
                        raise ValueError('Fallback checkpoint integrity failure') from exc
                    if not source.is_file() or digest(source) != sha:
                        raise ValueError('Fallback checkpoint integrity failure')
                if previous['state'] == 'RESERVED':
                    results.append(dict(previous, decision='UNCERTAIN_REQUIRES_REVIEW'))
                    continue
                prev_retries = int(previous.get('retry_count', 1))
                new_evidence = evidence_token is not None and evidence_token != previous.get('evidence_token')
                cooldown_ready = False
                if cooldown_minutes is not None and previous.get('attempted_at') and prev_retries < max_retries:
                    elapsed = (now_utc - pd.Timestamp(previous['attempted_at']).tz_convert('UTC').to_pydatetime()).total_seconds() / 60.0
                    cooldown_ready = elapsed >= float(cooldown_minutes)
                if not (force_retry or new_evidence or cooldown_ready):
                    results.append(dict(previous, decision='SKIP_REPLAY_CHECKPOINT_NO_NEW_NETWORK'))
                    continue
                retry_count = prev_retries + 1
                history = list(previous.get('previous_attempts', [])) + [{
                    'attempt_id': previous.get('attempt_id'),
                    'attempted_at': previous.get('attempted_at'),
                    'pair_status': previous.get('pair_status'),
                    'source_sha256': previous.get('source_sha256', {}),
                }]
            batch = folder / (token[:20] if retry_count == 1 else f'{token[:20]}_retry{retry_count}')
            record = dict(
                target,
                hypothesis_id=hypothesis_id,
                state='RESERVED',
                attempted_at=now_utc.isoformat(),
                attempt_id=uuid4().hex,
                retry_count=retry_count,
                evidence_token=evidence_token,
                previous_attempts=history,
                decision='REQUESTING_EXACT_DAY',
                source_paths=[],
                source_sha256={},
            )
            ledger['records'][token] = record
            atomic_json(path, ledger)
            native = {}
            try:
                for kind, endpoint in [('ohlcv', '/api/v3/data/ohlc'), ('summary', '/api/v3/data/securitiesSummary')]:
                    query = {'symbol': symbol, 'from': day.replace('-', '/'), 'to': day.replace('-', '/')}
                    if kind == 'ohlcv':
                        query.update(timeFrame='1d', **{'from': query['from'] + ' 00:00:00', 'to': query['to'] + ' 23:59:59'})
                    native[kind] = client.pages(endpoint, query, batch / kind, symbol)
                    if any(r.get('symbol') != symbol or str(r.get('tradingDate', '')).replace('/', '-')[:10] != day for r in native[kind]):
                        raise ValueError('Fallback payload identity mismatch')
                    for source in sorted((batch / kind).glob('*.json')):
                        name = source.relative_to(folder).as_posix()
                        record['source_paths'].append(name)
                        record['source_sha256'][name] = digest(source)
                record.update(
                    state='COMPLETE',
                    pair_status=validate_pair(native['ohlcv'], native['summary']),
                    decision='NEGATIVE_CACHED_NO_AUTOMATIC_RETRY' if not native['ohlcv'] and not native['summary'] else 'NATIVE_EVIDENCE_READY_FOR_REVIEW',
                )
            except Exception as exc:
                record.update(state='FAILED_REQUIRES_REVIEW', error_type=type(exc).__name__, decision='NO_AUTOMATIC_RETRY')
            atomic_json(path, ledger)
            results.append(dict(record))
        return results
