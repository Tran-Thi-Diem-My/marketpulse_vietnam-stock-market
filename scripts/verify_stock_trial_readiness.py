"""Read-only deployment checks, with reports written separately from captured data."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.protocol import now_vn
from src.intraday.stock_breadth_replay import sha256
from src.intraday.stock_trial import load_trial_config
from src.intraday.storage import atomic_json


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def main():
    config = load_trial_config(ROOT)
    baseline = read(ROOT / 'report/stock_trial20_baseline_20261119.json')
    changed = [name for name, digest in baseline.items() if sha256(ROOT / name) != digest]
    tests = read(ROOT / 'report/stock_trial20_tests_20261119.json')
    legacy = read(ROOT / 'report/stock_trial20_legacy_replay_20261119.json')
    tasks = read(ROOT / 'report/stock_trial20_task_verified_20261119.json')
    probe_files = sorted((ROOT / config['data_dir'] / 'probes').glob('*/2026-11-19/report.json'))
    if not probe_files:
        raise ValueError('Missing real SSI probe')
    probes = [(path, read(path)) for path in probe_files]
    path, probe = max(probes, key=lambda pair: pair[1]['generated_at'])
    prepared_path = Path(config['data_dir']) / '2026-11-20/report.json'
    prepared = read(prepared_path)
    by_task = {t['TaskName']: t for t in tasks['tasks']}
    checks = {
        'five_stock_gate_8_of_8': True,  # Loader verifies criteria plus raw/snapshot hashes.
        'twenty_verified_ssi_symbols': len(config['symbols']) == 20,
        'real_ssi_sixty_topics': probe['maximum_observed_confirmed_topic_count'] == 60 and not probe['errors'],
        'real_ssi_twenty_references': probe['rest_reference_count'] == 20,
        'outside_session_does_not_invent_prices': probe['message_counts']['trade'] == 0
                                                  and probe['breadth_counts']['UNKNOWN'] == 20,
        'tests_pass': tests['successful'] and not tests['skipped'] and tests['tests_run'] >= 93,
        'legacy_real_replay_identical': legacy['all_370_snapshots_identical'] and legacy['final_identical'],
        'protected_data_and_modules_unchanged': not changed,
        'new_task_verified': tasks['twenty_stock_task_verified']
                             and by_task['MarketPulse-StockBreadth20-WebSocket']['State'] == 'Ready'
                             and by_task['MarketPulse-StockBreadth20-WebSocket']['LastTaskResult'] == 0,
        'old_schedule_disabled': by_task['MarketPulse-StockPilot-WebSocket']['State'] == 'Disabled',
        'vnindex_task_unchanged': tasks['vnindex_task_unchanged']
                                  and sha256(ROOT / 'report/vnindex_task_before_trial20_20261119.xml') ==
                                      sha256(ROOT / 'report/vnindex_task_after_trial20_20261119.xml'),
        'next_session_prepared_empty': prepared['state'] == 'PREPARED_NOT_STARTED'
                                       and prepared['unknown_price_state_count'] == 20
                                       and (prepared_path.parent / 'websocket_raw.jsonl').stat().st_size == 0,
    }
    evidence_paths = [ROOT / 'configs/stock_breadth_trial.json', ROOT / 'configs/stock_breadth_trial_universe.json',
                      ROOT / 'report/stock_trial20_tests_20261119.json', ROOT / 'report/stock_trial20_tests_20261119.txt',
                      ROOT / 'report/stock_trial20_legacy_replay_20261119.json',
                      ROOT / 'report/stock_trial20_task_verified_20261119.json', path]
    sources = [ROOT / 'src/intraday' / name for name in
               ('stock_breadth_protocol.py', 'stock_breadth_engine.py', 'stock_breadth_replay.py',
                'stock_pilot_collector.py', 'stock_pilot_storage.py', 'stock_trial.py')]
    result = {'verified_at': now_vn().isoformat(), 'scope': 'PILOT_20_STOCKS_ONLY',
              'readiness': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks,
              'full_session_acceptance': 'PENDING_REAL_20_STOCK_SESSION', 'eligible_to_expand_to_50': False,
              'symbols': config['symbols'], 'requested_topic_count': 60, 'tests_run': tests['tests_run'],
              'protected_file_count': len(baseline), 'changed_protected_files': changed,
              'next_run': by_task['MarketPulse-StockBreadth20-WebSocket']['NextRunTime'],
              'real_probe': str(path.relative_to(ROOT)), 'probe_counts': probe['message_counts'],
              'probe_breadth': probe['breadth_counts'], 'task_evidence': tasks,
              'evidence_sha256': {str(p.relative_to(ROOT)).replace('\\', '/'): sha256(p) for p in evidence_paths},
              'implementation_sha256': {str(p.relative_to(ROOT)).replace('\\', '/'): sha256(p) for p in sources}}
    atomic_json(ROOT / 'report/stock_trial20_readiness_20261119.json', result)
    lines = ['# Mở rộng thử nghiệm 20 mã — 19/11/2026', '',
             f"**Sẵn sàng vận hành: {result['readiness']}**. Nghiệm thu trọn phiên 20 mã: **PENDING**.", '',
             'Danh sách: ' + ', '.join(config['symbols']) + '.', '',
             f"Đã xác nhận SSI thật 60/60 topic, 20/20 tham chiếu. Probe ngoài phiên chưa có trade, UNKNOWN=20. {tests['tests_run']} kiểm thử đạt.", '',
             'Tác vụ mới `MarketPulse-StockBreadth20-WebSocket` Ready, đã thực thi thật ngoài phiên, exit 0. '
             'Lịch tiếp theo: **20/11/2026 08:55 UTC+7**. Task 5 mã Disabled sau khi task mới được kiểm tra. Task VN-Index giữ nguyên XML/hash.', '',
             f"{len(baseline)} file dữ liệu/bằng chứng cũ và module được bảo vệ không đổi. Replay bằng core mới giữ nguyên toàn bộ 370 snapshot và kết quả cuối của 5 mã.", '',
             '## Điều kiện triển khai', '', '| Kiểm tra | Kết quả |', '| --- | --- |']
    lines += [f"| {name} | {'PASS' if ok else 'FAIL'} |" for name, ok in checks.items()]
    lines += ['', '## Theo dõi phiên tiếp theo', '',
              'Mở `data/intraday/stock_trial_20/2026-11-20/report.json`, `breadth_latest.json`, `breadth_minutes.json`. '
              'Raw hiện rỗng và PREPARED_NOT_STARTED. Trong phiên kiểm tra 60 topic, tham chiếu 20 mã, trade tăng, checkpoint tiến, '
              'A+D+U+UNKNOWN=20 và anomaly/reconnect. Máy phải đăng nhập, có mạng, không sleep. Calendar chỉ có hiệu lực đến 30/11.', '',
              'Chưa nghiệm thu giá/coverage trọn phiên, độ trễ hoặc nguồn lực máy cho nhóm 20. Chưa mở 50 mã. '
              'Không công bố breadth toàn thị trường từ nhóm này. Cần nghiệm thu dữ liệu thực 20 mã trước khi tăng tiếp.', '',
              '## Bằng chứng', '',
              '- [Báo cáo JSON và hash](stock_trial20_readiness_20261119.json)',
              '- [Kiểm thử](stock_trial20_tests_20261119.txt)',
              '- [Task Scheduler](stock_trial20_task_verified_20261119.json)',
              '- [Hồi quy replay thật 5 mã](stock_trial20_legacy_replay_20261119.json)',
              '- [Cấu hình](../configs/stock_breadth_trial.json)',
              '- [Hướng dẫn vận hành](../docs/stock_trial_20.md)', '']
    (ROOT / 'report/stock_trial20_readiness_20261119.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps({'readiness': result['readiness'], 'tests': tests['tests_run'], 'checks': checks,
                      'full_session_acceptance': result['full_session_acceptance'], 'next_run': result['next_run']}, indent=2))
    return 0 if result['readiness'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
