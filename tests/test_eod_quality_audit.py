"""Evidence-only audit tests: these do not grant production policy approval."""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from src.eod_sync.core import atomic_json, digest
from src.eod_sync.quality_audit import (missing_streaks, build_profiles, verified_historical_pairs,
    audit_universe, net_breadth_missing_bounds, query_dates, sample_query_plan)


class QualityAuditTests(unittest.TestCase):
    def inputs(self):
        days = ['2026-11-18','2026-11-19','2026-11-20','2026-11-23','2026-11-25']
        rows = [{'board':'HOSE','symbol':s,'tradingDate':d,'result':
                 'VALID' if s=='MIX' and i==2 else 'EMPTY_UNRESOLVED'}
                for s in ['OLD','NEW','MIX'] for i,d in enumerate(days)]
        audit = pd.DataFrame(rows)
        universe = audit.drop(columns='result')
        catalog = pd.DataFrame([{'board':'HOSE','symbol':s,'stockType':'Stock',
                                'firstTradingDate':None,'lastTradingDate':None}
                               for s in ['OLD','NEW','MIX']])
        old = pd.DataFrame([{'board':'HOSE','symbol':s} for s in ['OLD','MIX']])
        history = pd.DataFrame([{'board':'HOSE','symbol':'OLD','tradingDate':'2026-11-17'},
                                {'board':'HOSE','symbol':'MIX','tradingDate':'2026-11-26'}])
        return audit, universe, catalog, old, history, universe.copy()

    def test_streak_uses_trading_sessions_and_resets_at_gap_or_ineligibility(self):
        days = ['18','19','20','23','25']
        self.assertEqual(missing_streaks(days, {'18','19','23','25'}),(2,2))
        self.assertEqual(missing_streaks(days, {'18','20','23','25'}),(3,3))
        self.assertEqual(missing_streaks(days, set()),(0,0))

    def test_all_empty_days_profiled_without_becoming_no_trade_or_ineligible(self):
        symbols, days, boards, sessions = build_profiles(*self.inputs())
        self.assertEqual(len(days),14)
        self.assertEqual(set(days.resolved_status),{'EMPTY_UNRESOLVED'})
        self.assertEqual(set(days.proposed_eligibility),{'UNKNOWN'})
        old = symbols.set_index('symbol').loc['OLD']
        self.assertTrue(old.group_A and old.group_C)
        self.assertTrue(symbols.set_index('symbol').loc['NEW'].group_D)
        self.assertTrue(symbols.set_index('symbol').loc['MIX'].group_B)
        self.assertEqual(int(boards[boards.board.eq('ALL')].empty_stock_days.iloc[0]),14)
        self.assertEqual(len(sessions),10)

    def test_last_valid_date_cannot_look_ahead(self):
        _, days, _, _ = build_profiles(*self.inputs())
        mix = days[days.symbol.eq('MIX')].set_index('tradingDate')
        self.assertEqual(mix.loc['2026-11-18','last_valid_pair_before_stock_day'],'')
        self.assertEqual(mix.loc['2026-11-25','last_valid_pair_before_stock_day'],'2026-11-20')

    def test_historical_pair_invalid_candle_and_close_mismatch_not_valid_history(self):
        rows = [{'board':'UPCOM','symbol':s,'tradingDate':'2026-04-14',
                 'open':11 if s=='BAD' else 10,'high':10,'low':9,'close':10,'volume':2,'value':20}
                for s in ['GOOD','BAD','MISMATCH']]
        summary = pd.DataFrame([{'board':'UPCOM','symbol':s,'tradingDate':'2026-04-14',
            'close':12 if s=='MISMATCH' else 10,'totalMatch':2,'totalMatchValue':20}
            for s in ['GOOD','BAD','MISMATCH']])
        self.assertEqual(verified_historical_pairs(pd.DataFrame(rows),summary).symbol.tolist(),['GOOD'])

    def test_universe_flags_do_not_remove_masterdata_or_infer_eligibility(self):
        audit, universe, catalog, old, history, master = self.inputs()
        catalog.loc[catalog.symbol.eq('OLD'),'stockType']='ETF'
        catalog.loc[catalog.symbol.eq('NEW'),'firstTradingDate']='2026-11-20'
        report, issues = audit_universe(universe,catalog,old,history)
        self.assertEqual(report['nonstock_rows_in_universe'],5)
        self.assertFalse(report['point_in_time_eligibility_proven'])
        self.assertEqual(len(universe),15)
        self.assertIn('MASTERDATA_BEFORE_CATALOG_FIRST_TRADE',issues.set_index('symbol').loc['NEW','flags'])

    def test_sample_bounded_deterministic_and_groups_not_root_causes(self):
        args = self.inputs()
        profile = build_profiles(*args)[0]
        a = sample_query_plan(profile,args[0],args[3])
        self.assertEqual(a,sample_query_plan(profile.sample(frac=1,random_state=7),args[0],args[3]))
        self.assertEqual(len(a),3)
        self.assertTrue(all(len(row['single_days'])<=2 for row in a))
        with self.assertRaises(ValueError):sample_query_plan(profile,args[0],args[3],max_symbols=1)

    def test_direction_bounds_can_flip_sign_without_generating_prices(self):
        low, high = net_breadth_missing_bounds(6,4,10,8)
        self.assertLess(low,0)
        self.assertGreater(high,0)
        self.assertEqual(net_breadth_missing_bounds(6,4,10,0),(20,20))
        self.assertEqual(net_breadth_missing_bounds(0,0,0,0),(None,None))
        with self.assertRaises(ValueError):net_breadth_missing_bounds(8,8,10,1)

    def test_query_identity_rejected(self):
        with self.assertRaises(ValueError):query_dates([{'symbol':'WRONG','tradingDate':'2026/11/25'}],'ABC')
        self.assertEqual(query_dates([{'symbol':'ABC','tradingDate':'2026/11/25'}],'ABC'),['2026-11-25'])

    def test_range_single_comparison_does_not_publish_or_change_baseline(self):
        spec = importlib.util.spec_from_file_location('phase1b_audit',Path(__file__).resolve().parents[1]/'scripts/audit_eod_phase1b.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with TemporaryDirectory() as tmp:
            root = Path(tmp); out = root/'report';out.mkdir();run=root/'run';run.mkdir()
            day='2026-11-25';symbol='ABC'
            pd.DataFrame([{'board':'HOSE','symbol':symbol,'tradingDate':day,'result':'EMPTY_UNRESOLVED'}]).to_csv(run/'stock_day_audit.csv',index=False)
            active=root/'active.json';active.write_text('{"date":"2026-11-17"}')
            before=active.read_bytes()
            o={'symbol':symbol,'tradingDate':day,'open':10,'high':11,'low':9,'close':10,'volume':2,'value':20}
            s={'symbol':symbol,'tradingDate':day,'close':10,'totalMatch':2,'totalMatchValue':20}
            results=[]
            for kind,rows in [('ohlcv',[o]),('summary',[s])]:
                for shape in ('range','single'):
                    path=root/(kind+'_'+shape+'.json')
                    atomic_json(path,{'response':{'data':rows if shape=='single' else []}})
                    results.append({'symbol':symbol,'kind':kind,'shape':shape,'from':day,
                                    'error_type':None,'source_paths':[path.name],
                                    'source_sha256':{path.name:digest(path)}})
            atomic_json(out/'query_strategy_comparison.json',{'sample_plan':{'sample':[
                {'board':'HOSE','symbol':symbol,'groups':['TEST'],'single_days':[day]}]},'results':results})
            with patch.multiple(module,ROOT=root,OUT=out),patch.object(module,'inputs',return_value=(run,root,root)):
                module.compare_queries()
            result=json.loads((out/'query_strategy_comparison.json').read_text())
            self.assertEqual(result['comparison']['new_valid_pairs_vs_stored'],1)
            self.assertEqual(active.read_bytes(),before)
            self.assertEqual(pd.read_csv(run/'stock_day_audit.csv').result.iloc[0],'EMPTY_UNRESOLVED')

    def load_script(self):
        spec=importlib.util.spec_from_file_location('phase1b_audit',Path(__file__).resolve().parents[1]/'scripts/audit_eod_phase1b.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module

    def test_probe_replay_rejects_tampered_response(self):
        module=self.load_script()
        with TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'native.json'
            atomic_json(path,{'response':{'data':[]}})
            item={'error_type':None,'source_paths':[path.name],'source_sha256':{path.name:digest(path)}}
            atomic_json(path,{'response':{'data':[{'symbol':'ABC'}]}})
            with patch.object(module,'ROOT',root),self.assertRaisesRegex(ValueError,'checksum'):
                module.native_probe_rows(item)

    def test_format_confirmation_rejects_request_budget_overrun_before_network(self):
        module=self.load_script()
        result={'kind':'ohlcv','symbol':'ABC','from':'2026-11-25','to':'2026-11-25',
                'shape':'single','error_type':'HTTPError','http_events':[{'http_status':400}]}
        with TemporaryDirectory() as tmp:
            out=Path(tmp)
            atomic_json(out/'query_strategy_comparison.json',{'results':[result],
                        'sample_plan':{'max_logical_requests':1}})
            with patch.object(module,'OUT',out),patch.object(module,'DailySSI') as client:
                with self.assertRaisesRegex(ValueError,'budget'):
                    module.confirm_timestamp_queries()
                client.assert_not_called()
