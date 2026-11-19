"""Image security and article association fixtures; no network or production data."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from PIL import Image

from src.news.article_images import extract_article_image, rss_image_candidates, enrich_images
from src.news.safe_http import SafeHttp, HttpResult, public_addresses, checked_url
from src.news.storage import connect_store, save_articles
from src.news.news_processor import parse_feed
from tests.test_market_news import rss, NOW, ROOT


def picture(width=800, height=450):
    stream = BytesIO()
    Image.new('RGB', (width, height), '#994444').save(stream, format='JPEG')
    return stream.getvalue()


class FakeHttp:
    def __init__(self, routes=None):
        self.routes, self.calls = routes or {}, []

    def fetch(self, url, method='GET', **_):
        self.calls.append((url, method))
        result = self.routes.get((url, method)) or self.routes.get(url)
        if isinstance(result, Exception):
            raise result
        if result:
            return result
        if url.endswith('.jpg'):
            return HttpResult(200, {'content-type': 'image/jpeg'}, b'' if method == 'HEAD' else picture(), url)
        return HttpResult(200, {'content-type': 'text/html'}, b'<html></html>', url)


class NewsImagesTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / 'configs/market_news.json').read_text(encoding='utf-8'))
        self.policy = self.config['images']
        self.article = {'url': 'https://cafef.vn/article.chn'}
        self.image = 'https://cafefcdn.com/article.jpg'

    def extract(self, client=None, images=None, used=()):
        return extract_article_image(self.article, [self.image] if images is None else images,
            client or FakeHttp(), self.policy, used)

    def test_rss_media_thumbnail_enclosure_and_description_priority(self):
        entry = ET.fromstring('''<item xmlns:media="http://search.yahoo.com/mrss/">
          <media:thumbnail url="//cafefcdn.com/thumb.jpg"/><enclosure type="audio/mp3" url="/bad.mp3"/>
          <media:content type="image/jpeg" url="https://cafefcdn.com/main.jpg"/>
          <enclosure type="image/jpeg" url="/enclosure.jpg"/>
          <description>&lt;img src="/description.jpg"/&gt;</description></item>''')
        candidates = rss_image_candidates(entry, self.article['url'])
        self.assertEqual(candidates, ['https://cafefcdn.com/main.jpg', 'https://cafefcdn.com/thumb.jpg',
            'https://cafef.vn/enclosure.jpg', 'https://cafef.vn/description.jpg'])
        http = FakeHttp()
        result = self.extract(http)
        self.assertEqual((result['image_url'], result['image_source'], result['image_status']), (self.image, 'RSS', 'VALID'))
        self.assertFalse(any(url == self.article['url'] for url, _ in http.calls))

    def test_open_graph_and_relative_url_without_rss(self):
        policy = {**self.policy, 'image_hosts': ['cafef.vn']}
        http = FakeHttp({self.article['url']: HttpResult(200, {'content-type': 'text/html'},
            b'<meta property="og:image" content="/media/own.jpg">', self.article['url'])})
        result = extract_article_image(self.article, [], http, policy)
        self.assertEqual(result['image_url'], 'https://cafef.vn/media/own.jpg')
        self.assertEqual(result['image_source'], 'OPEN_GRAPH')

    def test_no_metadata_never_uses_arbitrary_html_image(self):
        http = FakeHttp({self.article['url']: HttpResult(200, {'content-type': 'text/html'},
            b'<img src="https://cafefcdn.com/banner.jpg">', self.article['url'])})
        self.assertEqual(self.extract(http, [])['image_status'], 'UNAVAILABLE')

    def test_forbidden_missing_and_timeout_images(self):
        for outcome in (HttpResult(403, {}, b'', self.image), HttpResult(404, {}, b'', self.image), TimeoutError('fixture timeout')):
            with self.subTest(outcome=outcome):
                result = self.extract(FakeHttp({self.image: outcome}))
                self.assertIsNone(result['image_url'])
                self.assertEqual(result['image_status'], 'UNAVAILABLE')
                self.assertTrue(result['image_error'])

    def test_small_or_tracking_image_rejected(self):
        for width, height in ((1, 1), (120, 90), (800, 40)):
            http = FakeHttp({(self.image, 'GET'): HttpResult(200, {'content-type': 'image/jpeg'}, picture(width, height), self.image)})
            self.assertIn('IMAGE_TOO_SMALL', self.extract(http)['image_error'])

    def test_non_image_and_oversized_metadata_rejected_before_download(self):
        for headers in ({'content-type': 'text/html'}, {'content-type': 'image/jpeg', 'content-length': '999999999'}):
            http = FakeHttp({(self.image, 'HEAD'): HttpResult(200, headers, b'', self.image)})
            self.assertIsNone(self.extract(http)['image_url'])
            self.assertNotIn((self.image, 'GET'), http.calls)
        http = FakeHttp({(self.image, 'GET'): HttpResult(200, {'content-type': 'image/jpeg'}, b'<html>bad</html>', self.image)})
        self.assertIsNone(self.extract(http)['image_url'])

    def test_two_articles_keep_their_own_images_and_reject_shared_url(self):
        first = self.extract()
        second = self.extract(images=['https://cafefcdn.com/second.jpg'], used=[first['image_url']])
        self.assertNotEqual(first['image_url'], second['image_url'])
        self.assertIsNone(self.extract(used=[first['image_url']])['image_url'])

    def test_supported_actual_format_is_authoritative_when_cdn_mime_is_imprecise(self):
        http = FakeHttp({(self.image, 'GET'): HttpResult(200, {'content-type': 'image/png'}, picture(), self.image)})
        self.assertEqual(self.extract(http)['image_status'], 'VALID')

    def test_generic_logo_and_unapproved_host_rejected(self):
        for url in ('https://cafefcdn.com/logo.jpg', 'https://cafefcdn.com/banner.jpg', 'https://localhost/test.jpg',
                    'https://cafefcdn.com.evil.invalid/image.jpg', 'file:///etc/passwd', 'https://cafefcdn.com:444/a.jpg'):
            http = FakeHttp()
            self.assertIsNone(self.extract(http, [url])['image_url'])
            self.assertFalse(any(value == url for value, _ in http.calls))

    def test_public_dns_only_all_answers_must_be_public(self):
        for addresses in (['127.0.0.1'], ['10.1.2.3'], ['::1'], ['169.254.169.254'], ['224.0.0.1'], ['8.8.8.8', '192.168.1.2']):
            with patch('src.news.safe_http.socket.getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', (value, 443)) for value in addresses]):
                with self.assertRaises(ValueError):
                    public_addresses('cafefcdn.com', 443)

    def test_redirect_to_internal_or_unapproved_host_never_followed(self):
        for destination in ('http://127.0.0.1/x', 'http://localhost/x', 'http://169.254.169.254/latest', 'https://evil.invalid/x'):
            client = SafeHttp(['cafefcdn.com'])
            with patch.object(client, 'can_fetch', return_value=True), patch.object(client, '_once', return_value=HttpResult(302, {'location': destination}, b'', self.image)) as call:
                with self.assertRaises(ValueError): client.fetch(self.image)
                self.assertEqual(call.call_count, 1)

    def test_redirect_allowed_host_resolving_private_ip_is_also_blocked(self):
        client = SafeHttp(['cafefcdn.com', 'image.vietstock.vn'])
        first = HttpResult(302, {'location': 'https://image.vietstock.vn/private.jpg'}, b'', self.image)
        original = client._once
        def once(url, method, limit, headers):
            if url == self.image: return first
            return original(url, method, limit, headers)
        with patch.object(client, 'can_fetch', return_value=True), patch.object(client, '_once', side_effect=once), \
                patch('src.news.safe_http.public_addresses', side_effect=ValueError('NON_PUBLIC_ADDRESS')):
            with self.assertRaisesRegex(ValueError, 'NON_PUBLIC_ADDRESS'): client.fetch(self.image)

    def test_robots_denied_or_unavailable_is_cached_and_blocks_article(self):
        for status, body in ((403, b''), (200, b'User-agent: *\nDisallow: /')):
            client = SafeHttp(['cafef.vn'])
            with patch.object(client, '_once', return_value=HttpResult(status, {'content-type': 'text/plain'}, body, 'https://cafef.vn/robots.txt')) as call:
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError, 'ROBOTS_DENIED'): client.fetch(self.article['url'])
                self.assertEqual(call.call_count, 1)

    def test_urls_encode_spaces_without_changing_signed_query(self):
        self.assertEqual(checked_url('https://cafefcdn.com/image 1.jpg?sig=a%2Fb&x=1', ['cafefcdn.com']),
                         'https://cafefcdn.com/image%201.jpg?sig=a%2Fb&x=1')

    def test_migration_preserves_legacy_article_and_creates_backup(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'news.sqlite'
            db = sqlite3.connect(path)
            db.execute('''CREATE TABLE articles(id TEXT PRIMARY KEY,url TEXT UNIQUE,title TEXT,summary TEXT,published_at TEXT,
                publisher TEXT,attribution TEXT,category TEXT,symbols TEXT,tags TEXT,relevance REAL,importance REAL,
                title_key TEXT,first_seen TEXT,last_seen TEXT)''')
            values = ('id', self.article['url'], 'original title', 'original excerpt', NOW.isoformat(), 'CafeF', 'CafeF',
                'market', '[]', '[]', 100, 70, 'original', NOW.isoformat(), NOW.isoformat())
            db.execute('INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', values)
            db.commit(); db.close()
            for _ in range(2):
                db = connect_store(path)
                row = tuple(db.execute('SELECT * FROM articles').fetchone())
                self.assertEqual(row[:15], values)
                self.assertIn('image_checked_at', {r[1] for r in db.execute('PRAGMA table_info(articles)')})
                db.close()
            self.assertTrue(path.with_name('news.before_images.sqlite').exists())

    def test_repeat_collection_keeps_one_article_valid_image_and_original_metadata(self):
        with TemporaryDirectory() as temp:
            db = connect_store(Path(temp) / 'news.sqlite')
            articles, _ = parse_feed(rss(), self.config['sources'][0], {'FPT'}, NOW)
            articles[0]['image_candidates'] = [self.image]
            save_articles(db, articles, 'feed', NOW.isoformat()); db.commit()
            report = enrich_images(db, self.config, NOW, FakeHttp())
            self.assertEqual(report['valid'], 1)
            save_articles(db, articles, 'feed', (NOW + timedelta(minutes=15)).isoformat()); db.commit()
            http = FakeHttp()
            self.assertEqual(enrich_images(db, self.config, NOW + timedelta(minutes=15), http)['checked'], 0)
            self.assertEqual(http.calls, [])
            self.assertEqual(db.execute('SELECT count(*) FROM articles').fetchone()[0], 1)
            row = dict(db.execute('SELECT * FROM articles').fetchone())
            self.assertEqual(row['image_url'], self.image)
            self.assertEqual(row['published_at'], articles[0]['published_at'])
            self.assertEqual(row['summary'], articles[0]['summary'])
            db.close()

    def test_failure_retry_interval_and_maximum_attempts(self):
        with TemporaryDirectory() as temp:
            db = connect_store(Path(temp) / 'news.sqlite')
            articles, _ = parse_feed(rss(), self.config['sources'][0], {'FPT'}, NOW)
            articles[0]['image_candidates'] = []
            save_articles(db, articles, 'feed', NOW.isoformat()); db.commit()
            for hour, count in ((0, 1), (1, 0), (6, 1), (12, 1), (18, 0)):
                report = enrich_images(db, self.config, NOW + timedelta(hours=hour), FakeHttp())
                self.assertEqual(report['checked'], count)
            self.assertEqual(db.execute('SELECT image_attempts FROM articles').fetchone()[0], 3)
            db.close()
