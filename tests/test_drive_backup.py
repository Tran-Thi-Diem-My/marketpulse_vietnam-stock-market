import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.drive_backup import backup, restore, inventory, capture, hash_file, json_bytes, write_new, sha256
from src.eod_sync.object_storage import StorageIntegrityError


class DriveBackupTests(unittest.TestCase):
    def test_duplicate_contents_share_one_blob(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            (root / 'data/a.csv').write_bytes(b'duplicate fixture')
            (root / 'data/b.csv').write_bytes(b'duplicate fixture')
            result = backup(root, store)
            blobs = [p for p in (store / 'objects').rglob('*') if p.is_file()]
            self.assertEqual(result['file_count'], 5)
            self.assertEqual(len(blobs), 4)
            self.assertEqual(result['reused_blobs'], 1)

    def fixture(self, directory):
        root = Path(directory) / 'source'
        (root / 'data/eod_sync').mkdir(parents=True)
        (root / 'data/raw.json').write_bytes(b'{"fixture":1}')
        (root / 'data/eod_sync/active.json').write_bytes(b'{"fixture":"release-a"}')
        (root / 'README.md').write_bytes(b'fixture')
        return root, Path(directory) / 'backup'

    def test_backup_restore_reopen_and_incremental_only_adds_new_content(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            first = backup(root, store)
            second = backup(root, store)
            self.assertFalse(first['cloud_verified'])
            self.assertEqual(second['reused_blobs'], first['file_count'])
            (root / 'data/raw.json').write_bytes(b'{"fixture":2}')
            third = backup(root, store)
            self.assertEqual(third['reused_blobs'], first['file_count'] - 1)
            target = Path(tmp) / 'restored'
            restore(Path(str(store)), first['backup_id'], target)
            self.assertEqual((target / 'data/raw.json').read_bytes(), b'{"fixture":1}')
            self.assertEqual((root / 'data/raw.json').read_bytes(), b'{"fixture":2}')

    def test_secrets_dependencies_and_lock_files_are_excluded(self):
        with TemporaryDirectory() as tmp:
            root, _ = self.fixture(tmp)
            for name in ['.env', 'token.json', 'client_secret.json', 'sync.lock', 'service_account.json']:
                (root / 'data' / name).write_bytes(b'excluded-fixture')
            (root / 'Dashboard/node_modules').mkdir(parents=True)
            (root / 'Dashboard/node_modules/x.js').write_bytes(b'excluded-fixture')
            self.assertEqual(inventory(root)['file_count'], 3)

    def test_destination_cannot_be_inside_data(self):
        with TemporaryDirectory() as tmp:
            root, _ = self.fixture(tmp)
            with self.assertRaises(ValueError):
                backup(root, root / 'data/backup')

    def test_corrupt_blob_blocks_restore_and_existing_backup_reuse(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            result = backup(root, store)
            blob = next(p for p in (store / 'objects').rglob('*') if p.is_file())
            blob.write_bytes(b'corrupt')
            target = Path(tmp) / 'restored'
            with self.assertRaises(StorageIntegrityError):restore(store, result['backup_id'], target)
            self.assertFalse(target.exists())
            with self.assertRaises(StorageIntegrityError):backup(root, store)

    def test_changed_source_never_creates_complete_snapshot(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            original_hash = hash_file
            def modify_source(path):
                result = original_hash(path)
                if path.name == 'raw.json' and path.parent.name == 'data':
                    path.write_bytes(b'changed fixture')
                return result
            with patch('src.drive_backup.hash_file', side_effect=modify_source):
                with self.assertRaises(StorageIntegrityError):backup(root, store)
            self.assertEqual(list(store.rglob('COMPLETE.json')), [])

    def test_changed_publication_pointer_blocks_completion(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            def change(_):
                (root / 'data/eod_sync/active.json').write_bytes(b'{"fixture":"release-b"}')
            with self.assertRaises(StorageIntegrityError):backup(root, store, progress=change)
            self.assertEqual(list(store.rglob('COMPLETE.json')), [])

    def test_upload_failure_preserves_previous_completed_snapshot(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            first = backup(root, store)
            with patch('src.drive_backup.capture', side_effect=OSError('fixture failure')):
                with self.assertRaises(OSError):backup(root, store)
            self.assertEqual(len(list(store.rglob('COMPLETE.json'))), 1)
            self.assertEqual(restore(store, first['backup_id'], Path(tmp) / 'restored')['status'], 'RESTORE_VERIFIED')

    def test_restore_requires_complete_marker_and_new_destination(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            first = backup(root, store)
            with self.assertRaises(FileExistsError):restore(store, first['backup_id'], root)
            (Path(first['manifest']).parent / 'COMPLETE.json').unlink()
            with self.assertRaises(FileNotFoundError):restore(store, first['backup_id'], Path(tmp) / 'restored')

    def test_manifest_path_escape_and_checksum_tamper_are_rejected(self):
        with TemporaryDirectory() as tmp:
            root, store = self.fixture(tmp)
            first = backup(root, store)
            path = Path(first['manifest'])
            original = path.read_bytes()
            path.write_bytes(b'corrupt')
            with self.assertRaises(StorageIntegrityError):restore(store, first['backup_id'], Path(tmp) / 'restored')
            manifest = json.loads(original)
            manifest['files'][0]['path'] = '../escape.json'
            body = json_bytes(manifest)
            path.write_bytes(body)
            (path.parent / 'COMPLETE.json').write_bytes(json_bytes({'manifest_sha256': sha256(body), 'backup_id': first['backup_id']}))
            with self.assertRaises(ValueError):restore(store, first['backup_id'], Path(tmp) / 'restored')


if __name__ == '__main__':
    unittest.main()
