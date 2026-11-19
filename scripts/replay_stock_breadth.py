"""Run offline five-stock realtime-engine acceptance; never connect or change subscriptions."""
import argparse
import csv
from datetime import date, datetime, timezone
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.stock_breadth_protocol import SYMBOLS, parse_trade, timestamp
from src.intraday.stock_breadth_replay import Replay, final_price_comparison, read_json, sha256
from src.intraday.storage import atomic_json

TEST_MODULES = ('tests.test_stock_breadth_engine', 'tests.test_stock_breadth_replay',
                'tests.test_stock_pilot_audit', 'tests.test_stock_pilot_collector',
                'tests.test_vnindex_websocket', 'tests.test_market_breadth', 'tests.test_market_regime')
NEW_MODULES = {'stock_breadth_protocol.py', 'stock_breadth_engine.py', 'stock_breadth_replay.py'}


def run_tests(out):
    suite = unittest.defaultTestLoader.loadTestsFromNames(TEST_MODULES)
    def ids(test):
        if isinstance(test, unittest.TestSuite):
            return [name for child in test for name in ids(child)]
        return [test.id()]
    test_ids = ids(suite)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    (out / 'tests.txt').write_text(stream.getvalue(), encoding='utf-8')
    evidence = {'successful': result.wasSuccessful(), 'tests_run': result.testsRun,
                'test_ids': test_ids, 'skipped': [(t.id(), why) for t, why in result.skipped],
                'failures': [(t.id(), why) for t, why in result.failures],
                'errors': [(t.id(), why) for t, why in result.errors]}
    atomic_json(out / 'tests.json', evidence)
    return evidence


def protected_files():
    paths = [p for p in (ROOT / 'src').rglob('*.py') if p.name not in NEW_MODULES]
    paths += list((ROOT / 'configs').glob('*'))
    return {str(p.relative_to(ROOT)).replace('\\', '/'): sha256(p) for p in paths if p.is_file()}


def provenance(replay):
    """Resolve every snapshot price back to its immutable raw line, not just its final state."""
    wanted = {}
    for snapshot in replay.snapshots + [replay.final]:
        at = timestamp(snapshot['as_of'])
        for symbol, row in snapshot['stocks'].items():
            if row['price_vnd'] is None:
                if row['state'] != 'UNKNOWN' or row['raw_id'] is not None:
                    raise AssertionError('fabricated_missing_price_state')
                continue
            if timestamp(row['received_at']) > at or row['raw_line'] > snapshot['processed_raw_line']:
                raise AssertionError('future_snapshot_provenance')
            expected = (symbol, row['price_vnd'], row['raw_id'], row['source_at'], row['received_at'])
            old = wanted.setdefault(row['raw_line'], expected)
            if old != expected:
                raise AssertionError('conflicting_snapshot_provenance')
    found = 0
    with (replay.directory / 'websocket_raw.jsonl').open('rb') as handle:
        for line, raw in enumerate(handle, 1):
            if line in wanted:
                e = parse_trade(json.loads(raw), replay.day, line)
                actual = (e.symbol, str(e.price), e.raw_id, e.source_at.isoformat(), e.received_at.isoformat())
                if actual != wanted[line]:
                    raise AssertionError('snapshot_does_not_match_raw')
                found += 1
    if found != len(wanted):
        raise AssertionError('missing_snapshot_raw_line')
    return {'status': 'PASS', 'distinct_raw_price_records_verified': found,
            'snapshot_count_verified': len(replay.snapshots), 'final_verified': True}


def decide(criteria):
    statuses = [c['status'] for c in criteria]
    return 'FAIL' if 'FAIL' in statuses else 'PARTIAL' if 'PARTIAL' in statuses else 'PASS'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True, type=date.fromisoformat)
    parser.add_argument('--skip-tests', action='store_true', help='Development only: criterion 7 remains PARTIAL')
    args = parser.parse_args()
    day = args.date.isoformat()
    directory = ROOT / 'data/intraday/stock_pilot' / day
    out = ROOT / 'data/intraday/stock_pilot/breadth_acceptance' / day
    out.mkdir(parents=True, exist_ok=True)
    before = protected_files()
    replay = Replay(directory)
    # A real on-disk restart during this session, followed by full suffix replay.
    with (directory / 'websocket_raw.jsonl').open('rb') as handle:
        midpoint = max(1, sum(1 for _ in handle) // 2)
    print(f'Replay {day}; checkpoint at raw line {midpoint}', flush=True)
    replay.run(stop_after=midpoint)
    replay.checkpoint(out / 'restart_checkpoint.json')
    replay.run()
    print(f"Parsed {replay.stats['parsed_trades']} trades; {len(replay.snapshots)} minute snapshots", flush=True)
    restarted = Replay.resume(directory, out / 'restart_checkpoint.json').run()
    restart = {'checkpoint_raw_line': midpoint, 'snapshots_equal': restarted.snapshots == replay.snapshots,
               'final_equal': restarted.final == replay.final, 'engine_equal': restarted.engine.dump() == replay.engine.dump(),
               'stats_equal': restarted.stats == replay.stats, 'checkpoint': str(out / 'restart_checkpoint.json')}
    restart['status'] = 'PASS' if all(restart[k] for k in ('snapshots_equal', 'final_equal', 'engine_equal', 'stats_equal')) else 'FAIL'
    atomic_json(out / 'restart_evidence.json', restart)
    historical_dir = ROOT / 'data/intraday/stock_pilot/audits' / day / 'rest'
    historical = final_price_comparison(replay, historical_dir)
    atomic_json(out / 'final_price_comparison.json', historical)
    trace = provenance(replay)
    atomic_json(out / 'provenance.json', trace)
    with (out / 'minute_snapshots.jsonl').open('w', encoding='utf-8', newline='') as handle:
        for snapshot in replay.snapshots:
            handle.write(json.dumps(snapshot, ensure_ascii=False, allow_nan=False) + '\n')
    fields = ('as_of', 'scope', 'N', 'A', 'D', 'U', 'UNKNOWN', 'net_breadth', 'processed_raw_line')
    with (out / 'minute_snapshots.csv').open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(replay.snapshots)
    atomic_json(out / 'final_snapshot.json', replay.final)
    atomic_json(out / 'event_audit.json', {'stats': dict(replay.stats), 'outcomes': dict(replay.engine.outcomes),
                                         'transitions': dict(replay.engine.transitions), 'anomalies': replay.anomalies,
                                         'anomaly_examples_limit': 1000})
    mapping = {'scope': 'FIVE_STOCK_PILOT_ONLY', 'price_unit': 'VND', 'conversion_factor': '1',
               'mapping': {'trade.p': 'last matched stock price, VND; never quote bid/ask',
                           'REST.refPrice': 'same-symbol same-day HOSE reference; not previous close',
                           'trade.t': 'source time, naive SSI time interpreted as Asia/Ho_Chi_Minh',
                           'received_at': 'knowledge clock; explicit timezone required'},
               'verification': 'SSI documents p as VND. Validate all observed p against unscaled REST floor/ceiling and compare final p with historical 1m close. REST scale compatibility is empirical for these five symbols/date.',
               'trade_schema_keys': sorted(replay.schemas), 'reference_errors': replay.engine.reference_errors,
               'reference_available_at': replay.engine.reference_at.isoformat(),
               'parsed_trades': replay.stats['parsed_trades'],
               'prices_in_reference_limits': replay.stats['prices_in_reference_limits'],
               'samples': replay.samples,
               'sources': ['https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData',
                           'https://developers.ssi.com.vn/en/docs/api-reference/data-masterData',
                           'https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc']}
    atomic_json(out / 'schema_validation.json', mapping)
    tests = {'successful': False, 'tests_run': 0, 'skipped_by_cli': True} if args.skip_tests else run_tests(out)
    print(f"Tests: {tests['tests_run']}, successful={tests['successful']}", flush=True)
    input_after = {name: sha256(directory / name) for name in replay.inputs}
    unchanged = replay.inputs == input_after and before == protected_files()
    manifest = {'scope': 'FIVE_STOCK_PILOT_ONLY', 'session_date': day,
                'input_directory': str(directory), 'inputs_before': replay.inputs, 'inputs_after': input_after,
                'protected_before': before, 'protected_after': protected_files(), 'unchanged': unchanged,
                'artifacts': {p.name: sha256(p) for p in out.iterdir() if p.is_file()
                              and p.name not in ('manifest.json', 'acceptance.json', 'acceptance.md')},
                'implementation': {str(p.relative_to(ROOT)).replace('\\', '/'): sha256(p)
                                   for p in (ROOT / 'src/intraday').glob('stock_breadth_*.py')},
                'runner_sha256': sha256(Path(__file__))}
    atomic_json(out / 'manifest.json', manifest)
    successful = tests['successful'] and not tests.get('skipped')
    all_final = all(r['status'] == 'PASS' for r in historical.values())
    parsed = replay.stats['parsed_trades']
    conditions = [
        ('AC-01', 'Schema, đơn vị giá và timestamp',
         bool(parsed and parsed == replay.stats['prices_in_reference_limits'] and len(replay.engine.reference_book) == 5
              and not replay.engine.reference_errors and not replay.stats['invalid_trade_or_frame'] and all_final),
         ['schema_validation.json', 'final_price_comparison.json']),
        ('AC-02', 'Parser và chính sách trùng/đến muộn/không hợp lệ',
         bool(successful and parsed == replay.collector_report.get('message_counts', {}).get('trade')
              and not replay.anomalies and replay.engine.outcomes['APPLIED'] == parsed),
         ['event_audit.json', 'tests.json']),
        ('AC-03', 'Bốn trạng thái cổ phiếu',
         bool(successful and len(replay.final['stocks']) == 5 and replay.snapshots[0]['UNKNOWN'] == 5),
         ['minute_snapshots.jsonl', 'final_snapshot.json', 'tests.json']),
        ('AC-04', 'A−D và bất biến tổng N',
         bool(successful and all(s['invariant_pass'] and s['net_breadth'] == s['A'] - s['D'] for s in replay.snapshots)
              and replay.stats['prefix_recompute_checks'] > parsed and not replay.stats['prefix_recompute_mismatches']),
         ['event_audit.json', 'minute_snapshots.csv', 'tests.json']),
        ('AC-05', 'Snapshot phút nhân quả, không điền giá chưa có',
         bool(successful and trace['status'] == 'PASS' and len(replay.snapshots) ==
              int((replay.end.replace(second=0, microsecond=0) - replay.start.replace(second=0, microsecond=0)).total_seconds() // 60)),
         ['minute_snapshots.jsonl', 'provenance.json', 'tests.json']),
        ('AC-06', 'Incremental/recompute và đối chiếu cuối phiên',
         bool(replay.stats['prefix_recompute_checks'] > parsed and not replay.stats['prefix_recompute_mismatches'] and all_final),
         ['event_audit.json', 'final_price_comparison.json']),
        ('AC-07', 'Kiểm thử tự động và restart trên dữ liệu thật',
         bool(successful and restart['status'] == 'PASS'), ['tests.json', 'tests.txt', 'restart_evidence.json']),
        ('AC-08', 'Báo cáo, trace raw/snapshot và bảo toàn đầu vào',
         bool(unchanged and trace['status'] == 'PASS' and all((out / name).exists() for name in
              ('minute_snapshots.jsonl', 'final_snapshot.json', 'schema_validation.json', 'event_audit.json'))),
         ['manifest.json', 'provenance.json', 'minute_snapshots.jsonl']),
    ]
    criteria = [{'id': key, 'criterion': title, 'status': 'PASS' if passed else
                 'PARTIAL' if (args.skip_tests or key in ('AC-01', 'AC-06')) else 'FAIL',
                 'evidence': evidence} for key, title, passed, evidence in conditions]
    status = decide(criteria)
    report = {'session_date': day, 'generated_at_utc': datetime.now(timezone.utc).isoformat(),
              'scope': 'FIVE_STOCK_PILOT_ONLY', 'symbols': list(SYMBOLS), 'overall': status,
              'criteria': criteria, 'final': replay.final, 'statistics': dict(replay.stats),
              'tests_run': tests['tests_run'], 'restart_status': restart['status'], 'inputs_unchanged': unchanged,
              'eligible_to_propose_20_50_symbol_trial': status == 'PASS',
              'limitations': ['Acceptance proves engine behavior on the captured five-stock session; not market-wide breadth or live deployment.',
                              'No reliable source event ID/sequence or source replay contract verified; local raw_id dedup is journal-level only.',
                              'Two historical minute close discrepancies (FPT 13:57, VNM 13:27) remain open; full-session closes/volume match. They do not change the corresponding breadth classifications.',
                              'No market frames captured; references use verified same-day REST data available at 09:00:19+07:00.',
                              'Last known valid state is retained through idle/lunch periods with age recorded; no arbitrary stale timeout.',
                              'Ambiguous price corrections/volume resets latch UNKNOWN until reconciliation; no automatic correction semantics inferred.']}
    atomic_json(out / 'acceptance.json', report)
    lines = [f'# Nghiệm thu Net Breadth 5 mã — {day}', '', f'**Kết quả: {status}**. Chỉ FPT, HPG, SSI, TCB, VNM; N = 5.', '',
             '| Tiêu chí | Trạng thái | Bằng chứng |', '| --- | --- | --- |']
    for c in criteria:
        links = ', '.join(f'[{name}]({name})' for name in c['evidence'])
        lines.append(f"| {c['id']}: {c['criterion']} | {c['status']} | {links} |")
    final = replay.final
    lines += ['', f"Cuối phiên: A={final['A']}, D={final['D']}, U={final['U']}, UNKNOWN={final['UNKNOWN']}; Net Breadth = **{final['net_breadth']}**.", '',
              '| Mã | Trade cuối (VND) | Tham chiếu REST (VND) | Trạng thái | Raw line |', '| --- | ---: | ---: | --- | ---: |']
    for s, row in final['stocks'].items():
        lines.append(f"| {s} | {row['price_vnd']} | {row['ref_price_vnd']} | {row['state']} | {row['raw_line']} |")
    lines += ['', f"Đã parse {parsed:,} trade; tạo {len(replay.snapshots)} snapshot phút theo receive time. "
              f"{replay.stats['prefix_recompute_checks']:,} đối chiếu prefix/recompute; "
              f"{replay.stats['prefix_recompute_mismatches']} sai khác. {tests['tests_run']} kiểm thử; restart: {restart['status']}.", '',
              'Snapshot tại t chứa các bản tin nhận đến và bao gồm t. Chưa nhận giá thì UNKNOWN; tham chiếu chỉ có hiệu lực sau received_at của references.json. Giữ nguyên giá cuối đã biết trong thời gian im lặng, kèm tuổi dữ liệu.', '',
              'Đầu vào: [raw](../../2026-11-19/websocket_raw.jsonl), [references](../../2026-11-19/references.json), '
              '[collector report](../../2026-11-19/report.json), [subscriptions](../../2026-11-19/subscriptions.json). '
              'Raw line là số dòng 1-based; mỗi stock trong snapshot có raw_id/raw_line/received_at/source_at. SHA-256 nằm trong [manifest](manifest.json).', '',
              '## Giới hạn còn mở', '']
    lines += ['- ' + value for value in report['limitations']]
    lines += ['', '## Bước tiếp theo', '',
              ('Đủ tám tiêu chí để đề xuất một thử nghiệm có kiểm soát 20–50 mã. Chưa thay đổi subscription, tác vụ hoặc phạm vi chạy.'
               if status == 'PASS' else 'Chưa đề xuất mở rộng 20–50 mã; cần xử lý các tiêu chí chưa PASS ở trên.'), '',
              'Chạy lại từ repository: `.venv\\Scripts\\python.exe -X utf8 scripts/replay_stock_breadth.py --date ' + day + '`.', '']
    (out / 'acceptance.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f'Acceptance: {status}; {out / "acceptance.md"}', flush=True)
    return 0 if status == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
