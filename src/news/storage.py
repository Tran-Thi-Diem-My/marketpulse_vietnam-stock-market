from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import sqlite3

from .news_processor import VN
from .news_ranker import rank_articles


def connect_store(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.executescript('''
      PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS articles (
        id TEXT PRIMARY KEY, url TEXT UNIQUE NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL,
        published_at TEXT NOT NULL, publisher TEXT NOT NULL, attribution TEXT NOT NULL,
        category TEXT NOT NULL, symbols TEXT NOT NULL, tags TEXT NOT NULL,
        relevance REAL NOT NULL, importance REAL NOT NULL, title_key TEXT NOT NULL,
        first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS news_publication ON articles(published_at);
      CREATE TABLE IF NOT EXISTS feed_membership (article_id TEXT, feed_id TEXT, PRIMARY KEY(article_id,feed_id));
      CREATE TABLE IF NOT EXISTS feed_state (id TEXT PRIMARY KEY, etag TEXT, modified TEXT,
        last_success TEXT, last_attempt TEXT, status TEXT, error TEXT);
    ''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(articles)')}
    if 'image_url' not in columns and db.execute('SELECT count(*) FROM articles').fetchone()[0]:
        backup_path = path.with_name(path.stem + '.before_images.sqlite')
        if not backup_path.exists():
            backup = sqlite3.connect(backup_path)
            try:
                db.backup(backup)
            finally:
                backup.close()
    db.execute('BEGIN IMMEDIATE')
    try:
        columns = {row[1] for row in db.execute('PRAGMA table_info(articles)')}
        additions = {'image_url': 'TEXT', 'image_source': 'TEXT', 'image_status': "TEXT NOT NULL DEFAULT 'NOT_CHECKED'",
            'image_checked_at': 'TEXT', 'image_candidates': "TEXT NOT NULL DEFAULT '[]'", 'image_attempts': 'INTEGER NOT NULL DEFAULT 0',
            'image_width': 'INTEGER', 'image_height': 'INTEGER', 'image_error': 'TEXT'}
        for name, definition in additions.items():
            if name not in columns:
                db.execute(f'ALTER TABLE articles ADD COLUMN {name} {definition}')
        db.commit()
    except Exception:
        db.rollback()
        raise
    return db


def save_articles(db, articles, feed_id, fetched_at):
    for row in articles:
        values = {**row, 'symbols': json.dumps(row['symbols']), 'tags': json.dumps(row['tags']), 'fetched_at': fetched_at,
                  'image_candidates': json.dumps(row.get('image_candidates', []))}
        # Original publication time and first_seen never get refreshed to fake recency.
        db.execute('''INSERT INTO articles (id,url,title,summary,published_at,publisher,attribution,category,symbols,tags,
            relevance,importance,title_key,first_seen,last_seen,image_candidates) VALUES (:id,:url,:title,:summary,:published_at,:publisher,:attribution,
            :category,:symbols,:tags,:relevance,:importance,:title_key,:fetched_at,:fetched_at,:image_candidates)
          ON CONFLICT(id) DO UPDATE SET title=excluded.title,summary=excluded.summary,
            category=excluded.category,symbols=excluded.symbols,tags=excluded.tags,
            relevance=excluded.relevance,importance=excluded.importance,title_key=excluded.title_key,last_seen=excluded.last_seen,
            image_candidates=CASE WHEN excluded.image_candidates!='[]' THEN excluded.image_candidates ELSE articles.image_candidates END''', values)
        db.execute('INSERT OR IGNORE INTO feed_membership VALUES (?,?)', (row['id'], feed_id))


def news_snapshot(root, day=None, now=None):
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    selected_day = datetime.strptime(day, '%Y-%m-%d').date() if day else now.astimezone(VN).date()
    config = json.loads((root / 'configs/market_news.json').read_text(encoding='utf-8'))
    report_path = root / 'data/news/reports/latest.json'
    try:
        report = json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else None
    except (OSError, ValueError):
        report = None
    items, dates = [], []
    path = root / 'data/news/market_news.sqlite'
    if path.exists():
        db = sqlite3.connect(f'file:{path.resolve().as_posix()}?mode=ro', uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            start = datetime.combine(selected_day, time(), VN).astimezone(timezone.utc)
            end = start + timedelta(days=1)
            rows = db.execute('SELECT * FROM articles WHERE published_at>=? AND published_at<? AND published_at<=? ORDER BY published_at DESC,id',
                (start.isoformat(), end.isoformat(), now.astimezone(timezone.utc).isoformat())).fetchall()
            # Keep all raw records in SQLite; presentation also collapses exact same-publisher titles on this day.
            seen = set()
            for record in rows:
                row = dict(record)
                key = (row['publisher'], row['title_key'])
                if key in seen:
                    continue
                seen.add(key)
                row['symbols'], row['tags'] = json.loads(row['symbols']), json.loads(row['tags'])
                items.append(row)
            dates = [row[0] for row in db.execute("SELECT DISTINCT date(published_at,'+7 hours') FROM articles ORDER BY 1 DESC")]
        finally:
            db.close()
    ranked = rank_articles(items, now, config)
    for row in ranked:
        published = datetime.fromisoformat(row['published_at']).astimezone(VN)
        row.update(date=published.isoformat(), source=row['publisher'], publishedAt=published.isoformat())
        row.update(imageUrl=row.get('image_url') if row.get('image_status') == 'VALID' else None,
            imageStatus=row.get('image_status', 'NOT_CHECKED'), imageSource=row.get('image_source'),
            imageCheckedAt=row.get('image_checked_at'), imageWidth=row.get('image_width'), imageHeight=row.get('image_height'))
        for key in list(row):
            if key.startswith('image_'):
                row.pop(key)
        for key in ('published_at', 'relevance', 'importance', 'title_key', 'first_seen', 'last_seen', 'publisher'):
            row.pop(key, None)
    return {'items': ranked, 'metadata': {'newsDate': str(selected_day), 'timezone': 'UTC+07:00',
        'availableDates': dates, 'lastCollectedAt': report.get('finishedAt') if report else None,
        'collectionStatus': report.get('status', 'NOT_COLLECTED') if report else 'NOT_COLLECTED',
        'sources': report.get('sources', []) if report else [], 'intervalSeconds': config['interval_seconds'],
        'rankingVersion': config['ranking_version'], 'weights': config['weights'],
        'rankingNote': 'Điểm quy tắc thử nghiệm, không phải tác động giá hoặc xác suất. C=0 khi chưa xác minh nguồn độc lập.',
        'timeNote': 'Tin theo ngày xuất bản UTC+7; không gắn tin hiện tại làm nguyên nhân của Market Regime EOD.',
        'scoreAsOf': now.astimezone(VN).isoformat(), 'articleCount': len(ranked)}}
