"""Compile F01-F03 evidence without collecting or publishing market data."""
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import platform
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_stage_f_acceptance import OUT, digest, raw_metadata


def read_text(name):
    data = (OUT / name).read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig')


def read(name):
    text = read_text(name)
    return json.JSONDecoder().raw_decode(text[text.index('{'):])[0]


def main():
    before, python = read('before.json'), read('python.json')
    browser, real, cycles = read('browser.json'), read('real_data_evidence.json'), read('e2e_cycles.json')
    linux_receipt = read('linux/linux_receipt.json') if (OUT / 'linux/linux_receipt.json').is_file() else None
    raw = raw_metadata()
    changed_raw = sorted(k for k, v in before['raw_size_mtime'].items() if raw.get(k) != v)
    added_raw = sorted(set(raw) - before['raw_size_mtime'].keys())
    changed_source = sorted(k for k, v in before['source_sha256'].items()
                            if not (ROOT / k).is_file() or digest(ROOT / k) != v)
    protected = [k for k in before['source_sha256'] if k.startswith('src/intraday/')
                 or k in ('src/market_indicators.py', 'src/market_regime_classifier.py',
                          'configs/market_regime.json', 'configs/hose_collection_calendar.json',
                          'configs/daily_ohlcv_sync.json', 'data/eod_sync/active.json',
                          'data/eod_sync/provisional_active.json')]
    protected_changed = sorted(set(protected) & set(changed_source))
    preservation = {'status': 'PASS' if not changed_raw and not added_raw and not protected_changed else 'FAIL',
                    'raw_files_compared_size_mtime': len(before['raw_size_mtime']),
                    'raw_changed_or_removed': changed_raw, 'raw_added': added_raw,
                    'protected_source_and_pointer_sha256': {k: digest(ROOT / k) for k in protected},
                    'protected_changed': protected_changed, 'changed_source_since_f_baseline': changed_source,
                    'limitation': 'Raw comparison uses size/mtime, not a full raw byte hash. Restored cloud files use SHA256.'}
    (OUT / 'preservation.json').write_text(json.dumps(preservation, indent=2) + '\n', encoding='utf-8')
    criteria = [
        ('Latest missing session', 'delayed_missing_session_or_board_never_passes'),
        ('Mid-series gap', 'mid_series_missing_session_backfill'),
        ('Holidays / calendar', 'calendar_session_close_weekend_holiday_and_unknown'),
        ('07:30 backfill', '0730_scheduled_backfills_prior_session'),
        ('NO_OP zero SSI', '0730_scheduled_backfills_prior_session'),
        ('Bounded retry', 'bounded_retry_prevents_infinite_loop'),
        ('Independent Provisional', 'provisional_publication_channel_isolation'),
        ('Historical retained', 'crash_before_commit_retains_old_active'),
        ('Restore / publication lifecycle', '20_step_cloud_runner_linux_acceptance'),
        ('Rollback', 'rollback_uses_committed_ancestry'),
        ('Dashboard fault isolation', 'failed_historical_channel_does_not_prevent'),
        ('Credential error redaction', 'provider_errors_do_not_echo_credential'),
        ('VN-Index reconnect / persistence', 'reconnect_resubscribe_and_persist'),
    ]
    matrix = [{'criterion': title, 'evidence_level': 'isolated_fixture',
               'test_ids': [t for t in python['test_ids'] if key in t]} for title, key in criteria]
    if any(not row['test_ids'] for row in matrix):
        raise ValueError('Acceptance criterion has no matching test ID')
    matrix += [
        {'criterion': 'Real Google Drive cold restore and channel hydration',
         'evidence_level': 'live_readonly', 'file': 'real_data_evidence.json',
         'status': real['cloud']['real_restored_data']['status']},
        {'criterion': 'Real Linux SSI / cloud publication', 'evidence_level': 'prior_stage_E_live',
         'run_id': 46029289868, 'current_F_code_rerun': False},
        {'criterion': 'Laptop off', 'evidence_level': 'architecture_and_prior_hosted_runner',
         'physical_shutdown_trial_in_F': False, 'status': 'NOT_PHYSICALLY_TESTED'},
    ]
    if linux_receipt:
        matrix.append({'criterion': 'Current F Linux acceptance', 'evidence_level': 'current_F_github_hosted',
                       'receipt': 'linux/linux_receipt.json', 'run_id': linux_receipt['run_id'],
                       'commit_sha': linux_receipt['commit_sha'], 'status': linux_receipt['status'],
                       'production_cloud_writes': 0, 'physical_shutdown_trial_in_F': False})
    (OUT / 'e2e_matrix.json').write_text(json.dumps(matrix, indent=2) + '\n', encoding='utf-8')
    node = read_text('node.log')
    node_pass = 'pass 26' in node and 'fail 0' in node
    lint = read_text('lint.log')
    build = read_text('build.log')
    frontend_pass = node_pass and 'error TS' not in lint and 'built in' in build
    stats = browser['stats']
    regression_pass = (python['status'] == 'PASS' and frontend_pass and stats['expected'] == 13
                       and not any(stats[k] for k in ('unexpected', 'flaky', 'skipped')))
    docs = ['README.md', '.env.example', 'requirements-eod-lock.txt', 'docs/system_architecture.md',
            'docs/data_dictionary.md', 'docs/eod_quality_policies.md', 'docs/eod_operations.md',
            'docs/github_actions_daily_eod.md']
    report = {'scope': ['TASK-F01', 'TASK-F02', 'TASK-F03'], 'excluded': ['TASK-F04'],
              'checked_at_utc': datetime.now(timezone.utc).isoformat(),
              'F01': 'PASS' if regression_pass else 'FAIL',
              'F02': 'PARTIAL_PHYSICAL_SHUTDOWN_NOT_TESTED' if linux_receipt and linux_receipt['status'] == 'PASS'
                     else 'PARTIAL_PHYSICAL_SHUTDOWN_AND_CURRENT_F_LINUX_ROLLOUT_NOT_TESTED',
              'F03': 'PASS' if all((ROOT / f).is_file() for f in docs) else 'FAIL',
              'preservation': preservation['status'],
              'python_unique_tests': python['unique_test_ids'], 'python_seconds': python['seconds'],
              'node_tests_passed': 26 if node_pass else None, 'browser': stats,
              'lint_pass': 'error TS' not in lint, 'build_pass': 'built in' in build,
              'real_cloud_restore': real['cloud']['real_restored_data']['status'],
              'fixture_multi_cycle': cycles['status'],
              'runtime': {'os': platform.platform(), 'python': platform.python_version(),
                          'dependencies': {p: importlib.metadata.version(p) for p in
                                           ('pandas', 'numpy', 'requests', 'python-dotenv', 'tzdata')}},
              'linux_acceptance': linux_receipt,
              'new_live_ssi_requests': linux_receipt['live_ssi_requests'] if linux_receipt else 0,
              'cloud_data_writes': 0, 'production_head_changes': 0,
              'documentation': docs}
    (OUT / 'verification.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('F01', 'F02', 'F03', 'preservation', 'python_unique_tests')}))
    return 0 if regression_pass and preservation['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
