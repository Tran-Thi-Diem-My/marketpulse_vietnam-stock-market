import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from src.eod_sync.core import atomic_json,digest,resolve_manifest_path
from src.eod_sync.scoped_quality import (resolve_stock_day,coverage_sidecar,scoped_gates,
    registry_event,active_registry,apply_quarantine,restore_quarantine,stage_analytics_layers,dependency_map)
from src.eod_sync.scoped_quality import verify_candidate_manifest,conditional_ad_ratio_bounds
from src.eod_sync.bounded_fallback import fallback_pairs
from src.eod_sync.pipeline import observations
from src.market_indicators import calculate_market_indicators
from src.market_regime_classifier import prepare_regime_features,classify_market_regimes

NOW='2026-11-25T12:00:00+00:00'
DAY='2026-11-25'


class EvidenceTests(unittest.TestCase):
    def event(self,root,kind,event_id='one',**extra):
        source=root/'evidence.json'
        if not source.exists():atomic_json(source,{'official_fact':'fixture'})
        value={'board':'HNX','symbol':'ABC','kind':kind,'event_id':event_id,'verified':True,
            'interval_complete':True,'effective_from':'2026-11-18','effective_to':'2026-11-25',
            'observed_at':'2026-11-25T10:00:00+00:00','evidence_reference':'evidence.json','sha256':digest(source)}
        value.update(extra);return value

    def decide(self,root,status,events):
        return resolve_stock_day({'board':'HNX','symbol':'ABC','trading_date':DAY},status,events,root,NOW,'raw_manifest.json','pinned_raw_hash')

    def test_empty_is_not_no_trade_or_ineligible(self):
        with TemporaryDirectory() as tmp:
            decision=self.decide(Path(tmp),'EMPTY_UNRESOLVED',[])
            self.assertEqual(decision['availability_status'],'EMPTY_UNRESOLVED')
            self.assertEqual(decision['eligibility_status'],'UNKNOWN')
            self.assertEqual(decision['evidence_sha256'],'pinned_raw_hash')

    def test_no_trade_requires_finality_and_eligibility_and_zero_evidence(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            zero=self.event(root,'NO_TRADE',activity_scope='MATCHED',matched_quantity=0,matched_value=0,finality_verified=True)
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[zero])['availability_status'],'EMPTY_UNRESOLVED')
            eligible=self.event(root,'ELIGIBLE','two')
            result=self.decide(root,'EMPTY_UNRESOLVED',[zero,eligible])
            self.assertEqual(result['availability_status'],'VERIFIED_NO_TRADE')
            self.assertNotIn('return_pct',result)
            zero['finality_verified']=False
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[zero,eligible])['availability_status'],'EMPTY_UNRESOLVED')

    def test_effective_and_observed_time_not_interchangeable(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);e=self.event(root,'INELIGIBLE',observed_at='2026-11-26T10:00:00+00:00')
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[e])['eligibility_status'],'UNKNOWN')

    def test_intraday_suspension_does_not_exclude_whole_stock_day(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);e=self.event(root,'INELIGIBLE',effective_from=DAY+'T13:00:00+07:00')
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[e])['eligibility_status'],'UNKNOWN')
            e['observed_at']='2026-11-25T10:00:00+00:00';e['effective_from']='2026-11-26'
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[e])['eligibility_status'],'UNKNOWN')

    def test_ineligible_interval_requires_complete_document_chain(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);e=self.event(root,'INELIGIBLE',interval_complete=False)
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[e])['eligibility_status'],'UNKNOWN')
            e['interval_complete']=True
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[e])['availability_status'],'INELIGIBLE')

    def test_supersession_and_contradiction(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);old=self.event(root,'INELIGIBLE');new=self.event(root,'ELIGIBLE','two',supersedes='one')
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[old,new])['eligibility_status'],'ELIGIBLE')
            self.assertEqual(self.decide(root,'VALID',[old])['availability_status'],'UNPAIRED_OR_CONFLICTING')

    def test_tampered_or_wrong_identity_evidence_is_not_accepted(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);e=self.event(root,'INELIGIBLE');atomic_json(root/'evidence.json',{'changed':True})
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[e])['eligibility_status'],'UNKNOWN')

    def test_legacy_sentinel_preserved_without_flat_return_creation(self):
        with TemporaryDirectory() as tmp:
            value=self.decide(Path(tmp),'EXPLICIT_NO_TRADE',[])
            self.assertEqual(value['availability_status'],'VERIFIED_NO_TRADE')
            self.assertIn('LEGACY',value['reason_code']);self.assertNotIn('direction',value)

    def test_missing_requires_expected_activity_evidence(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);e=self.event(root,'EXPECTED_TRADE')
            self.assertEqual(self.decide(root,'EMPTY_UNRESOLVED',[e])['availability_status'],'MISSING_DATA')
            self.assertEqual(self.decide(root,'INVALID_OHLCV',[])['availability_status'],'INVALID_DATA')


class CoverageGateTests(unittest.TestCase):
    def fixture(self):
        ledger=pd.DataFrame([{'board':'HOSE','symbol':s,'tradingDate':DAY,'availability_status':status,
            'eligibility_status':'UNKNOWN'} for s,status in [('A','VALID'),('B','VALID'),('C','EMPTY_UNRESOLVED'),('D','INVALID_DATA')]])
        panel=pd.DataFrame([{'board':'HOSE','symbol':s,'tradingDate':DAY,'return_pct':ret,
                            'direction':direction,'totalMatchValue':value}
                           for s,ret,direction,value in [('A',2,'UP',20),('B',-1,'DOWN',np.nan),('D',3,'UP',30)]])
        event=registry_event({'board':'HOSE','symbol':'D','trading_date':DAY},'STOCK_DAY',['open','high'],
            {'open':12,'high':10},'source.json','hash','OHLC',NOW)
        return ledger,panel,event

    def test_eligible_and_value_benchmark_unknown_not_assumed(self):
        ledger,panel,_=self.fixture();q=coverage_sidecar(ledger,panel)
        self.assertTrue(q.eligible_count.isna().all());self.assertTrue(q.trading_value_coverage.isna().all())
        self.assertTrue(q.eligibility_resolution_rate.isna().all());self.assertTrue(q.listed_count.isna().all())
        self.assertEqual(q.iloc[0].expected_count,4)

    def test_indicator_specific_counts_require_return_and_value(self):
        ledger,panel,_=self.fixture();q=coverage_sidecar(ledger,panel).query('board == "HOSE"').set_index('indicator')
        self.assertEqual(q.loc['net_breadth_pct','indicator_valid_count'],2)
        self.assertEqual(q.loc['up_down_value_ratio','indicator_valid_count'],1)

    def test_whole_quarantine_does_not_inflate_completeness(self):
        ledger,panel,event=self.fixture();before=coverage_sidecar(ledger,panel)
        after=coverage_sidecar(ledger,apply_quarantine(panel,[event]),[event])
        self.assertEqual(before.expected_count.tolist(),after.expected_count.tolist())
        self.assertEqual(before.observed_coverage.tolist(),after.observed_coverage.tolist())
        self.assertEqual(after.iloc[0].quarantined_count,1);self.assertEqual(after.iloc[0].invalid_count,1)

    def test_field_quarantine_does_not_waive_invalid_stock_day(self):
        ledger,panel,event=self.fixture();event['quarantine_scope']='FIELDS'
        q=coverage_sidecar(ledger,panel,[event]);daily=calculate_market_indicators(panel)
        regime=pd.DataFrame(columns=['board','tradingDate'])
        g=scoped_gates(q,daily,regime)
        self.assertTrue(g.publication_status.eq('BLOCKED').all())

    def complete(self,count=23):
        days=pd.bdate_range('2026-10-01',periods=count).strftime('%Y-%m-%d').tolist()
        rows=[];index=[]
        for board,symbol in [('HOSE','VNINDEX'),('HNX','HNXINDEX'),('UPCOM','UPCOMINDEX')]:
            for day in days:
                index.append({'board':board,'tradingDate':day,'index_symbol':symbol,'index_return_pct':.2})
                for s,r in [('A',1),('B',-1)]:
                    rows.append({'board':board,'tradingDate':day,'symbol':s,'return_pct':r,
                        'direction':'UP' if r>0 else 'DOWN','totalMatchValue':20,
                        'availability_status':'VALID','eligibility_status':'ELIGIBLE'})
        panel=pd.DataFrame(rows);q=coverage_sidecar(panel,panel,listed_verified=True)
        daily=calculate_market_indicators(panel)
        regime=classify_market_regimes(prepare_regime_features(daily,panel,pd.DataFrame(index)))
        return days,panel,q,daily,regime

    def test_ma5_warmup_and_regime_ma20_history_required(self):
        days,p,q,d,r=self.complete();g=scoped_gates(q,d,r)
        ma=g[g.board.eq('HOSE')&g.indicator.eq('net_breadth_ma5')].set_index('tradingDate')
        self.assertEqual(ma.loc[days[3],'publication_status'],'BLOCKED')
        self.assertEqual(ma.loc[days[4],'publication_status'],'VERIFIED')
        regimes=g[g.indicator.eq('market_regime')]
        self.assertTrue(regimes[regimes.tradingDate.eq(days[5])].publication_status.eq('BLOCKED').all())

    def test_gap_cannot_be_compressed_out_of_historical_chain(self):
        days,p,q,d,r=self.complete()
        q=q[~q.tradingDate.eq(days[9])]
        g=scoped_gates(q,d,r,expected_sessions={b:days for b in ['HOSE','HNX','UPCOM','ALL']})
        self.assertTrue(g[g.tradingDate.eq(days[9])].publication_status.eq('BLOCKED').all())
        self.assertTrue(g[g.tradingDate.eq(days[-1])&g.indicator.eq('ad_line')].publication_status.eq('BLOCKED').all())

    def test_all_not_verified_from_hose_alone(self):
        days,p,q,d,r=self.complete(5)
        q.loc[q.board.eq('HNX'),'coverage_status']='INCOMPLETE_OR_UNKNOWN'
        g=scoped_gates(q,d,r)
        scope=g[g.tradingDate.eq(days[-1])&g.indicator.eq('net_breadth_pct')].set_index('board')
        self.assertEqual(scope.loc['HOSE','publication_status'],'VERIFIED')
        self.assertNotEqual(scope.loc['ALL','publication_status'],'VERIFIED')

    def test_raw_integrity_failure_blocks_all_outputs(self):
        _,_,q,d,r=self.complete(5)
        self.assertTrue(scoped_gates(q,d,r,False).publication_status.eq('BLOCKED').all())

    def test_regime_gate_rechecks_index_identity_and_quantile_history_count(self):
        days,_,q,d,r=self.complete()
        r.loc[r.board.eq('ALL'),'index_symbol']='VN100'
        r.loc[r.board.eq('HNX'),'breadth_history_count']=1
        g=scoped_gates(q,d,r)
        last=g[g.tradingDate.eq(days[-1])&g.indicator.eq('market_regime')].set_index('board')
        self.assertEqual(last.loc['ALL','publication_status'],'BLOCKED')
        self.assertEqual(last.loc['HNX','publication_status'],'BLOCKED')

    def test_layer_manifests_are_isolated_and_provisional_never_seeds_verified(self):
        _,_,q,d,r=self.complete(5);q['coverage_status']='INCOMPLETE_OR_UNKNOWN'
        g=scoped_gates(q,d,r)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);active=root/'active.json';active.write_text('original')
            layers=stage_analytics_layers(root/'research/layers','candidate',g,d,q)
            self.assertFalse(layers['provisional']['may_seed_verified_history'])
            self.assertEqual(active.read_text(),'original')
            self.assertTrue((root/'research/layers/provisional/coverage_sidecar.csv').exists())
            with self.assertRaises(PermissionError):stage_analytics_layers(root/'production','x',g,d,q)

    def test_dependency_map_contains_all_historical_requirements(self):
        result=dependency_map()
        self.assertEqual(len(result),10)
        self.assertIn('20',result['market_regime']['historical_dependency'])
        self.assertIn('Entire chain',result['ad_line']['historical_dependency'])

    def test_direction_ratio_bounds_are_conditional_not_imputed_returns(self):
        result=conditional_ad_ratio_bounds(6,4,8)
        self.assertEqual(result['lower_bound'],.5);self.assertEqual(result['upper_bound'],3.5)
        self.assertIsNone(conditional_ad_ratio_bounds(6,0,8)['upper_bound'])

    def test_candidate_manifest_rejects_tampering_and_escape(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'panel.csv';source.write_text('original')
            atomic_json(root/'manifest.json',{'output_sha256':{'panel.csv':digest(source)}})
            self.assertTrue(verify_candidate_manifest(root))
            source.write_text('changed')
            with self.assertRaises(ValueError):verify_candidate_manifest(root)
            atomic_json(root/'manifest.json',{'output_sha256':{'../escape.csv':'hash'}})
            with self.assertRaises(ValueError):verify_candidate_manifest(root)


class QuarantineFallbackTests(unittest.TestCase):
    def event(self):
        return registry_event({'board':'HNX','symbol':'XYZ','trading_date':DAY},'STOCK_DAY',
            ['open','high'],{'open':12,'high':10},'source.json','hash','INVALID_OHLC',NOW,price_basis='SSI_ADJUSTED')

    def test_generic_quarantine_replay_without_mutating_source(self):
        frame=pd.DataFrame([{'board':'HNX','symbol':'XYZ','tradingDate':DAY,'close':10}])
        event=self.event();before=frame.copy()
        self.assertEqual(len(apply_quarantine(frame,[event])),0)
        pd.testing.assert_frame_equal(frame,before)
        self.assertEqual(event,active_registry([event])[0])
        with self.assertRaises(PermissionError):apply_quarantine(frame,[event],'PRODUCTION')

    def test_official_correction_requires_matching_basis_and_valid_pair(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'correction.json'
            o={'symbol':'XYZ','tradingDate':DAY,'open':10,'high':11,'low':9,'close':10,'volume':2,'value':20}
            s={'symbol':'XYZ','tradingDate':DAY,'close':10,'totalMatch':2,'totalMatchValue':20}
            atomic_json(source,{'ohlcv':[o],'summary':[s]})
            evidence={'board':'HNX','symbol':'XYZ','kind':'OFFICIAL_CORRECTION','verified':True,'interval_complete':True,
                'effective_from':DAY,'effective_to':DAY,'observed_at':NOW,'evidence_reference':source.name,
                'sha256':digest(source),'source_authority':'SSI_OFFICIAL','price_basis':'UNADJUSTED'}
            event=self.event()
            with self.assertRaises(ValueError):restore_quarantine(event,evidence,root,NOW)
            evidence['price_basis']='SSI_ADJUSTED'
            resolved=restore_quarantine(event,evidence,root,NOW)
            self.assertEqual(active_registry([event,resolved]),[])
            self.assertEqual(event['resolution_status'],'OPEN')
            o['open']=12;atomic_json(source,{'ohlcv':[o],'summary':[s]});evidence['sha256']=digest(source)
            with self.assertRaises(ValueError):restore_quarantine(event,evidence,root,NOW)

    def client(self):
        class FakeDailySSI:
            attempts=2
            def __init__(self):self.calls=0
            def pages(self,endpoint,query,folder,prefix):
                self.calls+=1
                atomic_json(folder/(prefix+'_page1.json'),{'endpoint':endpoint,'params':query,'response':{'data':[]}})
                return []
        return FakeDailySSI()

    def test_negative_checkpoint_prevents_repeated_empty_network_requests(self):
        with TemporaryDirectory() as tmp:
            client=self.client();target=[{'board':'HNX','symbol':'XYZ','trading_date':DAY}]
            first=fallback_pairs(client,target,Path(tmp),'format-control')
            second=fallback_pairs(client,target,Path(tmp),'format-control')
            self.assertEqual(client.calls,2);self.assertEqual(first[0]['pair_status'],'EMPTY_UNRESOLVED')
            self.assertIn('SKIP',second[0]['decision'])

    def test_fallback_budget_and_checksum_fail_closed(self):
        with TemporaryDirectory() as tmp:
            client=self.client();target={'board':'HNX','symbol':'XYZ','trading_date':DAY}
            with self.assertRaises(ValueError):fallback_pairs(client,[target]*4,Path(tmp),'x',max_pairs=3)
            result=fallback_pairs(client,[target],Path(tmp),'x')[0]
            (Path(tmp)/result['source_paths'][0]).write_text('{}')
            with self.assertRaisesRegex(ValueError,'integrity'):fallback_pairs(client,[target],Path(tmp),'x')

    def test_reserved_checkpoint_is_not_automatically_retried_after_crash(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);client=self.client();target=[{'board':'HNX','symbol':'XYZ','trading_date':DAY}]
            fallback_pairs(client,target,root,'x')
            path=root/'negative_checkpoints.json';ledger=json.loads(path.read_text())
            next(iter(ledger['records'].values()))['state']='RESERVED';atomic_json(path,ledger)
            self.assertEqual(fallback_pairs(client,target,root,'x')[0]['decision'],'UNCERTAIN_REQUIRES_REVIEW')
            self.assertEqual(client.calls,2)

    def test_portable_manifest_paths_reject_escape_and_drive_roots(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertEqual(resolve_manifest_path(root,r'data\processed\x.csv'),(root/'data/processed/x.csv').resolve())
            for value in ('../outside','/absolute','C:/outside','data/../outside'):
                with self.assertRaises(ValueError):resolve_manifest_path(root,value)

    def test_alt_native_supplement_changes_only_missing_pair(self):
        with TemporaryDirectory() as tmp:
            run=Path(tmp)
            pd.DataFrame([{'board':'HNX','symbol':'ALT','tradingDate':DAY}]).to_csv(run/'universe_daily.csv',index=False)
            (run/'raw').mkdir()
            pd.DataFrame([{'board':'HNX','symbol':'ALT','tradingDate':DAY,'refPrice':10}]).to_csv(run/'raw/masterdata.csv',index=False)
            for kind in ('ohlcv','summary'):
                atomic_json(run/'raw'/kind/'ALT_page1.json',{'params':{'symbol':'ALT'},'response':{'data':[]}})
            before=(run/'raw/ohlcv/ALT_page1.json').read_bytes()
            self.assertEqual(observations(run)[2].result.iloc[0],'EMPTY_UNRESOLVED')
            payloads={'ohlcv':{'open':10,'high':11,'low':9,'close':10,'volume':2,'value':20},
                      'summary':{'close':10,'totalMatch':2,'totalMatchValue':20}}
            for kind,row in payloads.items():
                folder=run/'raw'/kind;path=folder/'_daily/ALT_page1.json'
                query={'symbol':'ALT','from':'2026/11/25','to':'2026/11/25'}
                if kind=='ohlcv':query['timeFrame']='1d'
                atomic_json(path,{'endpoint':'/api/v3/data/'+('ohlc' if kind=='ohlcv' else 'securitiesSummary'),
                    'params':query,'response':{'data':[dict(row,symbol='ALT',tradingDate=DAY)]}})
                atomic_json(folder/'ALT_supplements.json',{'schema_version':1,'symbol':'ALT',
                    'sources':[{'path':'_daily/ALT_page1.json','sha256':digest(path),'trading_date':DAY}]})
            self.assertEqual(observations(run)[2].result.iloc[0],'VALID')
            self.assertEqual((run/'raw/ohlcv/ALT_page1.json').read_bytes(),before)
