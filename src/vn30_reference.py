"""Observed Vietstock VN30 basket, never a historical index membership series."""
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import re
from datetime import datetime

SOURCE_URL = 'https://banggia.vietstock.vn/bang-gia/vn30'


class BasketParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_board = False
        self.symbols = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'tbody':
            self.in_board = attrs.get('id') == 'price-board-body'
        if tag == 'tr' and self.in_board:
            symbol = attrs.get('data-symbol', '')
            if not re.fullmatch('[A-Z][A-Z0-9]{2}', symbol):
                raise ValueError('Invalid VN30 ticker')
            self.symbols.append(symbol)

    def handle_endtag(self, tag):
        if tag == 'tbody':
            self.in_board = False


def parse_basket(html):
    parser = BasketParser()
    parser.feed(html)
    if len(parser.symbols) != 30 or len(set(parser.symbols)) != 30:
        raise ValueError('Expected exactly 30 distinct VN30 constituents')
    return sorted(parser.symbols)


def load_vn30_reference(root):
    directory = Path(root) / 'data/reference/vn30'
    path = directory / 'snapshot.json'
    if not path.exists():
        return None
    try:
        snapshot = json.loads(path.read_text(encoding='utf-8'))
        if snapshot['sourceUrl'] != SOURCE_URL or snapshot['status'] != 'VERIFIED_PAGE_SNAPSHOT':
            return None
        if not re.fullmatch('[a-f0-9]{64}', snapshot['rawSha256']) or datetime.fromisoformat(snapshot['observedAt']).tzinfo is None:
            return None
        raw_path = directory / (snapshot['rawSha256'] + '.html')
        raw = raw_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != snapshot['rawSha256']:
            return None
        if parse_basket(raw.decode('utf-8')) != snapshot['symbols']:
            return None
        return snapshot
    except (OSError, ValueError, KeyError, TypeError):
        return None
