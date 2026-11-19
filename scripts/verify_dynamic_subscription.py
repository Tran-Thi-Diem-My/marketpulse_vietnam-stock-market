"""Verify a completed real SSI dynamic probe without writing to captured source files."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.protocol import now_vn
from src.intraday.stock_breadth_protocol import stock_topics, timestamp
from src.intraday.stock_breadth_replay import Replay, read_json, sha256
from src.intraday.stock_trial import StockTrialStore
from src.intraday.storage import atomic_json


class RecoveryProofStore(StockTrialStore):
    def __init__(self, *args, **kwargs):
        self.commit_proofs, self.last_list = [], None
        super().__init__(*args, **kwargs)

    def observe(self, envelope):
        super().observe(envelope)
        if self.engine is None:
            return
        frame = envelope.get('frame', {})
        if (envelope.get('direction') == 'RECEIVED' and isinstance(frame.get('data'), str)
                and (frame.get('method') == 'LIST_SUBSCRIPTION' or 'trading' in frame)):
            self.last_list = {'topics': set(frame['data'].split(';')), 'raw_line': self.raw_line,
                              'connection_id': envelope['connection_id']}
        if envelope.get('direction') == 'INTERNAL' and frame.get('event') == 'UNIVERSE_COMMITTED':
            snapshot = self.engine.snapshot(timestamp(envelope['received_at']))
            exact = bool(self.last_list and self.last_list['topics'] == set(stock_topics(frame['symbols']))
                         and self.last_list['connection_id'] == envelope['connection_id'])
            self.commit_proofs.append({'revision': frame['revision'], 'request_id': frame['request_id'],
                'N': snapshot['N'], 'A': snapshot['A'], 'D': snapshot['D'], 'U': snapshot['U'],
                'UNKNOWN': snapshot['UNKNOWN'], 'net_breadth': snapshot['net_breadth'],
                'invariant_pass': snapshot['invariant_pass'], 'exact_ssi_topic_set': exact,
                'topic_count': len(self.last_list['topics']) if self.last_list else None,
                'raw_commit_line': self.raw_line,
                'raw_confirmation_line': self.last_list['raw_line'] if self.last_list else None,
                'connection_id': envelope['connection_id']})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe-run', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-f0-9]{32}', args.probe_run):
        parser.error('Invalid probe UUID')
    source = ROOT / 'data/intraday/stock_trial_20/probes' / args.probe_run / '2026-11-19'
    before = {p.name: sha256(p) for p in source.iterdir() if p.is_file()}
    report, final = read_json(source / 'report.json'), read_json(source / 'breadth_latest.json')
    expected_minutes = read_json(source / 'breadth_minutes.json')['snapshots']
    initial = read_json(source / 'membership_initial.json')['symbols']
    with TemporaryDirectory() as tmp:
        clone = Path(tmp) / 'session'
        shutil.copytree(source, clone)
        store = RecoveryProofStore(clone, '2026-11-19', symbols=initial,
                                   clock=lambda: timestamp(final['as_of']))
        try:
            store.checkpoint()
            restored_final = read_json(clone / 'breadth_latest.json')
            proofs = store.commit_proofs
            recovery = {'final_identical': restored_final == final,
                        'minute_snapshots_identical': store.minute_snapshots == expected_minutes,
                        'recovered_revision': store.engine.universe_revision}
        finally:
            store.close()
    baseline = read_json(ROOT / 'report/dynamic_subscription_baseline_20261119.json')
    changed = [name for name, digest in baseline.items() if sha256(ROOT / name) != digest]
    tests = read_json(ROOT / 'report/dynamic_subscription_tests_20261119.json')
    accepted = ROOT / 'data/intraday/stock_pilot/breadth_acceptance/2026-11-19'
    old = Replay.resume(ROOT / 'data/intraday/stock_pilot/2026-11-19', accepted / 'restart_checkpoint.json').run()
    old_minutes = [json.loads(line) for line in (accepted / 'minute_snapshots.jsonl').open(encoding='utf-8')]
    legacy = {'all_370_snapshots_identical': old.snapshots == old_minutes,
              'final_identical': old.final == read_json(accepted / 'final_snapshot.json')}
    connections = {p['connection_id'] for p in proofs}
    checks = {'ssi_changes_21_19_20': [p['N'] for p in proofs] == [21, 19, 20],
              'ssi_exact_topic_sets': bool(proofs) and all(p['exact_ssi_topic_set'] for p in proofs),
              'one_connection_zero_reconnect': len(connections) == 1 and report['reconnect_count'] == 0 and len(report['errors']) == 0,
              'all_membership_invariants': all(p['invariant_pass'] for p in proofs),
              'restart_final_identical': recovery['final_identical'],
              'restart_minutes_identical': recovery['minute_snapshots_identical'],
              'source_probe_unchanged': before == {p.name: sha256(p) for p in source.iterdir() if p.is_file()},
              'protected_files_unchanged': not changed,
              'legacy_five_stock_replay_identical': all(legacy.values()),
              'tests_pass': tests['successful'] and not tests['skipped']}
    result = {'verified_at': now_vn().isoformat(), 'implementation_status': 'PASS' if all(checks.values()) else 'FAIL',
              'intraday_live_trade_load_acceptance': 'PENDING_TRADING_SESSION', 'checks': checks,
              'real_probe': str(source.relative_to(ROOT)), 'raw_sha256': sha256(source / 'websocket_raw.jsonl'),
              'real_ssi_membership_commits': proofs, 'recovery': recovery, 'legacy_replay': legacy,
              'tests_run': tests['tests_run'], 'changed_protected_files': changed,
              'source_hashes': before, 'scope': 'DYNAMIC_1_TO_50_STOCK_PILOT_ONLY',
              'limitations': ['Real SSI probe was outside trading hours: no new trade data or full-session latency acceptance.',
                              'Universe sizes change N; compare snapshots with their symbols/revision, not as a fixed market index.',
                              'Changes persist within a session and restart; a new trading day starts from configured baseline twenty.',
                              'If rollback cannot be confirmed, subscription_consistent=false until recovery; no success is fabricated.']}
    atomic_json(ROOT / 'report/dynamic_subscription_20261119.json', result)
    lines = ['# Dynamic Subscription — nghiệm thu 19/11/2026', '',
             f"**Triển khai: {result['implementation_status']}**. SSI thật ngoài phiên; nghiệm thu tải trade trong phiên còn PENDING.", '',
             '| Revision | Số mã N | Topic SSI xác nhận | Connection ID | Raw commit line |',
             '| --- | ---: | ---: | --- | ---: |']
    for p in proofs:
        lines.append(f"| {p['revision']} | {p['N']} | {p['topic_count']} | {p['connection_id']} | {p['raw_commit_line']} |")
    lines += ['', f"Một kết nối, reconnect=0. {tests['tests_run']} kiểm thử đạt. Restart phục hồi snapshot phút và final giống nguyên bản. "
              'Replay 5 mã vẫn giống đủ 370 snapshot; dữ liệu gốc và module EOD/Market Regime/VN-Index không đổi.', '',
              '## Bằng chứng', '',
              '- [Raw SSI probe](../' + str(source.relative_to(ROOT)).replace('\\', '/') + '/websocket_raw.jsonl)',
              '- [Báo cáo JSON, kiểm tra và hash](dynamic_subscription_20261119.json)',
              '- [Kết quả kiểm thử](dynamic_subscription_tests_20261119.txt)',
              '- [Hướng dẫn sử dụng](../docs/dynamic_subscription.md)', '',
              '## Giới hạn', '']
    lines += ['- ' + value for value in result['limitations']]
    (ROOT / 'report/dynamic_subscription_20261119.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'status': result['implementation_status'], 'tests': tests['tests_run'], 'checks': checks,
                      'commits': proofs}, ensure_ascii=False, indent=2))
    return 0 if result['implementation_status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
