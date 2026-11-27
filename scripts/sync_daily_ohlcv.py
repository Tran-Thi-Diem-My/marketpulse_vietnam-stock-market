"""Independent daily SSI synchronization; run --help for safe backfill/replay options."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_sync.core import (
    VN,
    atomic_json,
    build_session_ledger,
    build_update_plan,
    exclusive_lock,
    posix_relpath,
    resolve_manifest_path,
)
from src.eod_sync.client import DailySSI
from src.eod_sync.collect import collect
from src.eod_active import processed_dir


def execute_sync(
    root: Path,
    now: datetime | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    refresh_from: str | None = None,
    refresh_to: str | None = None,
    collect_only: bool = False,
    replay: Path | str | None = None,
    scheduled: bool = False,
    publish_provisional: bool = False,
    client_factory=None,
) -> tuple[int, dict]:
    root = Path(root).resolve()
    config = json.loads((root / 'configs/daily_ohlcv_sync.json').read_text(encoding='utf-8'))
    now_vn = (now or datetime.now(VN)).astimezone(VN)
    store = root / 'data/eod_sync'
    status_path = store / 'status.json'
    import pandas as pd

    synced = None
    status = {
        'status': 'SYNCING',
        'started_at': now_vn.isoformat(),
        'latest_synced_trading_date': synced,
        'latest_available_trading_date': None,
        'latest_expected_trading_date': None,
        'api_health': 'NOT_CHECKED',
    }
    try:
        with exclusive_lock(store / 'sync.lock'):
            try:
                current = pd.read_csv(processed_dir(root) / 'market_ohlcv_full.csv')
                synced = str(current.tradingDate.max())[:10] if len(current) else None
                status['latest_synced_trading_date'] = synced
                calendar = json.loads((root / config['calendar']).read_text(encoding='utf-8'))
                plan = build_update_plan(
                    root,
                    calendar,
                    now=now_vn,
                    config=config,
                    scheduled=scheduled,
                    from_date=from_date,
                    to_date=to_date,
                    refresh_from=refresh_from,
                    refresh_to=refresh_to,
                    replay=replay,
                    persist_ledger=True,
                )
                expected = plan['latest_expected_trading_date']
                status['latest_expected_trading_date'] = expected
                status['timing'] = plan['timing']
                status['update_plan'] = {
                    'action': plan['action'],
                    'target_sessions': plan['target_sessions'],
                    'missing_latest_sessions': plan['missing_latest_sessions'],
                    'missing_mid_series_sessions': plan['missing_mid_series_sessions'],
                    'partial_sessions': plan['partial_sessions'],
                    'incomplete_board_sessions': plan['incomplete_board_sessions'],
                    'retryable_validation_failed_sessions': plan['retryable_validation_failed_sessions'],
                    'deferred_retry_sessions': plan.get('deferred_retry_sessions', []),
                    'unpublished_ready_sessions': plan['unpublished_ready_sessions'],
                }
                atomic_json(status_path, status)

                if plan['action'] in ('NO_OP', 'NOT_DUE'):
                    is_complete = (
                        not plan['target_sessions']
                        and not plan['invalid_retained_sessions']
                        and synced is not None
                        and synced >= (plan['timing']['backfill_eligible_through'] or expected)
                    )
                    status.update(
                        status='UP_TO_DATE' if (is_complete and synced >= expected) else 'STALE',
                        latest_available_trading_date=synced,
                        api_health='NOT_CHECKED',
                        note=(
                            'Waiting for official EOD readiness window; prior sessions complete'
                            if plan['action'] == 'NOT_DUE'
                            else 'No missing expected sessions; no HTTP freshness claim'
                        ),
                        finished_at=datetime.now(VN).isoformat(),
                    )
                    atomic_json(status_path, status)
                    return (0 if (status['status'] == 'UP_TO_DATE' or plan['action'] == 'NOT_DUE') else 2), status

                load_dotenv(root / '.env')
                from src.eod_sync.pipeline import validate_and_build

                windows = (
                    [{'mode': 'OFFLINE_REPLAY', 'run': plan['replay_run'], 'expected_sessions': []}]
                    if plan['action'] == 'OFFLINE_REPLAY'
                    else plan['fetch_windows']
                )

                for window in windows:
                    w_mode = window['mode']
                    if w_mode in ('OFFLINE_REPLAY', 'REPLAY_READY_RUN'):
                        run = resolve_manifest_path(root, window['run'], store / 'runs')
                        status['api_health'] = 'OFFLINE_REPLAY'
                    else:
                        start, end = window['start'], window['end']
                        run = store / 'runs' / f'{start}_{end}'
                        if (run / 'collection.json').exists():
                            col_prev = json.loads((run / 'collection.json').read_text(encoding='utf-8'))
                            if not col_prev.get('failures') and (run / 'validation.json').exists():
                                # Previous complete collection already validated and failed (e.g. delayed/empty SSI data):
                                # create a fresh immutable run to re-query SSI without overwriting old evidence.
                                run = store / 'runs' / f'{start}_{end}_{now_vn:%Y%m%dT%H%M%S}'
                            else:
                                # Collection had transient HTTP symbol failures: remove stale manifest to resume checkpoints.
                                for stale_file in ('raw_manifest.json', 'validation.json'):
                                    if (run / stale_file).exists():
                                        (run / stale_file).unlink()
                        run.mkdir(parents=True, exist_ok=True)
                        atomic_json(
                            run / 'plan.json',
                            {
                                'start': start,
                                'end': end,
                                'expected_sessions': window['expected_sessions'],
                                'calendar_source': config['calendar'],
                                'allow_refresh': bool(refresh_from),
                            },
                        )
                        client = (
                            client_factory(config['requests_per_second'], run / 'http_events.jsonl')
                            if client_factory is not None
                            else DailySSI(config['requests_per_second'], run / 'http_events.jsonl')
                        )
                        failures = collect(client, root, run, start, end, config['workers'])
                        status['api_health'] = 'DEGRADED' if failures else 'OK'

                    status['run'] = posix_relpath(run, root)
                    if collect_only:
                        status.update(status='PARTIAL', reason='COLLECT_ONLY_NOT_VALIDATED')
                    else:
                        result = validate_and_build(root, run, allow_refresh=bool(refresh_from))
                        status.update(result)
                        if (
                            publish_provisional
                            and status.get('status') == 'PARTIAL'
                            and status.get('provisional_eligible')
                            and status.get('candidate')
                        ):
                            from src.eod_sync.pipeline import publish_provisional_release
                            prov_info = publish_provisional_release(root, candidate=status['candidate'], run=run)
                            status['provisional_release'] = prov_info['release']
                            status['provisional_release_id'] = prov_info['release_id']
                            status['provisional_publication_status'] = 'PUBLISHED'
                        if status['status'] != 'UP_TO_DATE':
                            break

                build_session_ledger(root, calendar, through_date=expected, now=datetime.now(VN), persist=True)
                if status['status'] == 'UP_TO_DATE' and (
                    status.get('latest_synced_trading_date') is None
                    or status['latest_synced_trading_date'] < expected
                ):
                    status['status'] = 'STALE'
                status['finished_at'] = datetime.now(VN).isoformat()
                atomic_json(status_path, status)
                return (0 if status['status'] == 'UP_TO_DATE' else 2), status
            except Exception as exc:
                # Exception text from providers/URLs is deliberately excluded from public status.
                status.update(
                    status='ERROR',
                    api_health='ERROR',
                    error_type=type(exc).__name__,
                    finished_at=datetime.now(VN).isoformat(),
                )
                atomic_json(status_path, status)
                raise
    except BlockingIOError:
        return 0, {'status': 'ALREADY_RUNNING'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from-date')
    parser.add_argument('--to-date')
    parser.add_argument('--refresh-from')
    parser.add_argument('--refresh-to')
    parser.add_argument('--collect-only', action='store_true')
    parser.add_argument('--replay', type=Path, help='Rebuild from immutable collected run; no network')
    parser.add_argument('--scheduled', action='store_true')
    parser.add_argument('--publish-provisional', action='store_true', help='Publish eligible Provisional release without changing Historical active.json')
    parser.add_argument('--publish-provisional-candidate', type=Path, help='Directly publish an existing candidate to the Provisional channel')
    parser.add_argument('--rollback-provisional', nargs='?', const='__PREVIOUS__', help='Roll back Provisional active pointer to previous (or given) release')
    args = parser.parse_args()
    if args.rollback_provisional is not None:
        from src.eod_sync.pipeline import rollback_provisional_release
        target = None if args.rollback_provisional == '__PREVIOUS__' else args.rollback_provisional
        res = rollback_provisional_release(ROOT, target_release=target)
        print(json.dumps(res, ensure_ascii=True), flush=True)
        return 0
    if args.publish_provisional_candidate is not None:
        from src.eod_sync.pipeline import publish_provisional_release
        res = publish_provisional_release(ROOT, candidate=args.publish_provisional_candidate)
        print(json.dumps(res, ensure_ascii=True), flush=True)
        return 0
    code, result = execute_sync(
        ROOT,
        from_date=args.from_date,
        to_date=args.to_date,
        refresh_from=args.refresh_from,
        refresh_to=args.refresh_to,
        collect_only=args.collect_only,
        replay=args.replay,
        scheduled=args.scheduled,
        publish_provisional=args.publish_provisional,
    )
    if result.get('status') == 'ALREADY_RUNNING':
        print('ALREADY_RUNNING')
    elif result.get('update_plan', {}).get('action') == 'NOT_DUE' and result.get('status') == 'UP_TO_DATE':
        print(json.dumps(result, ensure_ascii=True), flush=True)
    else:
        print(json.dumps(result, ensure_ascii=True), flush=True)
    return code


if __name__ == '__main__':
    sys.exit(main())
