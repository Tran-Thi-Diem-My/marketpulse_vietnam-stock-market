from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.intraday.stock_breadth_protocol import SYMBOLS
from src.intraday.stock_breadth_replay import Replay, final_price_comparison
from tests.test_stock_breadth_engine import DAY, envelope, reference_document


def fixture(directory, records=None, refs=None):
    directory = Path(directory)
    records = records if records is not None else [
        envelope(price='10100', received='09:15:59', raw_id='early'),
        envelope(price='9900', volume='200', source='09:15:59', received='09:16:01', raw_id='delayed'),
        envelope(price='10000', volume='300', source='09:17:00', received='09:17:00', raw_id='boundary')]
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'websocket_raw.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in records), encoding='utf-8')
    for name, value in [('references.json', refs or reference_document()),
                        ('report.json', {'session_date': DAY, 'pilot_symbols': list(SYMBOLS),
                                         'started_at': f'{DAY}T09:14:00+07:00',
                                         'ended_at': f'{DAY}T09:18:00+07:00'}),
                        ('subscriptions.json', {'session_date': DAY})]:
        (directory / name).write_text(json.dumps(value), encoding='utf-8')
    return directory


class StockBreadthReplayTests(unittest.TestCase):
    def test_receive_time_no_lookahead_and_exact_boundary_inclusion(self):
        with TemporaryDirectory() as tmp:
            replay = Replay(fixture(tmp)).run()
            snapshots = {s['as_of'][11:16]: s for s in replay.snapshots}
            self.assertEqual(len(snapshots), 4)
            self.assertEqual(snapshots['09:15']['UNKNOWN'], 5)
            self.assertEqual(snapshots['09:16']['stocks']['FPT']['price_vnd'], '10100')
            self.assertEqual(snapshots['09:17']['stocks']['FPT']['price_vnd'], '10000')
            self.assertEqual(snapshots['09:18']['U'], 1)
            self.assertEqual(replay.stats['prefix_recompute_mismatches'], 0)
            self.assertEqual(snapshots['09:16']['stocks']['HPG']['state'], 'UNKNOWN')
            self.assertIsNone(snapshots['09:16']['stocks']['HPG']['price_vnd'])

    def test_future_reference_is_not_used_in_past_snapshot(self):
        with TemporaryDirectory() as tmp:
            replay = Replay(fixture(tmp, refs=reference_document('09:16:30'))).run()
            self.assertEqual(replay.snapshots[1]['UNKNOWN'], 5)
            self.assertIsNone(replay.snapshots[1]['stocks']['FPT']['ref_price_vnd'])
            self.assertEqual(replay.snapshots[2]['U'], 1)

    def test_future_suffix_cannot_change_completed_past_snapshot(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = envelope(price='10100', received='09:15:59')
            prefix = Replay(fixture(root / 'prefix', [first])).run()
            extended = Replay(fixture(root / 'extended', [first, envelope(price='9900', volume='200',
                              source='09:16:00', received='09:16:01', raw_id='future')])).run()
            self.assertEqual(prefix.snapshots[:2], extended.snapshots[:2])

    def test_midstream_and_completed_restart_equal_uninterrupted(self):
        with TemporaryDirectory() as tmp:
            directory = fixture(Path(tmp) / 'input')
            full = Replay(directory).run()
            for line in (1, 2, 3):
                interrupted = Replay(directory).run(stop_after=line)
                path = Path(tmp) / f'checkpoint{line}.json'
                interrupted.checkpoint(path)
                resumed = Replay.resume(directory, path).run()
                self.assertEqual(resumed.snapshots, full.snapshots)
                self.assertEqual(resumed.final, full.final)
                self.assertEqual(resumed.engine.dump(), full.engine.dump())
                self.assertEqual(resumed.stats, full.stats)
            full.checkpoint(Path(tmp) / 'complete.json')
            self.assertEqual(Replay.resume(directory, Path(tmp) / 'complete.json').run().final, full.final)

    def test_restart_rejects_source_mutation_and_bad_cursor(self):
        with TemporaryDirectory() as tmp:
            directory = fixture(Path(tmp) / 'input')
            replay = Replay(directory).run(stop_after=1)
            path = Path(tmp) / 'checkpoint.json'
            replay.checkpoint(path)
            saved = json.loads(path.read_text(encoding='utf-8'))
            saved['offset'] += 1
            path.write_text(json.dumps(saved), encoding='utf-8')
            with self.assertRaises(ValueError):
                Replay.resume(directory, path)
            replay.checkpoint(path)
            with (directory / 'websocket_raw.jsonl').open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(envelope(raw_id='modified')) + '\n')
            with self.assertRaises(ValueError):
                Replay.resume(directory, path)

    def test_invalid_trade_is_quarantined_and_raw_not_modified(self):
        with TemporaryDirectory() as tmp:
            bad = envelope(price='NaN', received='09:16:02', raw_id='bad')
            directory = fixture(tmp, [envelope(price='10100'), bad])
            before = (directory / 'websocket_raw.jsonl').read_bytes()
            replay = Replay(directory).run()
            self.assertEqual(replay.stats['invalid_trade_or_frame'], 1)
            self.assertEqual(replay.final['A'], 1)
            self.assertEqual(replay.anomalies[0]['raw_line'], 2)
            self.assertEqual((directory / 'websocket_raw.jsonl').read_bytes(), before)

    def test_corrupt_raw_fails_without_repair_and_clock_regression_fails(self):
        with TemporaryDirectory() as tmp:
            directory = fixture(tmp)
            raw = directory / 'websocket_raw.jsonl'
            with raw.open('ab') as handle:
                handle.write(b'{torn-tail')
            before = raw.read_bytes()
            with self.assertRaisesRegex(ValueError, 'corrupt_raw_journal'):
                Replay(directory).run()
            self.assertEqual(raw.read_bytes(), before)
            fixture(tmp, [envelope(received='09:16:00'), envelope(received='09:15:59', raw_id='back')])
            with self.assertRaisesRegex(ValueError, 'journal_receive_order'):
                Replay(directory).run()

    def test_historical_final_price_missing_wrong_identity_and_match(self):
        with TemporaryDirectory() as tmp:
            directory = fixture(Path(tmp) / 'input')
            replay = Replay(directory).run()
            rest = Path(tmp) / 'rest'
            rest.mkdir()
            self.assertEqual(final_price_comparison(replay, rest)['FPT']['status'], 'PARTIAL')
            doc = {'session_date': DAY, 'symbol': 'FPT', 'data': [
                {'symbol': 'FPT', 'tradingDate': '2026/11/19 09:17:00', 'volume': '300', 'close': '10000'}]}
            path = rest / 'FPT_1m_complete.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            self.assertEqual(final_price_comparison(replay, rest)['FPT']['status'], 'PASS')
            doc['data'][0]['close'] = '9900'
            path.write_text(json.dumps(doc), encoding='utf-8')
            self.assertEqual(final_price_comparison(replay, rest)['FPT']['status'], 'FAIL')
            doc['symbol'] = 'HPG'
            path.write_text(json.dumps(doc), encoding='utf-8')
            self.assertEqual(final_price_comparison(replay, rest)['FPT']['status'], 'FAIL')
