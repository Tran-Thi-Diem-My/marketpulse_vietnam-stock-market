"""Read one durable quality checkpoint. No subscriptions, network or collector changes."""
import argparse
import json
from pathlib import Path
import sys
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.protocol import now_vn
from src.intraday.stock_breadth_protocol import timestamp
from src.intraday.trial_readiness import snapshot_checks


def quality_snapshot(folder, now):
    read = lambda name: json.loads((folder / name).read_text(encoding='utf-8'))
    report, snapshot = read('report.json'), read('breadth_latest.json')
    n = snapshot['N']
    active = report['state'] == 'SUBSCRIBED'
    checkpoint_age = (now - timestamp(report['checkpoint_at'])).total_seconds()
    checks = {'snapshot_invariant': snapshot_checks(snapshot),
              'same_session_references': report['rest_reference_count'] == n
                  and set(read('references.json')['data']) == set(snapshot['symbols'])
                  and all(str(row.get('tradingDate', '')).replace('/', '-') == report['session_date']
                          for row in read('references.json')['data'].values()),
              'schema_clean': report['invalid_messages'] == 0 and report['source_date_mismatch_messages'] == 0,
              'units_verified': report['verified_price_unit_count'] == n,
              'all_prices_observed': report['unknown_price_state_count'] == 0,
              'exact_current_topics': report['current_confirmed_topic_count'] == 3*n if active else None,
              'checkpoint_fresh': 0 <= checkpoint_age <= 45 if active else None,
              'volume_and_engine_alerts_resolved': not report['breadth_engine_anomalies']}
    return {'session_date': report['session_date'], 'checked_at': now.isoformat(),
            'state': report['state'], 'scope': snapshot['scope'], 'N': n,
            'status': 'PASS_CHECKPOINT_ONLY' if all(v is not False for v in checks.values()) else 'PARTIAL',
            'checks': checks, 'trade_count': report['message_counts']['trade'],
            'unknown_count': snapshot['UNKNOWN'], 'checkpoint_age_seconds': checkpoint_age,
            'volume_alert_count': report['breadth_engine_stats'].get('APPLIED_WITH_VOLUME_GAP', 0),
            'reconnect_attempts': report['reconnect_count'],
            'not_measured_here': ['source event completeness', 'independent price reconciliation',
                                  'live p95 lag', 'CPU/RSS/disk', 'exact subscription identities'],
            'note': 'Closed sessions do not fail freshness/current-topic checks. PASS_CHECKPOINT_ONLY is not activation approval.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True, type=lambda s: datetime.strptime(s, '%Y-%m-%d').date())
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = quality_snapshot(ROOT / 'data/intraday/stock_trial_20' / str(args.date), now_vn())
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(payload, encoding='utf-8')
    print(payload)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
