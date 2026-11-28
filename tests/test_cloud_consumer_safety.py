"""F02 fault injection uses transport fixtures only, never production market data."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.eod_sync.object_storage import LocalObjectStore, ObjectValue, json_bytes, sha256
from src.eod_sync.storage_artifacts import (commit_channel, restore_bundle, upload_bundle, ensure_provenance_files)
from scripts.sync_cloud_to_dashboard import sync_channel_from_store, sync_cloud_to_dashboard
from tests import test_eod_object_storage as fixtures


class AlteredHead:
    def __init__(self, store, pointer):
        self.store, self.pointer = store, pointer

    def get(self, key):
        if key == 'historical/manifests/active.json':
            body = json_bytes(self.pointer)
            return ObjectValue(body, sha256(body))
        return self.store.get(key)


class CloudConsumerSafetyTests(unittest.TestCase):
    fixture = fixtures.StorageTests.fixture

    def test_provider_errors_do_not_echo_credential_material(self):
        with TemporaryDirectory() as tmp:
            with patch('scripts.sync_cloud_to_dashboard.sync_channel_from_store',
                       side_effect=RuntimeError('fixture-sensitive-refresh-token')):
                result = sync_cloud_to_dashboard(Path(tmp), store=object())
            self.assertNotIn('fixture-sensitive-refresh-token', json.dumps(result))
            self.assertEqual(result['status'], 'CLOUD_ERROR_RETAINED_LOCAL')

    def test_missing_bootstrap_chart_is_completed_from_immutable_channel(self):
        import shutil
        with TemporaryDirectory() as tmp:
            base = Path(tmp); source = base / 'source'; source.mkdir()
            (source / 'processed').mkdir()
            body = b'opaque chart transport fixture'
            (source / 'processed/chart.png').write_bytes(body)
            producer = {'status': 'PASS', 'output_sha256': {'processed/chart.png': sha256(body)}}
            (source / 'manifest.json').write_bytes(json_bytes(producer))
            store = LocalObjectStore(base / 'store')
            files = {p.relative_to(source).as_posix(): sha256(p.read_bytes()) for p in source.rglob('*') if p.is_file()}
            ref = upload_bundle(store, 'historical/releases', 'hist_chart', source, files)
            commit_channel(store, 'historical', ref, expected_etag=None)
            root = base / 'laptop'; target = root / 'data/eod_sync/releases/hist_chart'
            target.mkdir(parents=True)
            shutil.copy2(source / 'manifest.json', target / 'manifest.json')
            (root / 'data/eod_sync/active.json').write_bytes(json_bytes({'release': 'data/eod_sync/releases/hist_chart'}))
            with self.assertRaises(ValueError):sync_channel_from_store(root, store, 'historical')
            result = sync_channel_from_store(root, store, 'historical', repair_missing=True)
            self.assertFalse(result['updated'])
            self.assertEqual((target / 'processed/chart.png').read_bytes(), body)
            (target / 'processed/chart.png').write_bytes(b'corrupt')
            with self.assertRaises(ValueError):sync_channel_from_store(root, store, 'historical', repair_missing=True)

    def test_provenance_closure_is_exact_and_never_overwrites_existing_evidence(self):
        from scripts.cloud_eod_runner import collect_bootstrap_files
        with TemporaryDirectory() as tmp:
            root = Path(tmp); release = root / 'data/eod_sync/provisional/releases/fixture'
            (release / 'processed').mkdir(parents=True)
            body = b'opaque provenance transport fixture'
            expected = sha256(body)
            (release / 'processed/source.csv').write_bytes(body)
            (release / 'processed/chart.svg').write_bytes(b'opaque binary transport fixture')
            (release / 'manifest.json').write_bytes(json_bytes({'output_sha256': {'processed/source.csv': expected}}))
            ref = 'data/eod_sync/candidates/fixture/processed/source.csv'
            (release / 'quarantine_registry.json').write_bytes(json_bytes({'events': [{'evidence_reference': ref, 'source_sha256': expected}]}))
            result = ensure_provenance_files(root, release)
            self.assertEqual(result, {ref: expected})
            self.assertEqual((root / ref).read_bytes(), body)
            packed = collect_bootstrap_files(root)
            self.assertIn(ref, packed)
            self.assertIn('data/eod_sync/provisional/releases/fixture/processed/chart.svg', packed)
            (root / ref).write_bytes(b'corrupt')
            with self.assertRaises(ValueError):ensure_provenance_files(root, release)

    def test_windows_transient_rename_is_retried_without_partial_destination(self):
        import os
        with TemporaryDirectory() as tmp:
            source, root, store, head = self.setup_store(tmp)
            target = Path(tmp) / 'fresh_restore'
            original = os.rename
            attempts = []
            def rename(a, b):
                attempts.append(1)
                if len(attempts) == 1:raise PermissionError('fixture scanner lock')
                return original(a, b)
            with patch('src.eod_sync.storage_artifacts.os.rename', side_effect=rename), patch('src.eod_sync.storage_artifacts.time.sleep'):
                restore_bundle(store, head['storage_bundle'], target)
            self.assertEqual(len(attempts), 2)
            self.assertTrue((target / 'manifest.json').is_file())

    def setup_store(self, tmp):
        base = Path(tmp)
        source = base / 'source'; source.mkdir()
        root = base / 'laptop'
        store = LocalObjectStore(base / 'store')
        ref = self.fixture(source, store, 'hist1')
        head = commit_channel(store, 'historical', ref, expected_etag=None)['pointer']
        sync_channel_from_store(root, store, 'historical')
        return source, root, store, head

    def test_remote_release_id_cannot_escape_local_release_directory(self):
        with TemporaryDirectory() as tmp:
            _, root, store, head = self.setup_store(tmp)
            before = (root / 'data/eod_sync/active.json').read_bytes()
            for name in ['../escape', '../../escape', str(Path(tmp) / 'absolute'), 'C:\\escape', 'bad/name']:
                with self.subTest(name=name), patch('scripts.sync_cloud_to_dashboard.restore_bundle', side_effect=AssertionError('Unsafe restore attempted')):
                    with self.assertRaises(ValueError):
                        sync_channel_from_store(root, AlteredHead(store, dict(head, release_id=name)), 'historical')
                self.assertEqual((root / 'data/eod_sync/active.json').read_bytes(), before)

    def test_provisional_bundle_cannot_replace_historical_even_if_checksums_match(self):
        with TemporaryDirectory() as tmp:
            source, root, store, head = self.setup_store(tmp)
            prov = self.fixture(source, store, 'prov1', channel='provisional')
            producer = source / 'prov1/manifest.json'
            bad = dict(head, release_id='prov1', storage_bundle=prov,
                       producer_manifest_sha256=sha256(producer.read_bytes()))
            before = (root / 'data/eod_sync/active.json').read_bytes()
            with self.assertRaises(ValueError):sync_channel_from_store(root, AlteredHead(store, bad), 'historical')
            self.assertEqual((root / 'data/eod_sync/active.json').read_bytes(), before)

    def test_same_release_id_still_detects_corrupt_local_cache(self):
        with TemporaryDirectory() as tmp:
            _, root, store, _ = self.setup_store(tmp)
            local = root / 'data/eod_sync/releases/hist1/processed/sample.csv'
            local.write_bytes(b'corrupt transport fixture')
            with self.assertRaises(ValueError):sync_channel_from_store(root, store, 'historical')

    def test_missing_producer_binding_is_not_accepted_as_up_to_date(self):
        with TemporaryDirectory() as tmp:
            _, root, store, head = self.setup_store(tmp)
            bad = dict(head); bad.pop('producer_manifest_sha256')
            with self.assertRaises(ValueError):sync_channel_from_store(root, AlteredHead(store, bad), 'historical')

    def test_partial_sync_reports_successful_channel_instead_of_false_no_switch(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def one_channel(root, store, channel):
                if channel == 'provisional':raise ConnectionError('transport fixture outage')
                return {'channel': channel, 'updated': True, 'action': 'SWITCHED_TO_NEW_RELEASE', 'local_release_id': 'fixture-hist'}
            with patch('scripts.sync_cloud_to_dashboard.sync_channel_from_store', side_effect=one_channel):
                result = sync_cloud_to_dashboard(root, store=object())
            self.assertTrue(result['any_release_switched'])
            self.assertEqual(result['status'], 'PARTIAL_SYNC_RETAINED_LOCAL')
            self.assertEqual(result['historical']['action'], 'SWITCHED_TO_NEW_RELEASE')

    def test_failed_historical_channel_does_not_prevent_provisional_sync(self):
        with TemporaryDirectory() as tmp:
            visited = []
            def one_channel(root, store, channel):
                visited.append(channel)
                if channel == 'historical':raise ConnectionError('transport fixture outage')
                return {'channel': channel, 'updated': True, 'action': 'SWITCHED_TO_NEW_RELEASE', 'local_release_id': 'fixture-prov'}
            with patch('scripts.sync_cloud_to_dashboard.sync_channel_from_store', side_effect=one_channel):
                result = sync_cloud_to_dashboard(Path(tmp), store=object())
            self.assertEqual(visited, ['historical', 'provisional'])
            self.assertTrue(result['any_release_switched'])


if __name__ == '__main__':
    unittest.main()
