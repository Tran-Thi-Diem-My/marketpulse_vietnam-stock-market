import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.eod_sync.core import atomic_json
from src.eod_sync.recovery import retains_every_old_row,verify_manifest,clone_inputs,refresh_symbol
from src.eod_sync.collect import read_pages
from src.eod_sync.pipeline import validate_pair


class RecoveryTests(unittest.TestCase):
    def supplement_fixture(self,folder,additions):
        folder.mkdir(parents=True)
        old={'symbol':'ABC','tradingDate':'2026/11/18','close':'10'}
        atomic_json(folder/'ABC_page1.json',{'params':{'symbol':'ABC'},'response':{'data':[old],'pagesCount':1}})
        path=folder/'_daily/ABC_day.json'
        atomic_json(path,{'endpoint':'/api/v3/data/securitiesSummary',
                         'params':{'symbol':'ABC','from':'2026/11/25','to':'2026/11/25'},'response':{'data':additions}})
        manifest={'schema_version':1,'symbol':'ABC','sources':[{'path':'_daily/ABC_day.json','trading_date':'2026-11-25','sha256':hashlib.sha256(path.read_bytes()).hexdigest()}]}
        atomic_json(folder/'ABC_supplements.json',manifest)
        return path,manifest

    def test_daily_native_supplement_adds_missing_day_without_rewriting_range(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)/'summary';row={'symbol':'ABC','tradingDate':'2026/11/25','close':'11'}
            self.supplement_fixture(folder,[row]);before=(folder/'ABC_page1.json').read_bytes()
            rows=read_pages(folder,'ABC')
            self.assertEqual(len(rows),2);self.assertEqual(rows[-1],row)
            self.assertEqual((folder/'ABC_page1.json').read_bytes(),before)

    def test_supplement_checksum_and_identity_fail_closed(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)/'summary';path,manifest=self.supplement_fixture(folder,[{'symbol':'WRONG','tradingDate':'2026/11/25'}])
            with self.assertRaisesRegex(ValueError,'payload identity'):read_pages(folder,'ABC')
            path.write_text('{}',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'checksum'):read_pages(folder,'ABC')

    def test_empty_supplement_is_not_no_trade_and_traversal_rejected(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)/'summary';_,manifest=self.supplement_fixture(folder,[])
            self.assertEqual(len(read_pages(folder,'ABC')),1)
            manifest['sources'][0]['path']='../../outside.json';atomic_json(folder/'ABC_supplements.json',manifest)
            with self.assertRaisesRegex(ValueError,'Unsafe'):read_pages(folder,'ABC')

    def test_conflicting_copies_still_rejected_by_existing_pair_gate(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)/'summary';path,manifest=self.supplement_fixture(folder,[{'symbol':'ABC','tradingDate':'2026/11/25','close':'11'}])
            atomic_json(folder/'ABC_page1.json',{'params':{'symbol':'ABC'},'response':{'data':[{'symbol':'ABC','tradingDate':'2026/11/25','close':'10'}],'pagesCount':1}})
            self.assertEqual(validate_pair([{}],read_pages(folder,'ABC')),'UNPAIRED_OR_CONFLICTING')

    def test_no_loss_or_silent_revision_when_adopting_fresh_response(self):
        old=[{'symbol':'ABC','close':'10','tradingDate':'2026/11/18'}]
        new=old+[{'symbol':'ABC','close':'11','tradingDate':'2026/11/25'}]
        self.assertTrue(retains_every_old_row(old,new))
        self.assertTrue(retains_every_old_row([],new))
        self.assertFalse(retains_every_old_row(old,[]))
        self.assertFalse(retains_every_old_row(old,[{**old[0],'close':'12'}]))

    def test_manifest_tampering_and_traversal_rejected(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'row.json').write_text('{}',encoding='utf-8')
            digest=hashlib.sha256(b'{}').hexdigest();atomic_json(p/'raw_manifest.json',{'row.json':digest})
            self.assertEqual(verify_manifest(p)['status'],'PASS')
            (p/'row.json').write_text('{"changed":true}',encoding='utf-8')
            self.assertEqual(verify_manifest(p)['status'],'FAIL')
            atomic_json(p/'raw_manifest.json',{'../escape':digest})
            with self.assertRaises(ValueError):verify_manifest(p)

    def test_clone_is_separate_and_preserves_original_manifest(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'data/eod_sync/runs/original';p.mkdir(parents=True);(p/'raw').mkdir()
            for name in ('universe_daily.csv','universe_audit.json','plan.json','rule_config.json','collection.json','raw_manifest.json'):
                (p/name).write_text('{}',encoding='utf-8')
            clone=root/'data/eod_sync/runs/recovery';clone_inputs(root,p,clone)
            self.assertTrue((clone/'source_raw_manifest.json').exists())
            self.assertFalse((clone/'raw_manifest.json').exists())
            self.assertEqual((p/'raw_manifest.json').read_text(encoding='utf-8'),'{}')
            with self.assertRaises(ValueError):clone_inputs(root,p,p)

    def test_native_checkpoint_refresh_preserves_prior_raw_and_rejects_loss(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);source=p/'source';clone=p/'clone'
            old={'symbol':'ABC','tradingDate':'2026/11/18','close':'10'}
            added={'symbol':'ABC','tradingDate':'2026/11/25','close':'11'}
            for folder in (source,clone):
                for kind in ('ohlcv','summary'):
                    atomic_json(folder/'raw'/kind/'ABC_page1.json',{'params':{'symbol':'ABC','pageIndex':1,'pageSize':1000},'response':{'data':[old],'pagesCount':1}})
            class Client:
                def pages(self,endpoint,query,folder,symbol):
                    rows=[old,added] if endpoint.endswith('/ohlc') else []
                    atomic_json(folder/(symbol+'_page1.json'),{'params':query,'response':{'data':rows,'pagesCount':1}})
                    return rows
            result=refresh_symbol(Client(),source,clone,'ABC')
            self.assertEqual([r['decision'] for r in result],['ADOPT_NATIVE_RESPONSE','RETAIN_OLD_REJECT_LOSS_OR_REVISION'])
            self.assertEqual(json.loads((source/'raw/ohlcv/ABC_page1.json').read_text())['response']['data'],[old])
            self.assertTrue((clone/'raw/recovery_sources/prior/ohlcv/ABC_page1.json').exists())
