from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

from src.intraday.protocol import VN
from src.intraday.queued_transport import QueuedTransport
from src.intraday.timed_trial import TimedTrialStore, TimedTrialCollector
from src.intraday.stock_trial import StockTrialStore
from src.intraday.stock_breadth_protocol import timestamp
from src.intraday.storage import DurabilityError
from tests.test_stock_trial import CONFIG, SYMBOLS20, refs
from tests.test_stock_breadth_engine import DAY, envelope
from tests.test_stock_pilot_collector import FakeSocket

ROOT=Path(__file__).resolve().parents[1]


class BurstSocket:
    def __init__(self,frames):
        self.frames=iter(frames)
        self.closed=False
        self.sent=[]
    def settimeout(self,_): pass
    def send(self,text):self.sent.append(text)
    def recv(self):return next(self.frames,'') if not self.closed else ''
    def close(self):self.closed=True


class TimedTrialTests(unittest.TestCase):
    def test_binary_and_invalid_utf8_still_reach_consumer(self):
        frames=[b'{"n":1}',b'\xff\xfe']
        transport=QueuedTransport(BurstSocket(frames),lambda:datetime.now(VN),max_frames=1,max_bytes=64)
        try:
            self.assertEqual(transport.recv(),frames[0])
            invalid=transport.recv()
            self.assertEqual(invalid,frames[1])
            self.assertIn('recv_after_ns',invalid.timing)
        finally:
            transport.close();transport.thread.join(2)
        self.assertEqual(transport.received,2)
        self.assertEqual(transport.delivered,2)

    def test_collector_control_frames_and_shutdown_keep_every_trade(self):
        with TemporaryDirectory() as tmp:
            stop=threading.Event();now=timestamp(DAY+'T09:30:00+07:00')
            topics=[f'{kind}.{s}'+('@tick' if kind!='market' else '') for kind in ('trade','market','quote') for s in SYMBOLS20]
            frames=[{'method':'SUBSCRIBE','status':'ok'},{'trading':'','data':';'.join(topics)}]
            frames += [envelope(symbol='FPT',volume=str((i+1)*100),raw_id=str(i))['frame'] for i in range(30)]
            config={**CONFIG,'data_dir':tmp,'calendar_file':str(ROOT/CONFIG['calendar_file']),
                    'ingress_max_frames':2,'ingress_max_bytes':2048}
            collector=TimedTrialCollector(config,stop=stop,clock=lambda:now,
                                          connect=lambda *a,**kw:FakeSocket(frames,stop))
            def refresh(_):
                collector.store.references=refs(available='09:30:00')
                collector.checkpoint()
            with patch.object(collector,'token',return_value='FIXTURE_TOKEN'),patch.object(collector,'refresh_safely',side_effect=refresh):
                result=collector.run()
            self.assertEqual(result['exit_code'],0)
            self.assertEqual(result['maximum_observed_confirmed_topic_count'],60)
            report=json.loads(Path(result['report']).read_text(encoding='utf-8'))
            self.assertEqual(report['message_counts']['trade'],30)
            for stat in collector.ingress_history:
                self.assertEqual(stat['received_but_not_durable'],0)
            marker=json.loads((Path(result['report']).parent/'pipeline_run_marker.json').read_text(encoding='utf-8'))
            self.assertEqual(marker['state'],'STOPPED')

    def test_unclean_marker_requires_reconciliation(self):
        with TemporaryDirectory() as tmp:
            now=timestamp(DAY+'T09:16:00+07:00')
            store=TimedTrialStore(tmp,DAY,symbols=SYMBOLS20,clock=lambda:now)
            store.save('pipeline_run_marker.json',{'state':'RUNNING','run_id':'prior','at':now.isoformat()})
            collector=TimedTrialCollector({**CONFIG,'data_dir':tmp},clock=lambda:now)
            collector.store=store
            try:
                collector.on_store_ready()
                gap=json.loads((Path(tmp)/'pipeline_unclean_prior.json').read_text(encoding='utf-8'))
                self.assertEqual(gap['status'],'UNRECONCILED_POSSIBLE_VOLATILE_TAIL')
            finally:
                if collector.dynamic_manager:collector.dynamic_manager.close()
                store.close()

    def test_bounded_queue_backpressure_keeps_every_acquired_frame(self):
        socket=BurstSocket([json.dumps({'n':i}) for i in range(100)])
        transport=QueuedTransport(socket,lambda:datetime.now(VN),max_frames=2,max_bytes=64)
        rows=[]
        while True:
            try:
                row=transport.recv();rows.append(json.loads(row)['n'])
                self.assertIn('recv_before_ns',row.timing)
                time.sleep(.0005)
            except ConnectionError:break
        transport.close();transport.thread.join(2)
        self.assertEqual(rows,list(range(100)))
        self.assertLessEqual(transport.high_water_frames,2)
        self.assertLessEqual(transport.high_water_bytes,64)
        self.assertEqual(transport.received,transport.delivered)

    def test_oversize_is_explicit_coverage_failure(self):
        transport=QueuedTransport(BurstSocket(['123456']),lambda:datetime.now(VN),max_bytes=2)
        with self.assertRaisesRegex(ValueError,'coverage gap'):transport.recv()
        transport.close();transport.thread.join(2)
        self.assertEqual(transport.oversize_uncommitted,1)

    def test_fsync_failure_never_updates_engine_or_durable_watermark(self):
        with TemporaryDirectory() as tmp:
            store=TimedTrialStore(tmp,DAY,symbols=SYMBOLS20,clock=lambda:timestamp(DAY+'T09:16:00+07:00'))
            try:
                e=envelope()
                with patch('src.intraday.timed_trial.os.fsync',side_effect=OSError('fixture disk error')):
                    with self.assertRaises(DurabilityError):store.record('RECEIVED',e['frame'],e['received_at'],'r','c')
                self.assertTrue(store.durability_failed)
                self.assertEqual(store.durable_records,0)
                self.assertIsNone(store.engine.latest['FPT'])
            finally:store.close()

    def test_drain_on_shutdown_persists_all_acquired_frames(self):
        with TemporaryDirectory() as tmp:
            now=timestamp(DAY+'T09:16:00+07:00')
            collector=TimedTrialCollector({**CONFIG,'data_dir':tmp},clock=lambda:now)
            collector.run_state['connection_id']='fixture-connection'
            collector.store=TimedTrialStore(tmp,DAY,symbols=SYMBOLS20,clock=lambda:now)
            frames=[json.dumps(envelope(volume=str((i+1)*100),raw_id=str(i))['frame']) for i in range(20)]
            collector.ws=QueuedTransport(BurstSocket(frames),lambda:now,max_frames=2,max_bytes=2000)
            time.sleep(.01)
            try:
                collector.end_connection()
                stats=collector.ingress_history[-1]
                self.assertEqual(stats['received'],stats['delivered'])
                self.assertEqual(stats['received'],stats['durable_received_this_run'])
                self.assertEqual(stats['pending'],0)
            finally:collector.store.close()

    def test_timed_raw_replays_into_legacy_store_and_timings_present(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'references.json').write_text(json.dumps(refs()),encoding='utf-8')
            now=timestamp(DAY+'T09:17:00+07:00')
            store=TimedTrialStore(p,DAY,symbols=SYMBOLS20,clock=lambda:now)
            for i in range(20):
                e=envelope(symbol=SYMBOLS20[i],raw_id=str(i))
                store.pending_timing={'recv_before':'fixture','recv_after':'fixture'}
                store.record('RECEIVED',e['frame'],e['received_at'],'r','c')
            expected=store.checkpoint();snap=json.loads((p/'breadth_latest.json').read_text(encoding='utf-8'))
            store.close()
            metrics=[json.loads(x) for x in (p/'pipeline_timings.jsonl').read_text(encoding='utf-8').splitlines()]
            record=next(x for x in metrics if x['kind']=='RECORD')
            for field in ('fsync_ns','raw_write_ns','engine_stage_ns','transport'):self.assertIn(field,record)
            self.assertTrue(any(x['kind']=='CHECKPOINT' for x in metrics))
            restored=StockTrialStore(p,DAY,symbols=SYMBOLS20,clock=lambda:now)
            try:
                restored.checkpoint()
                self.assertEqual(json.loads((p/'breadth_latest.json').read_text(encoding='utf-8')),snap)
                self.assertEqual(restored.engine.counts,restored.engine.recompute())
            finally:restored.close()
