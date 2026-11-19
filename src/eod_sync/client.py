"""SSI retry policy with immutable successful checkpoints and redacted HTTP events."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import time
from urllib.parse import urlparse
import requests
from src.eod_history import CachedSSI, response_records
from src.eod_sync.core import atomic_json


class DailySSI(CachedSSI):
    def __init__(self, rate: float = 4, log_path: Path | None = None, attempts: int = 4) -> None:
        super().__init__(rate)
        if urlparse(self.base).hostname != 'api.ssi.com.vn':
            raise ValueError('Daily synchronization only sends credentials to official SSI host')
        self.attempts, self.log_path = attempts, log_path

    def event(self, endpoint: str, kind: str, attempt: int, status: int | None = None) -> None:
        if self.log_path:
            with self.rate_lock:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps({'at': datetime.now(timezone.utc).isoformat(),
                        'endpoint': endpoint, 'kind': kind, 'attempt': attempt, 'http_status': status}) + '\n')

    def authenticate(self, rejected_token: str | None = None) -> str:
        for attempt in range(self.attempts):
            try:
                return super().authenticate(rejected_token)
            except (requests.Timeout, requests.ConnectionError) as exc:
                self.event('/api/v3/auth/token', type(exc).__name__, attempt + 1)
                if attempt + 1 == self.attempts: raise
                time.sleep(2 ** attempt)
            except requests.HTTPError as exc:
                response = exc.response
                status = response.status_code if response is not None else None
                self.event('/api/v3/auth/token', 'AUTH_HTTP_ERROR', attempt + 1, status)
                if status not in (429, 500, 502, 503, 504) or attempt + 1 == self.attempts: raise
                time.sleep(self.retry_delay(response.headers.get('Retry-After'), attempt))

    @staticmethod
    def retry_delay(header: str | None, attempt: int) -> float:
        try:
            delay = float(header)
        except (TypeError, ValueError):
            try:
                delay = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
            except (TypeError, ValueError):
                delay = 2 ** attempt
        return max(0, min(60, delay))

    def request(self, endpoint: str, params: dict, path: Path | str) -> dict | list:
        path = Path(path)
        if path.exists():
            cached = json.loads(path.read_text(encoding='utf-8'))
            if cached['endpoint'] != endpoint or cached['params'] != params:
                raise ValueError('Checkpoint query mismatch')
            response_records(cached['response'])
            return cached['response']
        if not hasattr(self.local, 'session'):
            self.local.session = requests.Session()
        for attempt in range(self.attempts):
            token = self.authenticate()
            self.throttle()
            try:
                result = self.local.session.get(self.base + endpoint, params=params,
                    headers={'Authorization': 'Bearer ' + token}, timeout=(10, 40))
                status = result.status_code
                self.event(endpoint, 'HTTP', attempt + 1, status)
                if status == 401:
                    self.authenticate(rejected_token=token)
                    continue
                if status in (429, 500, 502, 503, 504):
                    if attempt + 1 < self.attempts:
                        time.sleep(self.retry_delay(result.headers.get('Retry-After'), attempt))
                    continue
                # 403 and other non-retryable responses are explicit failures, never empty data.
                result.raise_for_status()
                payload = result.json()
                response_records(payload)
                atomic_json(path, {'fetched_at_utc': datetime.now(timezone.utc).isoformat(),
                    'endpoint': endpoint, 'params': params, 'response': payload})
                return payload
            except (requests.Timeout, requests.ConnectionError) as exc:
                self.event(endpoint, type(exc).__name__, attempt + 1)
                if attempt + 1 < self.attempts:
                    time.sleep(2 ** attempt)
        raise RuntimeError('SSI_RETRY_EXHAUSTED')
