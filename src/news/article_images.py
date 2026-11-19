"""Article-bound RSS/OG image discovery and bounded validation; never stores image bytes."""
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from io import BytesIO
import http.client
import json
import re
import time
from urllib.parse import urljoin, urlsplit
import warnings

from .safe_http import SafeHttp, checked_url


class ImageMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images, self.meta = [], {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'img' and attrs.get('src'):
            self.images.append(attrs['src'])
        if tag == 'meta':
            name = (attrs.get('property') or attrs.get('name') or '').lower()
            if name in ('og:image', 'og:image:secure_url', 'twitter:image', 'twitter:image:src'):
                self.meta.setdefault(name, []).append(attrs.get('content', ''))


def rss_image_candidates(entry, article_url):
    candidates = []
    for tag in ('{http://search.yahoo.com/mrss/}content', '{http://search.yahoo.com/mrss/}thumbnail', 'enclosure'):
        for node in entry.iter(tag):
            kind = node.get('type', '')
            if not kind or kind.startswith('image/'):
                candidates.append(node.get('url', ''))
    for tag in ('description', '{http://purl.org/rss/1.0/modules/content/}encoded', '{http://www.w3.org/2005/Atom}summary'):
        parser = ImageMetadata()
        parser.feed(entry.findtext(tag) or '')
        candidates.extend(parser.images)
    return list(dict.fromkeys(urljoin(article_url, value.strip()) for value in candidates if value.strip()))[:8]


def candidate_url(value, base, policy):
    url = checked_url(urljoin(base, value), policy['image_hosts'])
    # "avatar...jpg" in CafeF RSS is often the real article thumbnail, so do not reject that word alone.
    if re.search(r'(?:^|[/_.-])(logo|banner|tracking|pixel|no-image|default|author|profile)(?:[/_.-]|$)', urlsplit(url).path, re.I):
        raise ValueError('GENERIC_OR_TRACKING_IMAGE')
    return url


def validate_image(url, client, policy):
    from PIL import Image
    head = client.fetch(url, method='HEAD', limit=0)
    if head.status not in (200, 405, 501):
        raise ValueError(f'IMAGE_HTTP_{head.status}')
    if head.status == 200:
        mime = head.headers.get('content-type', '').split(';')[0].lower()
        if mime and mime not in ('image/jpeg', 'image/png', 'image/webp'):
            raise ValueError('IMAGE_CONTENT_TYPE')
        if int(head.headers.get('content-length') or 0) > policy['max_image_bytes']:
            raise ValueError('IMAGE_TOO_LARGE')
    result = client.fetch(head.url, limit=policy['max_image_bytes'], headers={'Accept': 'image/jpeg,image/png,image/webp'})
    if result.status != 200:
        raise ValueError(f'IMAGE_HTTP_{result.status}')
    mime = result.headers.get('content-type', '').split(';')[0].lower()
    formats = {'image/jpeg': 'JPEG', 'image/png': 'PNG', 'image/webp': 'WEBP'}
    if mime not in formats:
        raise ValueError('IMAGE_CONTENT_TYPE')
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(BytesIO(result.body)) as image:
            width, height = image.size
            # Some publisher CDNs label JPEG bytes as image/png. Both MIME and actual
            # decoded format must be supported; the actual file header is authoritative.
            if image.format not in formats.values():
                raise ValueError('IMAGE_UNSUPPORTED_FORMAT')
            if width < policy['min_width'] or height < policy['min_height']:
                raise ValueError('IMAGE_TOO_SMALL')
            if width * height > 20000000:
                raise ValueError('IMAGE_TOO_MANY_PIXELS')
            image.verify()
    return candidate_url(result.url, result.url, policy), width, height


def extract_article_image(article, candidates, client, policy, used_urls=()):
    """Return only the supplied article's RSS/OG image; never borrow from another article."""
    from PIL import Image
    errors = []
    seen = set()
    used_urls = set(used_urls)
    def attempt(values, source):
        for value in values[:8]:
            try:
                url = candidate_url(value, article['url'], policy)
                if url in seen:
                    continue
                seen.add(url)
                if url in used_urls:
                    raise ValueError('IMAGE_SHARED_WITH_OTHER_ARTICLE')
                final, width, height = validate_image(url, client, policy)
                if final in used_urls:
                    raise ValueError('IMAGE_SHARED_WITH_OTHER_ARTICLE')
                return {'image_url': final, 'image_source': source, 'image_status': 'VALID',
                    'image_width': width, 'image_height': height, 'image_error': None}
            except (OSError, ValueError, http.client.HTTPException, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
                errors.append(str(exc)[:140])
        return None
    found = attempt(candidates, 'RSS')
    if found:
        return found
    try:
        article_url = checked_url(article['url'], policy['article_hosts'])
        result = client.fetch(article_url, limit=policy['max_html_bytes'], headers={'Accept': 'text/html'})
        if result.status != 200:
            raise ValueError(f'ARTICLE_HTTP_{result.status}')
        if 'text/html' not in result.headers.get('content-type', '').lower():
            raise ValueError('ARTICLE_NOT_HTML')
        parser = ImageMetadata()
        parser.feed(result.body.decode('utf-8', errors='replace'))
        values = [urljoin(result.url, value) for name in ('og:image:secure_url', 'og:image', 'twitter:image', 'twitter:image:src') for value in parser.meta.get(name, [])]
        found = attempt(values, 'OPEN_GRAPH')
        if found:
            return found
        if not values:
            errors.append('NO_ARTICLE_IMAGE_METADATA')
    except (OSError, ValueError, http.client.HTTPException) as exc:
        errors.append(str(exc)[:140])
    return {'image_url': None, 'image_source': None, 'image_status': 'UNAVAILABLE',
        'image_width': None, 'image_height': None, 'image_error': '; '.join(errors[-4:]) or 'NO_VALID_IMAGE'}


def enrich_images(db, config, now=None, client=None):
    policy = config['images']
    now = now or datetime.now(timezone.utc)
    retry_before = (now - timedelta(hours=policy['retry_hours'])).isoformat()
    valid_before = (now - timedelta(hours=policy['valid_cache_hours'])).isoformat()
    client = client or SafeHttp(policy['article_hosts'] + policy['image_hosts'], timeout=policy['timeout_seconds'])
    rows = db.execute('''SELECT * FROM articles WHERE (image_status!='VALID' AND image_attempts<?
        AND (image_checked_at IS NULL OR image_checked_at<=?)) OR (image_status='VALID' AND image_checked_at<=?)
        ORDER BY published_at DESC,id LIMIT ?''',
        (policy['max_attempts'], retry_before, valid_before, policy['batch_size'])).fetchall()
    used = {row[0] for row in db.execute("SELECT image_url FROM articles WHERE image_status='VALID' AND image_url IS NOT NULL")}
    results, started = [], time.monotonic()
    for record in rows:
        if time.monotonic() - started >= policy['batch_seconds']:
            break
        row = dict(record)
        client.deadline = min(started + policy['batch_seconds'], time.monotonic() + policy['article_seconds'])
        if row['image_url']:
            used.discard(row['image_url'])
        result = extract_article_image(row, json.loads(row['image_candidates']), client, policy, used)
        db.execute('''UPDATE articles SET image_url=:image_url,image_source=:image_source,image_status=:image_status,
            image_checked_at=:checked,image_width=:image_width,image_height=:image_height,image_error=:image_error,
            image_attempts=CASE WHEN :image_status='VALID' THEN 0 ELSE image_attempts+1 END WHERE id=:id''', {**result, 'checked': now.isoformat(), 'id': row['id']})
        db.commit()
        if result['image_url']:
            used.add(result['image_url'])
        results.append({'id': row['id'], 'status': result['image_status'], 'source': result['image_source'], 'error': result['image_error']})
    return {'checked': len(results), 'valid': sum(row['status'] == 'VALID' for row in results), 'results': results}
