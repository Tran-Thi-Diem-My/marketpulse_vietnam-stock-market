"""Offline increasing-load queue test using saved real payloads, no network collector."""
import hashlib
import json
from pathlib import Path
import sys
import time
from datetime import datetime

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.intraday.protocol import VN
from src.intraday.queued_transport import QueuedTransport
from src.intraday.timed_trial import TimedTrialStore
from src.intraday.stock_trial import StockTrialStore
from src.intraday.stock_breadth_protocol import timestamp


class PacedSocket:
    def __init__(self,frames,rate):
        self.frames=iter(frames);self.rate=rate;self.start=time.perf_counter();self.n=0;self.closed=False
    def settimeout(self,_):pass
    def send(self,_):pass
    def close(self):self.closed=True
    def recv(self):
        if self.closed:return ''
        frame=next(self.frames,None)
        if frame is None:return ''
        if self.rate:
            wait=self.start+self.n/self.rate-time.perf_counter()
            if wait>0:time.sleep(wait)
        self.n+=1
        return frame


def main():
    source=ROOT/'data/intraday/stock_trial_20/2026-11-23'
    out=ROOT/'report/stock_pipeline_hardening_20261123/load_benchmark'
    out.mkdir(exist_ok=False)
    samples=[]
    for line in (source/'websocket_raw.jsonl').open(encoding='utf-8'):
        envelope=json.loads(line);frame=envelope.get('frame',{});topic=frame.get('topic','') if isinstance(frame,dict) else ''
        if envelope.get('direction')=='RECEIVED' and topic.startswith(('trade.','quote.')) and '09:20:00'<=envelope['received_at'][11:19]<'09:25:00':
            samples.append(envelope)
            if len(samples)==1500:break
    refs=json.loads((source/'references.json').read_text(encoding='utf-8'))
    symbols=json.loads((source/'report.json').read_text(encoding='utf-8'))['pilot_symbols']
    expected_hash=hashlib.sha256(''.join(json.dumps(e['frame'],sort_keys=True) for e in samples).encode()).hexdigest()
    results=[];baseline=None
    for mode,rate in [('synchronous_baseline',None),('queued_500fps',500),('queued_2000fps',2000),('queued_burst',0)]:
        directory=out/mode;directory.mkdir();(directory/'references.json').write_text(json.dumps(refs),encoding='utf-8')
        now=[timestamp(samples[0]['received_at'])]
        store=(StockTrialStore if mode=='synchronous_baseline' else TimedTrialStore)(directory,'2026-11-23',symbols=symbols,clock=lambda:now[0])
        queued=mode!='synchronous_baseline';transport=None;lags=[]
        if queued:
            transport=QueuedTransport(PacedSocket([json.dumps({'index':i,'message':e['frame']}) for i,e in enumerate(samples)],rate),lambda:datetime.now(VN),max_frames=64,max_bytes=128*1024)
        began=time.perf_counter()
        for i,e in enumerate(samples):
            frame=e['frame'];now[0]=timestamp(e['received_at'])
            if queued:
                wire=transport.recv();started=time.perf_counter_ns();decoded=json.loads(wire);finished=time.perf_counter_ns()
                if decoded['index']!=i:raise AssertionError('Queue order changed')
                frame=decoded['message'];lags.append((started-wire.timing['recv_after_ns'])/1e6)
                store.pending_timing={**wire.timing,'decode_before_ns':started,'decode_after_ns':finished,'decode_ns':finished-started}
            store.record('RECEIVED',frame,e['received_at'],'OFFLINE_BENCH','OFFLINE_BENCH')
        elapsed=time.perf_counter()-began
        if transport:
            transport.close();transport.thread.join(2)
        final=store.engine.snapshot(now[0]);normalized={key:{k:v for k,v in row.items() if k!='raw_id'} for key,row in final['stocks'].items()}
        if baseline is None:baseline=normalized
        match=normalized==baseline
        store.close()
        committed=[]
        for line in (directory/'websocket_raw.jsonl').read_text(encoding='utf-8').splitlines():committed.append(json.loads(line)['frame'])
        actual_hash=hashlib.sha256(''.join(json.dumps(f,sort_keys=True) for f in committed).encode()).hexdigest()
        lags.sort();stats=transport.stats() if transport else None
        results.append({'mode':mode,'offered_fps':rate,'frames_expected':len(samples),'frames_durable':len(committed),
                        'frame_payload_hash_match':actual_hash==expected_hash,'stock_snapshot_match':match,
                        'elapsed_seconds':elapsed,'processed_fps':len(samples)/elapsed,
                        'queue_wait_ms':{'p50':lags[len(lags)//2],'p95':lags[int((len(lags)-1)*.95)],'max':max(lags)} if lags else None,
                        'queue':stats})
    result={'status':'PASS' if all(r['frame_payload_hash_match'] and r['stock_snapshot_match'] and r['frames_durable']==r['frames_expected'] for r in results) else 'FAIL',
            'sample_count':len(samples),'source':'Real saved 23 November payloads; pacing is synthetic, not a new market observation.',
            'results':results,'limitations':['Not live SSI latency or a fifty-stock capacity certification.','Queue wait rises under sustained overload; bounded backpressure is explicit.','Per-frame fsync retained in all variants.','Host/process failure can lose volatile ingress; unclean sessions require reconciliation.']}
    (out.parent/'load_benchmark.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
    return 0 if result['status']=='PASS' else 1


if __name__=='__main__':raise SystemExit(main())
