"""Opt-in bounded-ingress trial. Legacy collector, journal semantics and engines stay intact."""
from copy import deepcopy
import hashlib
import json
import os
from queue import Queue, Full
import threading
import time
from uuid import uuid4

import websocket

from .queued_transport import QueuedTransport
from .stock_trial import StockTrialCollector, StockTrialStore
from .stock_pilot_storage import sanitize
from .storage import DurabilityError


class TimingSink:
    """Bounded best-effort metrics only; its loss is counted, never mistaken for raw loss."""
    def __init__(self, path):
        self.queue = Queue(4096)
        self.path = path
        self.dropped = 0
        self.error = None
        self.thread = threading.Thread(target=self._write, name='stock-timing-writer', daemon=True)
        self.thread.start()

    def emit(self, row):
        try:
            self.queue.put_nowait(row)
        except Full:
            self.dropped += 1

    def _write(self):
        try:
            with self.path.open('a',encoding='utf-8') as handle:
                while True:
                    row = self.queue.get()
                    if row is None:
                        break
                    handle.write(json.dumps(row,allow_nan=False)+'\n')
                handle.flush(); os.fsync(handle.fileno())
        except Exception as exc:
            self.error = type(exc).__name__

    def close(self):
        while self.thread.is_alive():
            try:
                self.queue.put(None,timeout=.1)
                break
            except Full:
                pass
        self.thread.join()


class TimedTrialStore(StockTrialStore):
    def __init__(self,*args,**kwargs):
        self.timing_sink = None
        self.engine_stage_ns = 0
        self.pending_timing = None
        self.durable_records = 0
        self.durable_received = 0
        self.durability_failed = False
        self.last_durable_raw_id = None
        self.last_durable_raw_line = None
        super().__init__(*args,**kwargs)
        self.timing_sink = TimingSink(self.directory/'pipeline_timings.jsonl')

    def _observe_engine(self,envelope):
        began=time.perf_counter_ns()
        try:
            return super()._observe_engine(envelope)
        finally:
            self.engine_stage_ns=time.perf_counter_ns()-began

    def record(self,direction,frame,at,run_id,connection_id):
        start=time.perf_counter_ns()
        envelope={'received_at':at,'direction':direction,'frame':sanitize(frame,self.secrets),
                  'run_id':run_id,'connection_id':connection_id,'raw_id':uuid4().hex}
        timing=self.pending_timing if direction=='RECEIVED' else None
        if timing:
            envelope['transport_timing']=timing
        serialize_start=time.perf_counter_ns()
        encoded=json.dumps(envelope,ensure_ascii=False,allow_nan=False)+'\n'
        serialized=time.perf_counter_ns()
        try:
            self.raw.write(encoded); written=time.perf_counter_ns()
            self.raw.flush(); flushed=time.perf_counter_ns()
            os.fsync(self.raw.fileno()); durable=time.perf_counter_ns()
        except OSError as exc:
            self.durability_failed=True
            raise DurabilityError('Queued trial raw commit failed') from exc
        # Only a successful fsync advances the durable watermark. Engine follows commit.
        self.durable_records+=1
        self.durable_received+=direction=='RECEIVED'
        self.last_durable_raw_id=envelope['raw_id']
        self.last_durable_raw_line=self.raw_line+1
        observed=time.perf_counter_ns()
        try:
            self.observe(envelope)
        finally:
            done=time.perf_counter_ns()
            if self.timing_sink:
                self.timing_sink.emit({'kind':'RECORD','raw_id':envelope['raw_id'],
                    'raw_line':self.last_durable_raw_line,'direction':direction,
                    'processing_wall_at':at,'record_before_ns':start,'serialize_before_ns':serialize_start,
                    'serialize_after_ns':serialized,'raw_write_after_ns':written,
                    'flush_after_ns':flushed,'fsync_after_ns':durable,'engine_before_ns':observed,
                    'engine_after_ns':done,'engine_stage_ns':self.engine_stage_ns,
                    'serialize_ns':serialized-serialize_start,'raw_write_ns':written-serialized,
                    'flush_ns':flushed-written,'fsync_ns':durable-flushed,'observe_ns':done-observed,
                    'total_ns':done-start,'transport':timing})
        return envelope

    def checkpoint(self,run=None):
        start=time.perf_counter_ns()
        try:
            return super().checkpoint(run)
        finally:
            if self.timing_sink:
                self.timing_sink.emit({'kind':'CHECKPOINT','before_ns':start,
                    'after_ns':time.perf_counter_ns(),'at':self.clock().isoformat(),
                    'durable_raw_id':self.last_durable_raw_id,'durable_raw_line':self.last_durable_raw_line})

    def close(self):
        sink=self.timing_sink
        if sink:
            sink.close()
            self.save('pipeline_metrics_status.json',{'dropped':sink.dropped,'writer_error':sink.error,
                       'durable_records_this_run':self.durable_records,'last_durable_raw_id':self.last_durable_raw_id})
            self.timing_sink=None
        super().close()


class TimedTrialCollector(StockTrialCollector):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        connect=self.connect
        self.ingress_history=[]
        self.store_type=lambda *a,**kw:TimedTrialStore(*a,**kw,clock=self.clock)
        def connect_queued(*a,**kw):
            transport=QueuedTransport(connect(*a,**kw),self.clock,
                max_frames=self.config.get('ingress_max_frames',4096),
                max_bytes=self.config.get('ingress_max_bytes',16*1024*1024))
            transport.durable_received_start=self.store.durable_received
            return transport
        self.connect=connect_queued

    def on_store_ready(self):
        marker=self.store.directory/'pipeline_run_marker.json'
        if marker.exists():
            previous=json.loads(marker.read_text(encoding='utf-8'))
            if previous.get('state')=='RUNNING':
                self.store.save('pipeline_unclean_'+previous['run_id']+'.json',
                    {'prior_run':previous,'status':'UNRECONCILED_POSSIBLE_VOLATILE_TAIL',
                     'action':'Audit/reconcile source gap; queued RAM is not durable.'})
        self.store.save('pipeline_run_marker.json',{'state':'RUNNING','run_id':self.run_id,
                                                  'at':self.clock().isoformat()})
        super().on_store_ready()

    def checkpoint(self):
        report=super().checkpoint()
        if isinstance(self.ws,QueuedTransport):
            stats=self.ws.stats()
            durable=self.store.durable_received-getattr(self.ws,'durable_received_start',0)
            stats.update(at=self.clock().isoformat(),durable_received_this_connection=durable,
                         received_but_not_durable=max(0,stats['received']-durable),
                         durable_raw_id=self.store.last_durable_raw_id,
                         durable_raw_line=self.store.last_durable_raw_line,
                         timing_rows_dropped=self.store.timing_sink.dropped if self.store.timing_sink else None,
                         durability_failed=self.store.durability_failed)
            self.store.save('pipeline_health.json',stats)
        return report

    def record_received(self,message,text,decode_started_ns,decode_finished_ns):
        timing=deepcopy(getattr(text,'timing',{}))
        timing.update(decode_before_ns=decode_started_ns,decode_after_ns=decode_finished_ns,
                      decode_ns=decode_finished_ns-decode_started_ns,
                      queue_wait_ns=max(0,decode_started_ns-timing.get('recv_after_ns',decode_started_ns)),
                      journal_clock='PROCESSING_WALL_TIME',
                      note='transport recv_after is actual socket-read completion; received_at preserves processing-order replay semantics')
        self.store.pending_timing=timing
        try:
            return super().record_received(message,text,decode_started_ns,decode_finished_ns)
        finally:
            self.store.pending_timing=None

    def end_connection(self):
        transport=self.ws
        if isinstance(transport,QueuedTransport):
            transport.close()
            # Persist and observe every frame already acquired, including a producer blocked
            # on a full queue. Do not issue wire/control side effects while shutting down.
            while not transport.done or transport.frames:
                try:
                    text=transport.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                except Exception:
                    if transport.done:
                        break
                    raise
                began=time.perf_counter_ns()
                try:
                    message=json.loads(text)
                except (TypeError,ValueError,UnicodeDecodeError):
                    message={'invalid_json':True,'raw_sha256':hashlib.sha256(text.encode() if isinstance(text,str) else text).hexdigest()}
                if not self.store.durability_failed:
                    self.record_received(message,text,began,time.perf_counter_ns())
            transport.thread.join()
            stats=transport.stats()
            connection_durable=self.store.durable_received-getattr(transport,'durable_received_start',0)
            stats.update(durable_records_this_run=self.store.durable_records,
                         durable_received_this_run=self.store.durable_received,
                         durable_received_this_connection=connection_durable,
                         received_but_not_durable=max(0,stats['received']-connection_durable),
                         durability_failed=self.store.durability_failed,
                         durable_raw_id=self.store.last_durable_raw_id,
                         last_durable_raw_line=self.store.last_durable_raw_line,
                         crash_note='RAM ingress is not durable. An unclean termination requires a coverage gap audit/reconciliation; no lossless source replay is claimed.')
            self.ingress_history.append(stats)
            self.store.save('pipeline_ingress.json',self.ingress_history)
        super().end_connection()

    def run(self,*args,**kwargs):
        result=super().run(*args,**kwargs)
        if self.store is not None:
            self.store.save('pipeline_run_marker.json',{'state':result['state'],'run_id':self.run_id,
                'at':self.clock().isoformat(),'durability_failed':self.store.durability_failed})
        return result
