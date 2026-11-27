import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, BadZipFile

from src.drive_archive_backup import backup_archive, restore_archive, verify_archive
from src.drive_backup import hash_file
from src.eod_sync.object_storage import StorageIntegrityError
from tests import test_drive_backup as backup_tests


class DriveArchiveTests(unittest.TestCase):
    fixture = backup_tests.DriveBackupTests.fixture

    def partial(self, root, include_pointer=False):
        path = root / '.tmp/google_drive_backup/archives/20261125T000000Z_aabbcc1122.zip'
        path.parent.mkdir(parents=True)
        with ZipFile(path, 'x') as archive:
            if include_pointer:
                archive.write(root / 'data/eod_sync/active.json', 'data/eod_sync/active.json')
            archive.write(root / 'data/raw.json', 'data/raw.json')
        return path

    def test_resume_preserves_verified_raw_and_finishes_missing_files(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            partial = self.partial(root)
            (root / 'app.py').write_bytes(b'# new source fixture')
            result = backup_archive(root, store, resume_archive=partial)
            manifest = verify_archive(result['archive'])
            self.assertEqual(manifest['resumed_verified_entries'], 1)
            self.assertEqual(result['file_count'], 4)
            target = Path(tmp) / 'restored'
            restore_archive(store, result['backup_id'], target)
            self.assertEqual((target / 'data/raw.json').read_bytes(), b'{"fixture":1}')
            self.assertEqual((target / 'app.py').read_bytes(), b'# new source fixture')

    def test_resume_rejects_unstable_last_entry_and_changed_pointer(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            partial = self.partial(root, include_pointer=True)
            (root / 'data/eod_sync/active.json').write_bytes(b'{"fixture":"release-b"}')
            with self.assertRaises(StorageIntegrityError):backup_archive(root, store, resume_archive=partial)
            self.assertEqual(list(store.rglob('*.complete.json')), [])
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            partial = self.partial(root)
            (root / 'data/raw.json').write_bytes(b'changed fixture')
            with self.assertRaises(StorageIntegrityError):backup_archive(root, store, resume_archive=partial)
            self.assertEqual(list(store.rglob('*.complete.json')), [])

    def test_resume_rejects_truncated_zip_without_publishing(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            partial = self.partial(root)
            partial.write_bytes(partial.read_bytes()[:-22])
            with self.assertRaises(BadZipFile):backup_archive(root, store, resume_archive=partial)
            self.assertEqual(list(store.rglob('*.complete.json')), [])

    def test_resume_source_reference_is_checked_and_stale_metadata_falls_back(self):
        from src.drive_backup import inventory
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            partial = self.partial(root)
            item = next(e for e in inventory(root)['files'] if e['path'] == 'data/raw.json')
            index = {'data/raw.json': dict(item, sha256='0' * 64)}
            with self.assertRaises(StorageIntegrityError):
                backup_archive(root, store, resume_archive=partial, source_hash_index=index)
            self.assertEqual(list(store.rglob('*.complete.json')), [])
            index['data/raw.json']['mtime_ns'] += 1
            result = backup_archive(root, store, resume_archive=partial, source_hash_index=index)
            self.assertEqual(verify_archive(result['archive'])['resume_source_hashes_from_unchanged_metadata'], 0)

    def test_parallel_resume_keeps_distinct_members_and_all_source_hashes(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            path = root / '.tmp/google_drive_backup/archives/20261125T000000Z_aabbcc1122.zip'
            path.parent.mkdir(parents=True)
            expected = {}
            with ZipFile(path, 'x') as archive:
                for number in range(20):
                    name = f'data/member_{number:03d}.json'
                    body = ('distinct transport fixture ' + str(number)).encode()
                    (root / name).write_bytes(body)
                    archive.writestr(name, body)
                    expected[name] = body
            result = backup_archive(root, store, resume_archive=path)
            target = Path(tmp) / 'restored'
            restore_archive(store, result['backup_id'], target)
            self.assertEqual(verify_archive(result['archive'])['resumed_verified_entries'], 20)
            self.assertTrue(all((target / n).read_bytes() == body for n, body in expected.items()))

    def test_local_rehearsal_excludes_its_own_staging(self):
        with TemporaryDirectory() as tmp:
            root, _ = self.fixture(tmp)
            store = root / '.tmp/rehearsal'
            first = backup_archive(root, store)
            second = backup_archive(root, store)
            self.assertEqual(first['file_count'], second['file_count'])
            self.assertEqual(first['file_count'], 3)
            with self.assertRaises(ValueError):backup_archive(root, root / 'data/backup')

    def test_real_zip_roundtrip_and_version_preservation(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            first = backup_archive(root, store)
            self.assertEqual(len(verify_archive(first['archive'])['files']), 3)
            (root / 'data/raw.json').write_bytes(b'{"fixture":2}')
            second = backup_archive(root, store)
            self.assertNotEqual(first['backup_id'], second['backup_id'])
            target = Path(tmp) / 'restore'
            restore_archive(store, first['backup_id'], target)
            self.assertEqual((target / 'data/raw.json').read_bytes(), b'{"fixture":1}')
            self.assertFalse(second['cloud_verified'])

    def test_corrupt_cloud_archive_is_not_restored(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            result = backup_archive(root, store)
            Path(result['archive']).write_bytes(b'corrupt')
            target = Path(tmp) / 'restore'
            with self.assertRaises(StorageIntegrityError):restore_archive(store, result['backup_id'], target)
            self.assertFalse(target.exists())

    def test_pointer_change_has_no_complete_marker(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            def change(value):
                (root / 'data/eod_sync/active.json').write_bytes(b'changed fixture')
            with self.assertRaises(StorageIntegrityError):backup_archive(root, store, change)
            self.assertEqual(list(store.rglob('*.complete.json')), [])

    def test_source_changed_during_zip_has_no_complete_marker(self):
        from src.drive_archive_backup import signature
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            calls = 0
            def changed(path):
                nonlocal calls
                result = signature(path)
                calls += 1
                return (result[0], result[1] + (calls % 2), result[2])
            with patch('src.drive_archive_backup.signature', side_effect=changed):
                with self.assertRaises(StorageIntegrityError):backup_archive(root, store)
            self.assertEqual(list(store.rglob('*.complete.json')), [])

    def test_incomplete_receipt_and_existing_destination_are_refused(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            result = backup_archive(root, store)
            with self.assertRaises(FileExistsError):restore_archive(store, result['backup_id'], root)
            (store / 'archives' / (result['backup_id'] + '.complete.json')).unlink()
            with self.assertRaises(FileNotFoundError):restore_archive(store, result['backup_id'], Path(tmp) / 'restore')
