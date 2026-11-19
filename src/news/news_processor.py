from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
from html.parser import HTMLParser
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import xml.etree.ElementTree as ET
from .article_images import rss_image_candidates

VN = timezone(timedelta(hours=7))


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.suppressed = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.suppressed += 1

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.suppressed = max(0, self.suppressed - 1)

    def handle_data(self, data):
        if not self.suppressed:
            self.parts.append(data)


def plain(text):
    parser = PlainText()
    parser.feed(str(text or ''))
    return ' '.join(' '.join(parser.parts).split())


def fold(text):
    text = unicodedata.normalize('NFKD', text.lower().replace('đ', 'd'))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def canonical_url(url, domain):
    parsed = urlsplit(url.strip())
    host = (parsed.hostname or '').lower()
    if parsed.scheme not in ('http', 'https') or not (host == domain or host.endswith('.' + domain)):
        raise ValueError('UNAPPROVED_ARTICLE_URL')
    if parsed.username or parsed.password or parsed.port not in (None, 80, 443):
        raise ValueError('INVALID_ARTICLE_URL')
    query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
             if not k.lower().startswith('utm_') and k.lower() not in ('fbclid', 'gclid', 'zarsrc')]
    return urlunsplit(('https', host.removeprefix('www.'), parsed.path or '/', urlencode(sorted(query)), ''))


def published_time(text):
    try:
        result = parsedate_to_datetime(text)
    except (ValueError, TypeError, OverflowError):
        result = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('MISSING_PUBLICATION_TIMEZONE')
    return result.astimezone(timezone.utc)


AMBIGUOUS = {'CEO', 'CPI', 'GDP', 'USD', 'VND', 'ETF', 'IPO', 'ROS', 'EPS', 'ROE', 'ROA', 'HNX', 'HOSE', 'UPCOM'}
MARKET = ('chung khoan', 'co phieu', 'vn index', 'hnx index', 'upcom index', 'khoi ngoai', 'thi truong chung khoan')
MACRO = ('lai suat', 'lam phat', 'ngan hang nha nuoc', 'ty gia', 'gdp', 'chinh sach tien te', 'fed')
TOPICS = [
    ('Chính sách / quản lý', 95, ('chinh sach', 'nang hang', 'bien do', 'quy che', 'thanh tra', 'xu phat', 'huy niem yet', 'dinh chi giao dich')),
    ('Lãi suất / vĩ mô', 90, MACRO),
    ('Kết quả kinh doanh', 80, ('loi nhuan', 'ket qua kinh doanh', 'bao cao tai chinh', 'doanh thu')),
    ('Cổ tức / vốn', 75, ('co tuc', 'phat hanh', 'tang von', 'mua lai', 'sap nhap')),
    ('Thị trường chung', 70, ('vn index', 'khoi ngoai', 'thanh khoan', 'dong cua', 'phien giao dich')),
    ('Nhận định', 40, ('nhan dinh', 'phan tich ky thuat', 'khuyen nghi')),
]


def title_features(title, universe):
    text = fold(title)
    symbols = []
    for token in sorted(set(re.findall(r'(?<![A-Za-z0-9])[A-Z][A-Z0-9]{2,5}(?![A-Za-z0-9])', title))):
        if token not in universe:
            continue
        if token in AMBIGUOUS and not re.search(r'(?:co phieu|ma|ticker)\s+' + token.lower() + r'\b', text):
            continue
        symbols.append(token)
    tags = [name for name, _, terms in TOPICS if any(term in text for term in terms)]
    importance = max([score for _, score, terms in TOPICS if any(term in text for term in terms)], default=40)
    if any(term in text for term in ('vn index', 'hnx index', 'upcom index', 'khoi ngoai')):
        category = 'Thị trường'
    elif symbols or 'co phieu' in text or any(t in text for t in ('co tuc', 'loi nhuan', 'niem yet', 'doanh nghiep')):
        category = 'Cổ phiếu'
    elif any(term in text for term in MACRO):
        category = 'Vĩ mô'
    else:
        category = 'Thị trường'
    relevance = 100 if symbols or any(term in text for term in MARKET) else 70 if any(term in text for term in MACRO) else 45
    return symbols, category, tags, relevance, importance


def parse_feed(content, source, universe, now, excerpt_words=30):
    if b'<!DOCTYPE' in content.upper() or b'<!ENTITY' in content.upper():
        raise ValueError('UNSAFE_XML_DECLARATION')
    tree = ET.fromstring(content)
    if tree.tag not in ('rss', '{http://www.w3.org/2005/Atom}feed'):
        raise ValueError('NOT_AN_RSS_OR_ATOM_FEED')
    entries = tree.findall('./channel/item') or tree.findall('{http://www.w3.org/2005/Atom}entry')
    articles, issues = [], []
    ns = '{http://www.w3.org/2005/Atom}'
    for entry in entries:
        try:
            title = plain(entry.findtext('title') or entry.findtext(ns + 'title'))[:500]
            if not title:
                raise ValueError('MISSING_TITLE')
            link = entry.findtext('link')
            if not link:
                atom_link = next((e for e in entry.findall(ns + 'link') if e.get('rel', 'alternate') == 'alternate'), None)
                link = atom_link.get('href') if atom_link is not None else ''
            url = canonical_url(link or '', source['domain'])
            published = published_time(entry.findtext('pubDate') or entry.findtext(ns + 'published') or entry.findtext(ns + 'updated'))
            if published > now.astimezone(timezone.utc) + timedelta(minutes=5):
                raise ValueError('FUTURE_PUBLICATION_TIME')
            excerpt = plain(entry.findtext('description') or entry.findtext(ns + 'summary'))
            words = excerpt.split()
            excerpt = ' '.join(words[:excerpt_words]) + ('…' if len(words) > excerpt_words else '')
            symbols, category, tags, relevance, importance = title_features(title, universe)
            if relevance < 70:
                raise ValueError('LOW_RELEVANCE_TITLE')
            articles.append({'id': hashlib.sha256(url.encode()).hexdigest()[:24], 'url': url, 'title': title,
                'summary': excerpt, 'published_at': published.isoformat(), 'publisher': source['publisher'],
                'attribution': source['attribution'], 'category': category, 'symbols': symbols, 'tags': tags,
                'relevance': relevance, 'importance': importance, 'title_key': fold(title),
                'image_candidates': rss_image_candidates(entry, url)})
        except (ValueError, TypeError, OverflowError) as exc:
            issues.append(str(exc))
    return articles, issues
