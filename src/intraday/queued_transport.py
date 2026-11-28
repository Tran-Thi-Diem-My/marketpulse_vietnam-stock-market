"""Bounded socket ingress. Only the consumer writes durable raw and updates state."""
from collections import deque
import threading
import time

import websocket


class ReceivedText(str):
    def __new__(cls, text, timing):
        obj = super().__new__(cls, text)
        obj.timing = timing
        return obj


class ReceivedBytes(bytes):
    def __new__(cls, data, timing):
        obj=super().__new__(cls,data)
        obj.timing=timing
        return obj


class QueuedTransport:
    def __init__(self, socket, clock, max_frames=4096, max_bytes=16*1024*1024):
        if max_frames < 1 or max_bytes < 1:
            raise ValueError('Positive ingress bounds required')
        self.socket, self.clock = socket, clock
        self.max_frames, self.max_bytes = max_frames, max_bytes
        self.condition = threading.Condition()
        self.frames, self.bytes = deque(), 0
        self.stopping = threading.Event()
        self.done = False
        self.error = None
        self.timeout = 1
        self.received = self.delivered = self.high_water_frames = self.high_water_bytes = 0
        self.backpressure_seconds = 0.
        self.oversize_uncommitted = 0
        socket.settimeout(.25)
        self.thread = threading.Thread(target=self._read, name='stock-socket-reader', daemon=True)
        self.thread.start()

    def _read(self):
        try:
            while not self.stopping.is_set():
                before = time.perf_counter_ns()
                before_wall = self.clock().isoformat()
                try:
                    text = self.socket.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                after = time.perf_counter_ns()
                after_wall = self.clock().isoformat()
                if not text:
                    raise ConnectionError('Socket closed')
                size = len(text if isinstance(text,bytes) else text.encode('utf-8'))
                self.received += 1
                if size > self.max_bytes:
                    self.oversize_uncommitted += 1
                    raise ValueError('Single frame exceeds ingress byte bound; coverage gap required')
                frame_type=ReceivedBytes if isinstance(text,bytes) else ReceivedText
                frame = frame_type(text, {'recv_before': before_wall, 'recv_after': after_wall,
                    'recv_before_ns': before, 'recv_after_ns': after,
                    'recv_wait_ns': after-before, 'transport_sequence': self.received})
                waiting = time.perf_counter()
                with self.condition:
                    # Even on stop, an already-received frame must be admitted and drained.
                    while len(self.frames) >= self.max_frames or self.bytes+size > self.max_bytes:
                        self.condition.wait(.1)
                    self.backpressure_seconds += time.perf_counter()-waiting
                    self.frames.append((frame,size)); self.bytes += size
                    self.high_water_frames = max(self.high_water_frames,len(self.frames))
                    self.high_water_bytes = max(self.high_water_bytes,self.bytes)
                    self.condition.notify_all()
        except Exception as exc:
            if not self.stopping.is_set() or self.oversize_uncommitted:
                self.error = exc
        finally:
            with self.condition:
                self.done = True
                self.condition.notify_all()

    def recv(self):
        deadline = time.monotonic()+self.timeout
        with self.condition:
            while not self.frames:
                if self.done:
                    if self.error:
                        raise self.error
                    raise ConnectionError('Ingress drained')
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    raise websocket.WebSocketTimeoutException('Ingress wait')
                self.condition.wait(remaining)
            frame,size = self.frames.popleft(); self.bytes -= size; self.delivered += 1
            self.condition.notify_all()
            return frame

    def send(self, text):
        return self.socket.send(text)

    def settimeout(self, seconds):
        self.timeout = seconds

    def close(self):
        self.stopping.set()
        self.socket.close()
        with self.condition:
            self.condition.notify_all()

    def stats(self):
        with self.condition:
            return {'received':self.received,'delivered':self.delivered,'pending':len(self.frames),
                    'pending_bytes':self.bytes,'high_water_frames':self.high_water_frames,
                    'high_water_bytes':self.high_water_bytes,'max_frames':self.max_frames,
                    'max_bytes':self.max_bytes,'backpressure_seconds':self.backpressure_seconds,
                    'oversize_uncommitted':self.oversize_uncommitted,'reader_done':self.done,
                    'reader_error':type(self.error).__name__ if self.error else None}
