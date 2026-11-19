"""Synthetic RSS fixtures never get published to the application's real news store."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests

from src.news.news_processor import canonical_url, parse_feed, title_features, published_time, plain
from src.news.news_ranker import rank_articles
from src.news.rss_collector import collect
from src.news.storage import news_snapshot

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 18, 10, tzinfo=timezone.utc)


def rss(domain='cafef.vn', title='FPT công bố lợi nhuận', date='Wed, 18 Nov 26 16:00:00 +0700', link=None):
    link = link or f'https://{domain}/test-article.htm'
    return f'''<rss version="2.0"><channel><item><title>{title}</title><link>{link}</link>
      <pubDate>{date}</pubDate><description><![CDATA[<p>Short fixture excerpt.</p><script>bad()</script><img src="https://example.invalid/no-image"/>]]></description>
      </item></channel></rss>'''.encode()


class Response:
    status_code = 200
    headers = {'ETag': 'test-etag'}
    def __init__(self, url, status=200):
        self.url, self.status_code = url, status
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def raise_for_status(self):
        if self.status_code >= 400: raise requests.HTTPError(f'HTTP {self.status_code}')
    def iter_content(self, _): yield rss('cafef.vn' if 'cafef.vn' in self.url else 'vietstock.vn')


class Session:
    def __init__(self, status=200): self.status, self.calls = status, []
    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return Response(url, self.status)


class MarketNewsTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT/'configs/market_news.json').read_text(encoding='utf-8'))
        self.source = self.config['sources'][0]

    def test_url_canonicalization_deduplicates_tracking_and_http(self):
        self.assertEqual(canonical_url('http://www.vietstock.vn/test.htm?utm_source=a&id=1#x', 'vietstock.vn'),
                         'https://vietstock.vn/test.htm?id=1')
        for url in ('javascript:alert(1)', 'https://evil.invalid/test', 'https://cafef.vn.evil.invalid/a'):
            with self.assertRaises(ValueError): canonical_url(url, 'cafef.vn')

    def test_rss_two_digit_year_and_timezone_preserved(self):
        articles, errors = parse_feed(rss(), self.source, {'FPT'}, NOW)
        self.assertEqual(errors, [])
        self.assertEqual(articles[0]['published_at'], '2026-11-18T09:00:00+00:00')
        self.assertEqual(articles[0]['symbols'], ['FPT'])
        self.assertEqual(articles[0]['category'], 'Cổ phiếu')
        self.assertNotIn('bad()', articles[0]['summary'])
        self.assertNotIn('img', articles[0]['summary'])

    def test_missing_timezone_or_invalid_date_not_replaced_by_collection_time(self):
        for date in ('invalid', 'Wed, 18 Nov 2026 16:00:00'):
            articles, errors = parse_feed(rss(date=date), self.source, {'FPT'}, NOW)
            self.assertEqual(articles, [])
            self.assertTrue(errors)

    def test_future_publication_and_low_relevance_are_rejected(self):
        articles, _ = parse_feed(rss(date='Thu, 19 Nov 2026 16:00:00 +0700'), self.source, {'FPT'}, NOW)
        self.assertEqual(articles, [])
        articles, errors = parse_feed(rss(title='Lifestyle inspiration for dinner'), self.source, {'FPT'}, NOW)
        self.assertEqual(articles, [])
        self.assertEqual(errors, ['LOW_RELEVANCE_TITLE'])

    def test_html_entities_removed_and_excerpt_bounded(self):
        self.assertEqual(plain('<p>A &amp; B</p><style>bad</style>'), 'A & B')
        content = rss().replace(b'Short fixture excerpt.', (' '.join(['word'] * 60)).encode())
        articles, _ = parse_feed(content, self.source, {'FPT'}, NOW, 30)
        self.assertEqual(len(articles[0]['summary'].split()), 30)

    def test_xml_entities_and_html_pages_are_not_accepted_as_rss(self):
        for content in (b'<!DOCTYPE rss><rss/>', b'<html>Blocked</html>'):
            with self.assertRaises(ValueError): parse_feed(content, self.source, {'FPT'}, NOW)

    def test_ambiguous_ticker_requires_explicit_stock_context(self):
        self.assertEqual(title_features('CEO FPT discusses strategy', {'CEO', 'FPT'})[0], ['FPT'])
        self.assertIn('CEO', title_features('Cổ phiếu CEO tăng giá', {'CEO'})[0])

    def test_ranking_freshness_is_bounded_and_not_independent_confirmation(self):
        article = parse_feed(rss(), self.source, {'FPT'}, NOW)[0][0]
        copies = [article, {**article, 'id': 'other', 'publisher': 'Other publisher'}]
        ranked = rank_articles(copies, NOW, self.config)
        self.assertEqual(ranked[0]['publisherOverlapCount'], 2)
        self.assertEqual(ranked[0]['scoreBreakdown']['corroboration'], 0.)
        self.assertFalse(ranked[0]['independenceVerified'])
        self.assertLessEqual(ranked[0]['score'], 85.)
        older = rank_articles([article], NOW + timedelta(hours=8), self.config)[0]
        self.assertLess(older['score'], ranked[0]['score'])

    def setup_store(self, folder):
        root = Path(folder)
        (root/'configs').mkdir()
        shutil.copyfile(ROOT/'configs/market_news.json', root/'configs/market_news.json')
        (root/'data/processed').mkdir(parents=True)
        (root/'data/processed/stock_universe.csv').write_text('symbol\nFPT\n',encoding='utf-8')
        return root

    def test_collect_persists_raw_and_deduplicates_same_publisher_feeds(self):
        with TemporaryDirectory() as folder:
            root = self.setup_store(folder)
            report = collect(root, session=Session(), now=NOW)
            self.assertEqual(report['status'], 'SUCCESS')
            self.assertEqual(report['storedArticles'], 2)
            self.assertEqual(len(list((root/'data/news/raw').rglob('*.xml'))), 3)
            snapshot = news_snapshot(root, '2026-11-18', now=NOW)
            self.assertEqual(len(snapshot['items']), 2)
            self.assertTrue(all(row['date'].endswith('+07:00') for row in snapshot['items']))
            self.assertEqual(snapshot['metadata']['newsDate'], '2026-11-18')

    def test_conditional_get_and_due_gate_do_not_re_fetch(self):
        with TemporaryDirectory() as folder:
            root = self.setup_store(folder)
            collect(root, session=Session(), now=NOW)
            blocked = Session()
            result = collect(root, if_due=True, session=blocked, now=NOW + timedelta(minutes=1))
            self.assertEqual(result['status'], 'SKIPPED_NOT_DUE')
            self.assertEqual(blocked.calls, [])
            http = Session(304)
            report = collect(root, session=http, now=NOW + timedelta(minutes=16))
            self.assertTrue(all(row['status'] == 'NOT_MODIFIED' for row in report['sources']))
            self.assertTrue(all(call[1]['headers'].get('If-None-Match') == 'test-etag' for call in http.calls))
            self.assertEqual(report['storedArticles'], 2)

    def test_source_failures_keep_previous_news_and_publication_time(self):
        with TemporaryDirectory() as folder:
            root = self.setup_store(folder)
            collect(root, session=Session(), now=NOW)
            original = news_snapshot(root, '2026-11-18', now=NOW)['items'][0]['publishedAt']
            report = collect(root, session=Session(503), now=NOW + timedelta(hours=1))
            self.assertEqual(report['status'], 'ERROR')
            snapshot = news_snapshot(root, '2026-11-18', now=NOW + timedelta(hours=1))
            self.assertEqual(len(snapshot['items']), 2)
            self.assertEqual(snapshot['items'][0]['publishedAt'], original)

    def test_news_vietnam_day_boundary_never_falls_back_to_another_day(self):
        with TemporaryDirectory() as folder:
            root = self.setup_store(folder)
            collect(root, session=Session(), now=NOW)
            self.assertEqual(news_snapshot(root, '2026-11-19', now=NOW + timedelta(days=1))['items'], [])
            self.assertEqual(news_snapshot(root, '2026-11-17', now=NOW)['items'], [])

    def test_reader_without_database_does_not_create_a_store(self):
        with TemporaryDirectory() as folder:
            root = self.setup_store(folder)
            self.assertEqual(news_snapshot(root, now=NOW)['items'], [])
            self.assertFalse((root/'data/news/market_news.sqlite').exists())


if __name__ == '__main__':
    unittest.main()
