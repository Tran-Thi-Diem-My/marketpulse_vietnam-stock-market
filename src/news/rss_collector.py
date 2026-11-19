"""Polite RSS collection, conditional requests, immutable raw snapshots and SQLite."""
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import requests

from src.intraday.operations import CollectorLock
from src.intraday.storage import atomic_json
from .news_processor import parse_feed
from .storage import connect_store
from .safe_http import SafeHttp


class FeedResponse:
    def __init__(self, result):
        self.status_code, self.url = result.status, result.url
        self.headers = requests.structures.CaseInsensitiveDict(result.headers)
        self.body = result.body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'RSS_HTTP_{self.status_code}')

    def iter_content(self, size):
        for start in range(0, len(self.body), size):
            yield self.body[start:start + size]


class FeedSession:
    def __init__(self, config):
        self.client = SafeHttp({urlsplit(source['url']).hostname for source in config['sources']}, timeout=config['timeout_seconds'])
        self.limit = config['max_feed_bytes']

    def get(self, url, headers, **_):
        # Explicitly published RSS endpoints, distinct from optional HTML/image crawling.
        return FeedResponse(self.client.fetch(url, headers=headers, limit=self.limit, robots=False))

    def close(self):
        pass


def collect(root, if_due=False, session=None, now=None):
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    config = json.loads((root / 'configs/market_news.json').read_text(encoding='utf-8'))
    data = root / 'data/news'
    data.mkdir(parents=True, exist_ok=True)
    with CollectorLock(data / '.collector.lock'):
        latest_path = data / 'reports/latest.json'
        if if_due and latest_path.exists():
            previous = json.loads(latest_path.read_text(encoding='utf-8'))
            elapsed = (now - datetime.fromisoformat(previous['startedAt'])).total_seconds()
            if 0 <= elapsed < config['interval_seconds']:
                return {'status': 'SKIPPED_NOT_DUE', 'nextCheckInSeconds': round(config['interval_seconds'] - elapsed)}
        with (root / 'data/processed/stock_universe.csv').open(encoding='utf-8-sig', newline='') as handle:
            symbols = {row['symbol'].strip().upper() for row in csv.DictReader(handle)}
        http = session or FeedSession(config)
        report = {'startedAt': now.isoformat(), 'sources': [], 'status': 'COLLECTING', 'networkRequests': 0}
        db = connect_store(data / 'market_news.sqlite')
        try:
            for source in config['sources']:
                outcome = {'id': source['id'], 'publisher': source['publisher'], 'url': source['url']}
                state = db.execute('SELECT * FROM feed_state WHERE id=?', (source['id'],)).fetchone()
                headers = {'User-Agent': 'VietPulse/1.0 (local academic RSS reader)', 'Accept': 'application/rss+xml,application/xml,text/xml'}
                if state and state['etag']:
                    headers['If-None-Match'] = state['etag']
                if state and state['modified']:
                    headers['If-Modified-Since'] = state['modified']
                try:
                    host = urlsplit(source['url']).hostname or ''
                    if not source['url'].startswith('https://') or not (host == source['domain'] or host.endswith('.' + source['domain'])):
                        raise ValueError('UNAPPROVED_FEED_URL')
                    report['networkRequests'] += 1
                    with http.get(source['url'], headers=headers, timeout=(5, config['timeout_seconds']), stream=True) as response:
                        response.raise_for_status()
                        final_host = urlsplit(response.url).hostname or ''
                        if not (final_host == source['domain'] or final_host.endswith('.' + source['domain'])):
                            raise ValueError('UNAPPROVED_FEED_REDIRECT')
                        if response.status_code == 304:
                            if not state or not state['last_success']:
                                raise ValueError('NOT_MODIFIED_WITHOUT_CACHE')
                            outcome.update(status='NOT_MODIFIED', items=0)
                        else:
                            chunks, size = [], 0
                            for chunk in response.iter_content(65536):
                                size += len(chunk)
                                if size > config['max_feed_bytes']:
                                    raise ValueError('FEED_TOO_LARGE')
                                chunks.append(chunk)
                            content = b''.join(chunks)
                            raw_hash = hashlib.sha256(content).hexdigest()
                            raw_path = data / 'raw' / source['id'] / f'{raw_hash}.xml'
                            raw_path.parent.mkdir(parents=True, exist_ok=True)
                            if not raw_path.exists():
                                temp = raw_path.with_suffix('.tmp')
                                temp.write_bytes(content)
                                temp.replace(raw_path)
                            articles, issues = parse_feed(content, source, symbols, now, config['excerpt_words'])
                            if not articles:
                                raise ValueError('NO_VALID_MARKET_ARTICLES')
                            savepoint = 'feed_articles'
                            db.execute('BEGIN')
                            db.execute(f'SAVEPOINT {savepoint}')
                            try:
                                from .storage import save_articles
                                save_articles(db, articles, source['id'], now.isoformat())
                            except Exception:
                                db.execute(f'ROLLBACK TO {savepoint}')
                                raise
                            finally:
                                db.execute(f'RELEASE {savepoint}')
                            outcome.update(status='SUCCESS', items=len(articles), rejected=dict(Counter(issues)),
                                           rawFile=str(raw_path.relative_to(root)), rawSha256=raw_hash)
                        db.execute('''INSERT INTO feed_state VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                            etag=excluded.etag,modified=excluded.modified,last_success=excluded.last_success,
                            last_attempt=excluded.last_attempt,status=excluded.status,error=NULL''',
                            (source['id'], response.headers.get('ETag') or (state['etag'] if state else None),
                             response.headers.get('Last-Modified') or (state['modified'] if state else None),
                             now.isoformat(), now.isoformat(), outcome['status'], None))
                        db.commit()
                except (requests.RequestException, OSError, HTTPException, ValueError, ET.ParseError) as exc:
                    # Preserve successful cached articles even when one publisher fails.
                    db.rollback()
                    error = type(exc).__name__ + ': ' + str(exc)[:180]
                    outcome.update(status='ERROR', error=error)
                    db.execute('''INSERT INTO feed_state VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                        last_attempt=excluded.last_attempt,status=excluded.status,error=excluded.error''',
                        (source['id'], None, None, None, now.isoformat(), 'ERROR', error))
                    db.commit()
                report['sources'].append(outcome)
            successful = sum(row['status'] != 'ERROR' for row in report['sources'])
            report['status'] = 'SUCCESS' if successful == len(config['sources']) else 'PARTIAL' if successful else 'ERROR'
            report['finishedAt'] = datetime.now(timezone.utc).isoformat()
            report['storedArticles'] = db.execute('SELECT count(*) FROM articles').fetchone()[0]
            atomic_json(latest_path, report)
            atomic_json(data / 'reports' / f"run_{now:%Y%m%dT%H%M%S%fZ}.json", report)
            return report
        finally:
            db.close()
            if session is None:
                http.close()
