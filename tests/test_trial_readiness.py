import json
from copy import deepcopy
from pathlib import Path
import unittest

from src.intraday.stock_breadth_protocol import parse_trade, stock_topics
from src.intraday.trial_readiness import (expansion_blockers, snapshot_checks,
    validate_ssi_rows, validate_staged_config, volume_observation)
from tests.test_stock_breadth_engine import DAY, envelope

ROOT = Path(__file__).resolve().parents[1]


class TrialReadinessTests(unittest.TestCase):
    def test_config_disabled_isolated_and_exact_fifty(self):
        load = lambda name: json.loads((ROOT / name).read_text(encoding='utf-8'))
        staged = load('configs/stock_breadth_trial_50_staged.json')
        baseline = load('configs/stock_breadth_trial.json')
        membership = load('report/vn100_vndirect_20261120/constituents_and_candidate50.json')
        self.assertEqual(len(stock_topics(validate_staged_config(staged, baseline, membership))), 150)
        for key, value in [('activation_enabled', True), ('data_dir', baseline['data_dir']),
                           ('symbols', staged['symbols'][:-1]), ('topic_count', 60)]:
            bad = deepcopy(staged); bad[key] = value
            with self.assertRaises(ValueError):
                validate_staged_config(bad, baseline, membership)

    def test_reference_duplicates_wrong_day_limits_and_type_fail(self):
        security = {'symbol': 'ABC', 'board': 'HOSE', 'stockType': 'Stock'}
        ref = {'symbol': 'ABC', 'board': 'HOSE', 'tradingDate': DAY, 'floor': 90, 'refPrice': 100, 'ceiling': 110}
        check = lambda ss, rr: validate_ssi_rows(['ABC'], ss, rr, DAY)[0]['status']
        self.assertEqual(check([security], [ref]), 'PASS')
        for ss, rr in [([], [ref]), ([security, security], [ref]),
                       ([security], [ref, ref]), ([security], [{**ref, 'tradingDate': '2026-01-01'}]),
                       ([{**security, 'stockType': 'CW'}], [ref]),
                       ([security], [{**ref, 'refPrice': 'NaN'}]),
                       ([security], [{**ref, 'refPrice': 120}])]:
            self.assertEqual(check(ss, rr), 'FAIL')

    def test_atc_candidate_remains_blocker_and_continuous_gap_not_suppressed(self):
        from dataclasses import replace
        from datetime import timedelta
        p = parse_trade(envelope(), DAY)
        previous = replace(p, source_at=p.source_at.replace(hour=14, minute=29))
        event = replace(p, source_at=p.source_at.replace(hour=14, minute=45, second=0),
                        volume=previous.volume + p.quantity + 100)
        result = volume_observation(event, previous)
        self.assertEqual(result['category'], 'ATC_BATCH_CANDIDATE')
        self.assertEqual(result['resolution'], 'UNRESOLVED')
        self.assertTrue(result['blocks_expansion'])
        self.assertEqual(volume_observation(replace(event, source_at=event.source_at+timedelta(seconds=1)), previous)['category'], 'VOLUME_DISCONTINUITY')
        self.assertIsNone(volume_observation(replace(event, volume=previous.volume+event.quantity), previous))
        self.assertIsNone(volume_observation(event, None))

    def test_gate_requires_explicit_true_for_every_evidence(self):
        required = expansion_blockers({})
        self.assertEqual(expansion_blockers(dict.fromkeys(required, True)), [])
        for key in required:
            evidence = dict.fromkeys(required, True); evidence[key] = 'PASS'
            self.assertEqual(expansion_blockers(evidence), [key])
        self.assertEqual(expansion_blockers(dict.fromkeys(required, True), phase='POST_CONNECT'),
                         ['exact_150_topics', 'trial_50_trade_coverage_complete'])
        with self.assertRaises(ValueError):
            expansion_blockers({}, phase='UNKNOWN')

    def test_closed_session_not_stale_failure_and_no_acceptance_approval(self):
        from tempfile import TemporaryDirectory
        from scripts.monitor_stock_trial_quality import quality_snapshot
        from src.intraday.stock_breadth_protocol import timestamp
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            report={'session_date':'2026-11-20','state':'CLOSED','checkpoint_at':'2026-11-20T15:05:00+07:00',
                    'rest_reference_count':1,'invalid_messages':0,'source_date_mismatch_messages':0,
                    'verified_price_unit_count':1,'unknown_price_state_count':0,'current_confirmed_topic_count':0,
                    'breadth_engine_anomalies':[],'message_counts':{'trade':1},'breadth_engine_stats':{},'reconnect_count':0}
            snapshot={'symbols':['ABC'],'stocks':{'ABC':{'state':'UNCHANGED','received_at':'2026-11-20T14:45:00+07:00'}},
                      'N':1,'A':0,'D':0,'U':1,'UNKNOWN':0,'net_breadth':0,'as_of':report['checkpoint_at'],'scope':'PILOT_1_STOCKS_ONLY'}
            for name,value in [('report.json',report),('breadth_latest.json',snapshot),
                               ('references.json',{'data':{'ABC':{'tradingDate':'2026/11/20'}}})]:
                (folder/name).write_text(json.dumps(value),encoding='utf-8')
            result=quality_snapshot(folder,timestamp('2026-11-23T08:00:00+07:00'))
            self.assertIsNone(result['checks']['checkpoint_fresh'])
            self.assertIsNone(result['checks']['exact_current_topics'])
            self.assertEqual(result['status'],'PASS_CHECKPOINT_ONLY')

    def test_snapshot_rejects_bad_sum_and_future_observation(self):
        snap = {'symbols':['ABC'], 'stocks':{'ABC':{'state':'UNKNOWN','received_at':None}},
                'N':1,'A':0,'D':0,'U':0,'UNKNOWN':1,'net_breadth':0,'as_of':'2026-11-20T09:00:00+07:00'}
        self.assertTrue(snapshot_checks(snap))
        bad=deepcopy(snap);bad['A']=1
        self.assertFalse(snapshot_checks(bad))
        snap['stocks']['ABC']['received_at']='2026-11-20T09:01:00+07:00'
        self.assertFalse(snapshot_checks(snap))
