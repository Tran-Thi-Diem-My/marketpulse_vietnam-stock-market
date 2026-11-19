"""Bounded image enrichment after RSS persistence, also usable independently."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.news.article_images import enrich_images
from src.news.news_processor import parse_feed
from src.news.storage import connect_store
from src.intraday.operations import CollectorLock
from src.intraday.storage import atomic_json


def run(root=ROOT, backfill=False):
    root = Path(root)
    config = json.loads((root / 'configs/market_news.json').read_text(encoding='utf-8'))
    now = datetime.now(timezone.utc)
    with CollectorLock(root / 'data/news/.images.lock'):
        db = connect_store(root / 'data/news/market_news.sqlite')
        try:
            if backfill:
                with (root / 'data/processed/stock_universe.csv').open(encoding='utf-8-sig', newline='') as handle:
                    symbols = {r['symbol'] for r in csv.DictReader(handle)}
                for source in config['sources']:
                    for path in sorted((root / 'data/news/raw' / source['id']).glob('*.xml'), key=lambda p: p.stat().st_mtime):
                        rows, _ = parse_feed(path.read_bytes(), source, symbols, now, config['excerpt_words'])
                        for row in rows:
                            if row['image_candidates']:
                                db.execute('UPDATE articles SET image_candidates=? WHERE id=? AND image_candidates=\'[]\'',
                                    (json.dumps(row['image_candidates']), row['id']))
                db.commit()
            report = enrich_images(db, config, now)
            report.update(finishedAt=datetime.now(timezone.utc).isoformat(),
                totals=dict(Counter(row[0] for row in db.execute('SELECT image_status FROM articles'))))
            atomic_json(root / 'data/news/reports/images_latest.json', report)
            atomic_json(root / 'data/news/reports' / f'images_{now:%Y%m%dT%H%M%S%fZ}.json', report)
            return report
        finally:
            db.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backfill-rss', action='store_true', help='Read stored raw RSS only; do not alter article metadata.')
    args = parser.parse_args()
    try:
        print(json.dumps(run(backfill=args.backfill_rss), ensure_ascii=False))
    except RuntimeError as exc:
        if 'Another VNINDEX collector' in str(exc):
            print(json.dumps({'status': 'SKIPPED_ALREADY_RUNNING', 'scope': 'NEWS_IMAGES_ONLY'}))
        else:
            raise
