import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from src.vn30_reference import SOURCE_URL, load_vn30_reference, parse_basket


class Vn30ReferenceTests(unittest.TestCase):
    def html(self):
        symbols = [f'A{i:02}' for i in range(30)]
        body = '<tbody id="price-board-body">' + ''.join(f'<tr data-symbol="{s}"></tr>' for s in symbols) + '</tbody>'
        return '<table><tbody><tr data-symbol="OTHER"></tr></tbody>' + body + '</table>'

    def test_only_target_board_and_exactly_thirty_distinct(self):
        self.assertEqual(len(parse_basket(self.html())), 30)
        for invalid in (self.html().replace('A29', 'A28'), self.html().replace('<tr data-symbol="A29"></tr>', ''), '<html>Unavailable</html>'):
            with self.assertRaises(ValueError):
                parse_basket(invalid)

    def test_snapshot_requires_matching_raw_evidence_and_source(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / 'data/reference/vn30'
            directory.mkdir(parents=True)
            raw = self.html().encode()
            digest = hashlib.sha256(raw).hexdigest()
            raw_path = directory / f'{digest}.html'
            raw_path.write_bytes(raw)
            snapshot = {'sourceUrl': SOURCE_URL, 'status': 'VERIFIED_PAGE_SNAPSHOT', 'rawSha256': digest,
                'symbols': parse_basket(self.html()), 'observedAt': '2026-11-18T20:00:00+07:00'}
            path = directory / 'snapshot.json'
            path.write_text(json.dumps(snapshot))
            self.assertEqual(load_vn30_reference(temp)['symbols'], snapshot['symbols'])
            raw_path.write_bytes(b'changed')
            self.assertIsNone(load_vn30_reference(temp))
            raw_path.write_bytes(raw)
            snapshot['sourceUrl'] = 'https://example.com'
            path.write_text(json.dumps(snapshot))
            self.assertIsNone(load_vn30_reference(temp))

    def test_missing_reference_does_not_invent_membership(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertIsNone(load_vn30_reference(temp))
