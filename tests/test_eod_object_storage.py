"""Transport fixtures only: no real credentials, accounts or remote bucket writes."""
import base64
import io
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from datetime import datetime, timezone
from src.eod_sync.core import atomic_json,digest
from src.eod_sync.object_storage import (GoogleDriveObjectStore,LocalObjectStore,S3ObjectStore,StorageConflict,
    StorageIntegrityError,configured_store,json_bytes,put_immutable,sha256)
from src.eod_sync.storage_artifacts import (acquire_publisher_lease,release_publisher_lease,upload_bundle,
    restore_bundle,verify_bundle,commit_channel,current_channel,rollback_channel)


class StorageTests(unittest.TestCase):
    def test_legacy_checkpoint_derivation_preserves_source_and_expands_inputs(self):
        from scripts.eod_storage import prepare_replay_checkpoint
        with TemporaryDirectory() as tmp:
            run=Path(tmp)/'run';(run/'raw').mkdir(parents=True)
            (run/'raw/payload.json').write_bytes(b'{"fixture":1}')
            (run/'plan.json').write_bytes(b'{"fixture":2}')
            atomic_json(run/'raw_manifest.json',{'raw\\payload.json':digest(run/'raw/payload.json')})
            original=(run/'raw_manifest.json').read_bytes()
            derived,lineage=prepare_replay_checkpoint(run)
            self.assertNotEqual(derived,run)
            self.assertEqual((run/'raw_manifest.json').read_bytes(),original)
            self.assertEqual((derived/'raw/payload.json').read_bytes(),(run/'raw/payload.json').read_bytes())
            self.assertEqual(set(json.loads((derived/'raw_manifest.json').read_text())),{'raw/payload.json','plan.json'})
            self.assertTrue(lineage['source_manifest_unchanged'])
            self.assertEqual(prepare_replay_checkpoint(derived)[0],derived)

    def test_checkpoint_derivation_refuses_changed_raw(self):
        from scripts.eod_storage import prepare_replay_checkpoint
        with TemporaryDirectory() as tmp:
            run=Path(tmp)/'run';(run/'raw').mkdir(parents=True)
            (run/'raw/payload.json').write_bytes(b'changed')
            (run/'plan.json').write_bytes(b'fixture')
            atomic_json(run/'raw_manifest.json',{'raw/payload.json':sha256(b'original')})
            with self.assertRaisesRegex(ValueError,'integrity mismatch'):prepare_replay_checkpoint(run)

    def fixture(self,root,store,label,channel='historical',status='PASS'):
        folder=root/label;folder.mkdir()
        body=('transport fixture '+label).encode()
        path=folder/'processed/sample.csv';path.parent.mkdir();path.write_bytes(body)
        producer={'status':status,'output_sha256':{'processed/sample.csv':sha256(body)}}
        if channel=='provisional':
            quality={}
            for name in ['coverage_sidecar.csv','scoped_readiness.csv','quarantine_registry.json',
                         'indicator_dependency_map.json','stock_day_resolution.csv','provisional_analytics.csv']:
                (folder/name).write_bytes(b'transport-contract-fixture')
                quality[name]=digest(folder/name)
            producer.update(channel='PROVISIONAL',publication_status='PROVISIONAL',release_id=label,
                quality_artifacts_sha256=quality,ready_scope_indicator_count=1,provisional_sessions=['fixture-session'])
        atomic_json(folder/'manifest.json',producer)
        files={p.relative_to(folder).as_posix():digest(p) for p in folder.rglob('*') if p.is_file()}
        return upload_bundle(store,channel+'/releases',label,folder,files)

    def test_no_unconditional_write(self):
        with TemporaryDirectory() as tmp:
            store=LocalObjectStore(Path(tmp)/'store')
            with self.assertRaises(ValueError):store.put('x',b'x')
            with self.assertRaises(ValueError):store.put('x',b'x',if_absent=True,if_match='x')

    def test_simultaneous_local_writers_have_exactly_one_cas_winner(self):
        with TemporaryDirectory() as tmp:
            store=LocalObjectStore(Path(tmp)/'store');seed=store.put('status/active.json',b'old',if_absent=True)
            barrier=Barrier(2)
            def writer(body):
                barrier.wait()
                try:store.put('status/active.json',body,if_match=seed.etag);return True
                except StorageConflict:return False
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(writer,[b'one',b'two']))
            self.assertEqual(sum(results),1)

    def test_remote_false_string_not_treated_as_approval(self):
        with self.assertRaises(PermissionError):configured_store({'backend':'aws_s3','account_configuration_approved':'false'})

    def test_immutable_upload_idempotent_and_conflicts_rejected(self):
        with TemporaryDirectory() as tmp:
            store=LocalObjectStore(Path(tmp)/'store')
            first=put_immutable(store,'objects/a',b'one')
            self.assertEqual(put_immutable(store,'objects/a',b'one'),first)
            with self.assertRaises(StorageIntegrityError):put_immutable(store,'objects/a',b'two')

    def test_restore_deduplicates_downloads_but_not_files(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';source.mkdir()
            for name in ['one.csv','two.csv']:(source/name).write_bytes(b'same fixture')
            store=LocalObjectStore(root/'store')
            ref=upload_bundle(store,'bootstrap','fixture',source,{n:digest(source/n) for n in ['one.csv','two.csv']})
            result=restore_bundle(store,ref,root/'runner')
            self.assertEqual(result['unique_objects_downloaded'],1)
            (root/'runner/one.csv').write_bytes(b'changed after restore')
            self.assertEqual((root/'runner/two.csv').read_bytes(),b'same fixture')

    def test_restore_staging_does_not_repeat_long_destination_name(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';name='nested/'+('r'*50)+'/fixture.csv'
            path=source/name;path.parent.mkdir(parents=True);path.write_bytes(b'fixture')
            store=LocalObjectStore(root/'store')
            ref=upload_bundle(store,'bootstrap','long-path',source,{name:digest(path)})
            destination=root/('runtime_'+('x'*85))
            restore_bundle(store,ref,destination)
            self.assertEqual((destination/name).read_bytes(),b'fixture')

    def test_restore_rejects_existing_destination(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store');dest=root/'runtime';dest.mkdir()
            (dest/'active.json').write_text('keep')
            with self.assertRaises(FileExistsError):restore_bundle(store,{'key':'missing','sha256':'0'*64},dest)
            self.assertEqual((dest/'active.json').read_text(),'keep')

    def test_manifest_and_blob_tampering_are_detected(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store');ref=self.fixture(root,store,'r1')
            manifest=verify_bundle(store,ref)
            (store.root/manifest['files'][0]['object_key']).write_bytes(b'corrupt')
            with self.assertRaises(StorageIntegrityError):verify_bundle(store,ref)
            self.assertFalse((root/'runner').exists())
            with self.assertRaises(StorageIntegrityError):restore_bundle(store,ref,root/'runner')
            self.assertFalse((root/'runner').exists())

    def test_migration_source_change_rejected(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';source.mkdir();path=source/'data.csv';path.write_bytes(b'a')
            expected=digest(path);path.write_bytes(b'b')
            with self.assertRaises(StorageIntegrityError):upload_bundle(LocalObjectStore(root/'store'),'bootstrap','x',source,{'data.csv':expected})

    def test_legacy_paths_normalized_and_unsafe_paths_rejected(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';(source/'data').mkdir(parents=True)
            path=source/'data/file.csv';path.write_bytes(b'fixture');store=LocalObjectStore(root/'store')
            ref=upload_bundle(store,'bootstrap','x',source,{r'data\file.csv':digest(path)})
            self.assertEqual(verify_bundle(store,ref)['files'][0]['path'],'data/file.csv')
            for name in ['../outside','.env','.aws/credentials','data/a/../b']:
                with self.assertRaises(ValueError):upload_bundle(store,'bootstrap','bad',source,{name:'0'*64})

    def test_cross_platform_case_and_file_directory_conflicts_rejected(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store')
            for files in [{'A.csv':'0'*64,'a.csv':'0'*64},{'data':'0'*64,'data/file.csv':'0'*64}]:
                with self.assertRaises(StorageIntegrityError):upload_bundle(store,'bootstrap','x',root,files)

    def test_channels_independent_and_wrong_channel_blocked(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store')
            hist=self.fixture(root,store,'hist');prov=self.fixture(root,store,'prov','provisional')
            h=commit_channel(store,'historical',hist,expected_etag=None)
            commit_channel(store,'provisional',prov,expected_etag=None)
            self.assertEqual(current_channel(store,'historical').etag,h['etag'])
            with self.assertRaises(StorageIntegrityError):commit_channel(store,'historical',prov,expected_etag=h['etag'])

    def test_failed_historical_gate_cannot_be_bypassed_by_transport(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store');ref=self.fixture(root,store,'bad',status='PARTIAL')
            with self.assertRaises(StorageIntegrityError):commit_channel(store,'historical',ref,expected_etag=None)
            self.assertIsNone(current_channel(store,'historical'))

    def test_legacy_bootstrap_not_silently_recertified(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store');ref=self.fixture(root,store,'legacy',status='VALIDATED_DERIVED_UPDATE')
            with self.assertRaises(StorageIntegrityError):commit_channel(store,'historical',ref,expected_etag=None)
            result=commit_channel(store,'historical',ref,expected_etag=None,legacy_historical=True)
            self.assertTrue(result['pointer']['legacy_historical_migration'])

    def test_stale_writer_does_not_overwrite_latest_pointer(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store');a=self.fixture(root,store,'a');b=self.fixture(root,store,'b')
            first=commit_channel(store,'historical',a,expected_etag=None)
            second=commit_channel(store,'historical',b,expected_etag=first['etag'])
            with self.assertRaises(StorageConflict):commit_channel(store,'historical',a,expected_etag=first['etag'])
            self.assertEqual(current_channel(store,'historical').etag,second['etag'])

    def test_rollback_uses_committed_ancestry_and_prevents_aba(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store');a=self.fixture(root,store,'a');b=self.fixture(root,store,'b')
            first=commit_channel(store,'historical',a,expected_etag=None)
            second=commit_channel(store,'historical',b,expected_etag=first['etag'])
            third=rollback_channel(store,'historical',first['pointer']['revision_id'],expected_etag=second['etag'])
            self.assertEqual(third['pointer']['storage_bundle'],a)
            self.assertNotEqual(third['etag'],first['etag'])
            with self.assertRaises(StorageConflict):commit_channel(store,'historical',b,expected_etag=first['etag'])
            with self.assertRaises(StorageIntegrityError):rollback_channel(store,'historical',uuid4().hex,expected_etag=third['etag'])

    def test_upload_failure_never_updates_active_pointer(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=LocalObjectStore(root/'store');a=self.fixture(root,store,'a')
            first=commit_channel(store,'historical',a,expected_etag=None)
            class FailingStore:
                def get(self,key):return store.get(key)
                def put(self,*args,**kwargs):raise TimeoutError('fixture interrupted upload')
            with self.assertRaises(TimeoutError):self.fixture(root,FailingStore(),'b')
            self.assertEqual(current_channel(store,'historical').etag,first['etag'])

    def test_response_loss_after_commit_reconciled_by_exact_revision(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);base=LocalObjectStore(root/'store');ref=self.fixture(root,base,'a')
            class LostResponse:
                def get(self,key):return base.get(key)
                def put(self,key,*args,**kwargs):
                    result=base.put(key,*args,**kwargs)
                    if key.endswith('/active.json'):raise TimeoutError('fixture response loss')
                    return result
            result=commit_channel(LostResponse(),'historical',ref,expected_etag=None)
            self.assertTrue(result['response_loss_reconciled'])

    def test_remote_factory_closed_until_account_approval(self):
        with self.assertRaises(PermissionError):configured_store({'backend':'aws_s3'})
        with self.assertRaises(PermissionError):configured_store({'backend':'google_drive_api'})

    def test_distributed_publisher_lease_prevents_concurrent_publishers_and_allows_expired_takeover(self):
        with TemporaryDirectory() as tmp:
            store=LocalObjectStore(Path(tmp)/'store')
            t0=datetime(2026,11,26,10,30,tzinfo=timezone.utc)
            l1=acquire_publisher_lease(store,'github-runner-1',ttl_seconds=600,now=t0)
            self.assertEqual(l1['lease']['holder_id'],'github-runner-1')
            # Second concurrent publisher (e.g. Windows scheduler) is blocked while lease is active
            with self.assertRaises(StorageConflict):
                acquire_publisher_lease(store,'windows-scheduler',ttl_seconds=600,now=datetime(2026,11,26,10,35,tzinfo=timezone.utc))
            # Wrong holder cannot release
            with self.assertRaises(StorageConflict):
                release_publisher_lease(store,'windows-scheduler',l1['etag'],now=t0)
            # After TTL expiry, another publisher can safely take over
            l2=acquire_publisher_lease(store,'windows-scheduler',ttl_seconds=600,now=datetime(2026,11,26,10,45,tzinfo=timezone.utc))
            self.assertEqual(l2['lease']['holder_id'],'windows-scheduler')
            rel=release_publisher_lease(store,'windows-scheduler',l2['etag'],now=datetime(2026,11,26,10,46,tzinfo=timezone.utc))
            self.assertTrue(rel['lease']['released'])
            # Immediately after explicit release, another publisher can acquire without waiting for TTL
            l3=acquire_publisher_lease(store,'github-runner-2',ttl_seconds=600,now=datetime(2026,11,26,10,46,tzinfo=timezone.utc))
            self.assertEqual(l3['lease']['holder_id'],'github-runner-2')


class GoogleDriveStoreTests(unittest.TestCase):
    """Fake in-memory Google Drive REST v3 session verifying OAuth refresh, folder hierarchy, SHA256, and CAS."""
    class FakeResp:
        def __init__(self,status_code,json_data=None,content=b''):
            self.status_code=status_code
            self._json=json_data
            self.content=content
        def json(self):return self._json
        def raise_for_status(self):
            if self.status_code>=400:
                import requests
                raise requests.HTTPError(f'HTTP {self.status_code}',response=self)

    class FakeDriveSession:
        def __init__(self):
            self.files: dict[str,dict]={
                'root_folder_123':{
                    'id':'root_folder_123',
                    'name':'MarketPulseVietnam_Backup',
                    'mimeType':GoogleDriveObjectStore.FOLDER_MIME,
                    'trashed':False,
                    'permissions':[{'id':'owner','type':'user','role':'owner'}],
                }
            }
            self.seq=0
            self.token_calls=0

        def post(self,url,data=None,headers=None,params=None,timeout=None):
            if url==GoogleDriveObjectStore.TOKEN_URL:
                self.token_calls+=1
                return GoogleDriveStoreTests.FakeResp(200,{'access_token':'fake_drive_token','expires_in':3600})
            if url==GoogleDriveObjectStore.FILES_URL:
                meta=json.loads(data.decode('utf-8'))
                self.seq+=1
                fid=f'folder_{self.seq}'
                self.files[fid]={
                    'id':fid,
                    'name':meta['name'],
                    'mimeType':meta['mimeType'],
                    'parents':meta.get('parents',[]),
                    'trashed':False,
                    'modifiedTime':f'2026-11-26T00:00:{self.seq:02d}Z',
                }
                return GoogleDriveStoreTests.FakeResp(200,{'id':fid})
            raise AssertionError(f'Unexpected POST {url}')

        def get(self,url,headers=None,params=None,timeout=None):
            params=params or {}
            if url==GoogleDriveObjectStore.FILES_URL:
                q=params.get('q','')
                # Parse parent and name from query
                import re
                m_parent=re.search(r"'([^']+)' in parents",q)
                m_name=re.search(r"name = '([^']+)'",q)
                m_mime=re.search(r"mimeType = '([^']+)'",q)
                parent_id=m_parent.group(1) if m_parent else ''
                name=m_name.group(1) if m_name else ''
                mime=m_mime.group(1) if m_mime else None
                out=[]
                for f in self.files.values():
                    if f.get('trashed'):continue
                    if parent_id and parent_id not in f.get('parents',[]):continue
                    if name and f.get('name')!=name:continue
                    if mime and f.get('mimeType')!=mime:continue
                    out.append(dict(f))
                return GoogleDriveStoreTests.FakeResp(200,{'files':out})
            fid=url.rsplit('/',1)[-1]
            if fid not in self.files:
                return GoogleDriveStoreTests.FakeResp(404,{'error':{'code':404}})
            f=self.files[fid]
            if params.get('alt')=='media':
                return GoogleDriveStoreTests.FakeResp(200,content=f.get('_bytes',b''))
            return GoogleDriveStoreTests.FakeResp(200,dict(f))

        def request(self,method,url,headers=None,params=None,data=None,timeout=None):
            ctype=(headers or {}).get('Content-Type','')
            boundary=ctype.split('boundary=')[-1]
            parts=data.split((f'--{boundary}').encode('utf-8'))
            meta_part=parts[1].split(b'\r\n\r\n',1)[1].rsplit(b'\r\n',1)[0]
            body_part=parts[2].split(b'\r\n\r\n',1)[1].rsplit(b'\r\n',1)[0]
            meta=json.loads(meta_part.decode('utf-8'))
            self.seq+=1
            if method=='POST':
                fid=f'file_{self.seq}'
                rec={
                    'id':fid,
                    'name':meta['name'],
                    'mimeType':'application/octet-stream',
                    'parents':meta.get('parents',[]),
                    'trashed':False,
                    'sha256Checksum':sha256(body_part),
                    'headRevisionId':f'rev_{self.seq}',
                    'version':str(self.seq),
                    'modifiedTime':f'2026-11-26T00:00:{self.seq:02d}Z',
                    'appProperties':meta.get('appProperties',{}),
                    '_bytes':body_part,
                }
                self.files[fid]=rec
                return GoogleDriveStoreTests.FakeResp(200,dict(rec))
            if method=='PATCH':
                fid=url.rsplit('/',1)[-1]
                rec=self.files[fid]
                rec.update(
                    name=meta.get('name',rec['name']),
                    sha256Checksum=sha256(body_part),
                    headRevisionId=f'rev_{self.seq}',
                    version=str(self.seq),
                    modifiedTime=f'2026-11-26T00:00:{self.seq:02d}Z',
                    appProperties=meta.get('appProperties',{}),
                    _bytes=body_part,
                )
                return GoogleDriveStoreTests.FakeResp(200,dict(rec))
            raise AssertionError(f'Unexpected {method} {url}')

    def test_google_drive_store_oauth_cas_checksum_and_privacy_inspection(self):
        sess=self.FakeDriveSession()
        store=GoogleDriveObjectStore(
            'root_folder_123',
            session=sess,
            client_id='cid',
            client_secret='csec',
            refresh_token='rtok',
            allow_remote_write=True,
        )
        insp=store.inspect_private_configuration()
        self.assertEqual(insp['status'],'PASS')
        self.assertEqual(sess.token_calls,1)

        # Write Disabled by default
        ro_store=GoogleDriveObjectStore('root_folder_123',session=sess,access_token='tok',allow_remote_write=False)
        with self.assertRaises(PermissionError):
            ro_store.put('status/test.json',b'{}',if_absent=True)

        # Conditional create (if_absent=True) & read back
        v1=store.put('historical/manifests/active.json',b'{"rev":1}',if_absent=True)
        self.assertEqual(store.get('historical/manifests/active.json').body,b'{"rev":1}')
        with self.assertRaises(StorageConflict):
            store.put('historical/manifests/active.json',b'{"rev":2}',if_absent=True)

        # Conditional update (if_match) & stale ETag rejection
        v2=store.put('historical/manifests/active.json',b'{"rev":2}',if_match=v1.etag)
        self.assertNotEqual(v1.etag,v2.etag)
        with self.assertRaises(StorageConflict):
            store.put('historical/manifests/active.json',b'{"rev":3}',if_match=v1.etag)
        self.assertEqual(store.get('historical/manifests/active.json').body,b'{"rev":2}')

        # Detect payload tampering via SHA256 check
        for f in sess.files.values():
            if f.get('name')=='active.json':
                f['_bytes']=b'corrupted'
        with self.assertRaises(StorageIntegrityError):
            store.get('historical/manifests/active.json')


class CloudRunnerAcceptanceTests(unittest.TestCase):
    def test_20_step_cloud_runner_linux_acceptance_provisional_and_bounded_noop(self):
        from scripts.cloud_eod_runner import run_linux_acceptance_suite
        with TemporaryDirectory() as tmp:
            out=Path(tmp)/'acceptance_out.json'
            res=run_linux_acceptance_suite(Path(tmp)/'work',out)
            self.assertEqual(res['status'],'PASS')
            self.assertTrue(out.is_file())
            c1=res['cycle1_provisional_publish']
            self.assertTrue(c1['workflow_execution_success'])
            self.assertTrue(c1['provisional_publication_success'])
            self.assertFalse(c1['verified_publication_success'])
            self.assertEqual(len(c1['steps']),20)
            c2=res['cycle2_bounded_retry_noop']
            self.assertTrue(c2['workflow_execution_success'])
            self.assertEqual(c2['action'],'NO_OP')
            self.assertEqual(c2['api_request_count'],0)
            self.assertTrue(res['ac_l05_financial_parity_with_windows_verified'])

    def test_cloud_to_dashboard_consumer_auto_detects_new_releases_verifies_checksum_and_retains_local_on_cloud_error(self):
        from scripts.cloud_eod_runner import create_synthetic_fixture_store, run_cloud_workflow
        from scripts.sync_cloud_to_dashboard import sync_cloud_to_dashboard
        from src.react_dashboard_data import provisional_payload
        with TemporaryDirectory() as tmp:
            work=Path(tmp)/'work'
            store,boot_ref,ref_cand=create_synthetic_fixture_store(work)
            cal=json.loads((work/'fixture_windows_source/configs/hose_collection_calendar.json').read_text(encoding='utf-8'))
            target_day=cal['trading_dates'][-1]

            # Prepare a laptop dashboard runtime initialized before cloud runner ran (has only historical release, no provisional release yet)
            laptop_root=Path(tmp)/'laptop_dashboard'
            shutil.copytree(work/'fixture_windows_source',laptop_root)
            self.assertFalse((laptop_root/'data/eod_sync/provisional_active.json').exists())

            # Scenario 1 (TASK-E02 steps 1-3): Laptop is off while GitHub Actions cloud pipeline runs and publishes a new Provisional release
            cloud_runtime=work/'github_runner_1730'
            cloud_res=run_cloud_workflow(
                store,
                cloud_runtime,
                bootstrap_ref=boot_ref,
                now_vn=datetime.fromisoformat(f'{target_day}T17:30:00+07:00'),
                scheduled=True,
                publish_provisional=True,
                allow_live_ssi=False,
                reference_candidate=ref_cand,
            )
            self.assertTrue(cloud_res['provisional_publication_success'])
            published_prov_id=cloud_res['release_id']
            shutil.rmtree(cloud_runtime)

            # Scenario 2 (TASK-E02 steps 4-6): User turns on laptop & dashboard -> sync_cloud_to_dashboard automatically pulls new release
            sync1=sync_cloud_to_dashboard(laptop_root,store=store)
            self.assertEqual(sync1['status'],'SYNCED')
            self.assertTrue(sync1['connected'])
            self.assertTrue(sync1['any_release_switched'])
            self.assertEqual(sync1['provisional']['action'],'SWITCHED_TO_NEW_RELEASE')
            self.assertEqual(sync1['provisional_release_id'],published_prov_id)
            self.assertEqual(sync1['historical_release_id'],'hist_win_legacy_v1')

            # Dashboard consumer immediately serves the new Provisional release with exact date, coverage, and publication status
            dash_prov=provisional_payload(laptop_root,'HOSE',target_day)
            self.assertEqual(dash_prov['releaseId'],published_prov_id)
            self.assertEqual(dash_prov['tradingDate'],target_day)
            self.assertEqual(dash_prov['publicationStatus'],'PROVISIONAL')
            self.assertEqual(dash_prov['cloudSync']['status'],'SYNCED')
            self.assertTrue(dash_prov['cloudSync']['connected'])

            # Second poll with no new cloud release returns UP_TO_DATE without re-downloading
            sync2=sync_cloud_to_dashboard(laptop_root,store=store)
            self.assertEqual(sync2['status'],'UP_TO_DATE')
            self.assertFalse(sync2['any_release_switched'])

            # Scenario 3 (TASK-E01 error resilience): If cloud storage becomes unreachable or corrupt, retain previous valid local release
            class OfflineCloudStore:
                def get(self,key):raise ConnectionError('Simulated cloud network outage')
            sync_err=sync_cloud_to_dashboard(laptop_root,store=OfflineCloudStore())
            self.assertEqual(sync_err['status'],'CLOUD_ERROR_RETAINED_LOCAL')
            self.assertFalse(sync_err['connected'])
            self.assertEqual(sync_err['provisional_release_id'],published_prov_id)
            self.assertIn('ConnectionError',sync_err['error_message'])
            dash_after_err=provisional_payload(laptop_root,'HOSE',target_day)
            self.assertEqual(dash_after_err['releaseId'],published_prov_id)
            self.assertEqual(dash_after_err['cloudSync']['status'],'CLOUD_ERROR_RETAINED_LOCAL')
            self.assertIsNotNone(dash_after_err['cloudSync']['errorMessage'])


class S3SDKTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:import boto3
        except ImportError:
            temp_deps=Path(__file__).resolve().parents[1]/'.tmp/eod-storage-sdk'
            if not temp_deps.exists():raise RuntimeError('Install requirements-storage-lock.txt to run S3 SDK contract tests')
            sys.path.insert(0,str(temp_deps));import boto3
        from botocore.stub import Stubber
        cls.boto3=boto3;cls.Stubber=Stubber

    def setUp(self):
        self.client=self.boto3.client('s3',region_name='us-east-1',
            aws_access_key_id='fixture-only',aws_secret_access_key='fixture-only')
        self.stub=self.Stubber(self.client);self.stub.activate()
        self.store=S3ObjectStore(self.client,'fixture-private-bucket',allow_remote_write=True)

    def tearDown(self):
        self.stub.assert_no_pending_responses();self.stub.deactivate()

    def params(self,body):
        return {'Bucket':'fixture-private-bucket','Key':'marketpulse/fixture', 'Body':body,
            'Metadata':{'sha256':sha256(body)},'ChecksumSHA256':base64.b64encode(bytes.fromhex(sha256(body))).decode(),
            'ServerSideEncryption':'AES256'}

    def test_default_remote_write_is_disabled(self):
        with self.assertRaises(PermissionError):S3ObjectStore(self.client,'fixture-private-bucket').put('fixture',b'x',if_absent=True)

    def test_put_if_none_match_and_explicit_sha256(self):
        params=dict(self.params(b'x'),IfNoneMatch='*')
        self.stub.add_response('put_object',{'ETag':'"opaque-not-sha"','VersionId':'fixture-v1'},params)
        result=self.store.put('fixture',b'x',if_absent=True)
        self.assertEqual(result.etag,'"opaque-not-sha"');self.assertEqual(result.version_id,'fixture-v1')

    def test_put_if_match_uses_opaque_etag_exactly(self):
        params=dict(self.params(b'x'),IfMatch='"opaque-old-etag"')
        self.stub.add_response('put_object',{'ETag':'"new"'},params)
        self.store.put('fixture',b'x',if_match='"opaque-old-etag"')

    def test_precondition_failure_is_not_retried_without_condition(self):
        self.stub.add_client_error('put_object','PreconditionFailed',http_status_code=412,
            expected_params=dict(self.params(b'x'),IfNoneMatch='*'))
        with self.assertRaises(StorageConflict):self.store.put('fixture',b'x',if_absent=True)

    def test_get_checksum_verified_independent_of_etag(self):
        from botocore.response import StreamingBody
        self.stub.add_response('get_object',{'Body':StreamingBody(io.BytesIO(b'x'),1),
            'Metadata':{'sha256':sha256(b'x')},'ETag':'"opaque"'},
            {'Bucket':'fixture-private-bucket','Key':'marketpulse/fixture','ChecksumMode':'ENABLED'})
        self.assertEqual(self.store.get('fixture').body,b'x')

    def test_get_corruption_rejected(self):
        from botocore.response import StreamingBody
        self.stub.add_response('get_object',{'Body':StreamingBody(io.BytesIO(b'x'),1),
            'Metadata':{'sha256':sha256(b'other')},'ETag':'"opaque"'},
            {'Bucket':'fixture-private-bucket','Key':'marketpulse/fixture','ChecksumMode':'ENABLED'})
        with self.assertRaises(StorageIntegrityError):self.store.get('fixture')

    def test_403_not_treated_as_empty_or_missing(self):
        self.stub.add_client_error('get_object','AccessDenied',http_status_code=403,
            expected_params={'Bucket':'fixture-private-bucket','Key':'marketpulse/fixture','ChecksumMode':'ENABLED'})
        from botocore.exceptions import ClientError
        with self.assertRaises(ClientError):self.store.get('fixture')

    def test_404_is_missing_not_empty_payload(self):
        self.stub.add_client_error('get_object','NoSuchKey',http_status_code=404,
            expected_params={'Bucket':'fixture-private-bucket','Key':'marketpulse/fixture','ChecksumMode':'ENABLED'})
        with self.assertRaises(FileNotFoundError):self.store.get('fixture')

    def private_bucket_responses(self,version):
        expected={'Bucket':'fixture-private-bucket'}
        self.stub.add_response('get_bucket_versioning',{'Status':version},expected)
        self.stub.add_response('get_public_access_block',{'PublicAccessBlockConfiguration':{
            'BlockPublicAcls':True,'IgnorePublicAcls':True,'BlockPublicPolicy':True,'RestrictPublicBuckets':True}},expected)
        self.stub.add_response('get_bucket_encryption',{'ServerSideEncryptionConfiguration':{'Rules':[
            {'ApplyServerSideEncryptionByDefault':{'SSEAlgorithm':'AES256'}}]}},expected)
        self.stub.add_response('get_bucket_ownership_controls',{'OwnershipControls':{'Rules':[
            {'ObjectOwnership':'BucketOwnerEnforced'}]}},expected)

    def test_private_versioned_configuration_check_is_read_only(self):
        self.private_bucket_responses('Enabled')
        self.assertEqual(self.store.inspect_private_configuration()['status'],'PASS')

    def test_remote_write_factory_refuses_unversioned_bucket(self):
        self.private_bucket_responses('Suspended')
        with patch.object(self.boto3,'client',return_value=self.client):
            with self.assertRaises(PermissionError):configured_store({'backend':'aws_s3','region':'us-east-1',
                'bucket':'fixture-private-bucket','account_configuration_approved':True,
                'remote_writes_enabled':True,'ssi_storage_authorized':True})
