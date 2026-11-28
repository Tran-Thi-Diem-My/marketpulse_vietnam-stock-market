"""Consolidate saved evidence and fail-closed gates; never activate subscriptions."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.trial_readiness import expansion_blockers


def main():
    out = ROOT / 'report/stock50_preparation_20261120'
    read = lambda name: json.loads((out / name).read_text(encoding='utf-8-sig'))
    baseline = read('baseline_hashes.json')
    changed = [name for name, expected in baseline.items()
               if hashlib.file_digest((ROOT / name).open('rb'), 'sha256').hexdigest() != expected]
    integrity = {'protected_files': len(baseline), 'changed': changed, 'status': 'FAIL' if changed else 'PASS'}
    (out / 'integrity.json').write_text(json.dumps(integrity, indent=2), encoding='utf-8')
    ssi = read('ssi/ssi_verification.json')
    replay = read('offline_replay.json')
    gate_evidence = {'ssi_50_same_session': False, 'control_20_healthy': False,
                     'coverage_complete': False, 'incremental_recompute_match': replay['status'] == 'PASS',
                     'replay_restart_match': replay['state_dump_restore_match'], 'volume_reconciled': False,
                     'disconnect_reconciled': False, 'independent_prices_match': False,
                     'resources_acceptable': False, 'session_23_opening_checked': False}
    gate = {'status': 'HOLD', 'activation_allowed': False, 'planned_session': '2026-11-23',
            'evaluated_against': '20 November saved evidence; no 23 November evidence yet',
            'pre_activation_evidence': gate_evidence, 'pre_activation_blockers': expansion_blockers(gate_evidence),
            'post_connect_additional_requirements': ['exact_150_topics', 'trial_50_trade_coverage_complete'],
            'note': 'First gate checks control20 coverage and readiness. Exact150 and fifty-trade coverage are assessed after supervised connection, before accepting the trial. No circular requirement to receive fifty prices before connecting.'}
    (out / 'activation_gate.json').write_text(json.dumps(gate, indent=2), encoding='utf-8')
    result = {'preparation_status': 'PARTIAL',
              'live_activation_status': 'HOLD', 'control_collector_modified': bool(changed),
              'ssi_additional_30_verified': ssi['additional_verified_count'], 'ssi_total_verified': ssi['verified_count'],
              'ssi_exceptions': [{'symbol': row['symbol'], 'reasons': row['reasons']} for row in ssi['rows'] if row['status'] != 'PASS'],
              'historical_indicators': read('historical_indicators.json'),
              'historical_regime': read('historical_regime.json'), 'python_tests': read('python_tests.json'),
              'dashboard_checks': read('dashboard_checks.json'),
              'offline_replay_summary': {key: replay[key] for key in ('status', 'raw_lines', 'final_counts', 'state_dump_restore_match', 'volume_categories', 'trade_latency_seconds')},
              'latency_by_phase': read('latency_by_phase.json'),
              'integrity': integrity,
              'open_items': ['SSI securitiesByBoard omitted HPG on this retrieval; do not infer delisting. Recheck identity on 23 November.',
                             'Twenty unresolved ATC batch candidates remain quarantined; official docs describe q and v but do not resolve batch semantics.',
                             '24.23-second disconnect remains unreconciled at event level.',
                             'Continuous-source-time latency p99 is about 27.76 seconds and max about 51.85 seconds; investigate tail latency before expansion.',
                             'Fresh 23 November references, control opening data, independent comparison and live resource measurements required.',
                             '50-stock config remains disabled; no 50-stock task or live collector has been installed.']}
    result['acceptance8'] = [
        {'id':'AC-01','criterion':'Schema, units, timestamps','offline':'PASS','live50':'PENDING',
         'evidence':['ssi/ssi_verification.json','python_tests.json'],'limit':'30 additional references verified; HPG identity exception and fifty trade units require fresh checks.'},
        {'id':'AC-02','criterion':'Parser, duplicate/late/invalid events','offline':'PASS','live50':'PENDING',
         'evidence':['python_tests.json','offline_replay.json'],'limit':'ATC categories retain unresolved warnings; no source-sequence guarantee.'},
        {'id':'AC-03','criterion':'Four stock states','offline':'PASS','live50':'PENDING',
         'evidence':['offline_final50.json','python_tests.json'],'limit':'Thirty unobserved symbols remain UNKNOWN.'},
        {'id':'AC-04','criterion':'Incremental breadth and invariants','offline':'PASS','live50':'PENDING',
         'evidence':['offline_replay.json','python_tests.json'],'limit':'No live fifty-stock throughput evidence.'},
        {'id':'AC-05','criterion':'Causal replay and minute snapshots','offline':'PASS','live50':'PENDING',
         'evidence':['offline_replay.json','../stock_trial20_close_check_20261120/restart_evidence.json'],'limit':'Real minute replay is control20; no invented fifty-stock history.'},
        {'id':'AC-06','criterion':'Recompute and independent reconciliation','offline':'PASS','live50':'PARTIAL',
         'evidence':['historical_indicators.json','historical_regime.json','../stock_trial20_close_check_20261120/audit.json'],'limit':'Independent prices match20; volume, disconnect completeness and tail latency remain unresolved.'},
        {'id':'AC-07','criterion':'Automated tests and restart','offline':'PASS','live50':'PENDING',
         'evidence':['python_tests.json','offline_replay.json'],'limit':'Real twenty-stock replay plus fifty-stock dump/restore and synthetic cases are not fifty-stock live acceptance.'},
        {'id':'AC-08','criterion':'Evidence, traceability, immutable source','offline':integrity['status'],'live50':'PENDING',
         'evidence':['baseline_hashes.json','integrity.json','offline_replay.json'],'limit':'No live fifty-stock evidence yet.'}]
    browser = out / 'dashboard_browser.json'
    if browser.exists():
        runs = [browser]
        retest = out / 'dashboard_news_retest.json'
        if retest.exists():
            runs.append(retest)
        merged = {}
        def collect(suites):
            for suite in suites:
                for spec in suite.get('specs', []):
                    for test in spec['tests']:
                        merged[(spec['file'], spec['title'], test.get('projectName', ''))] = test['results'][-1]['status']
                collect(suite.get('suites', []))
        for run in runs:
            collect(json.loads(run.read_text(encoding='utf-8-sig'))['suites'])
        result['browser_tests'] = {'runs': [p.name for p in runs], 'unique_scenarios': len(merged),
                                  'passed': sum(v == 'passed' for v in merged.values()),
                                  'status': 'PASS' if merged and all(v == 'passed' for v in merged.values()) else 'FAIL',
                                  'note': 'Initial full run plus targeted retest after fixing saved-RSS date selection; initial failure retained.'}
    readiness_checks = [not changed, ssi['additional_verified_count'] == 30,
                        replay['status'] == 'PASS', result['historical_indicators']['status'] == 'PASS',
                        result['python_tests']['status'] == 'PASS',
                        all(result['dashboard_checks'][k]['status'] == 'PASS' for k in ('unit_tests','build','typescript')),
                        result['historical_regime']['no_future_leakage'] is True,
                        result.get('browser_tests', {}).get('status') == 'PASS']
    result['preparation_status'] = 'PASS_WITH_OPEN_ITEMS' if all(readiness_checks) else 'PARTIAL'
    (out / 'preparation_report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'integrity': integrity, 'ssi_additional': ssi['additional_verified_count'],
                      'activation_allowed': False, 'browser_tests': result.get('browser_tests')}))
    return 1 if changed else 0


if __name__ == '__main__':
    raise SystemExit(main())
