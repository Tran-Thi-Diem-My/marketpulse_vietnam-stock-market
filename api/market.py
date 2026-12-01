"""Vercel Python API; shares the same read-only financial functions as Express."""
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
import json
import logging
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.hosted_dataset import dataset_root


def read_json(root, name, default=None):
    file = root / name
    return json.loads(file.read_text(encoding='utf-8')) if file.exists() else default


def sync_status(root):
    saved = read_json(root, 'data/eod_sync/status.json', {})
    pointer = read_json(root, 'data/eod_sync/active.json', {})
    provisional = read_json(root, 'data/eod_sync/provisional_active.json', {})
    calendar = read_json(root, 'configs/hose_collection_calendar.json', {})
    now = datetime.now(timezone(timedelta(hours=7)))
    cutoff = (now.date() - timedelta(days=int(now.strftime('%H:%M') < '15:05'))).isoformat()
    bounded = calendar.get('valid_from', '9999') <= cutoff <= calendar.get('valid_through', '')
    dates = [d for d in calendar.get('trading_dates', []) if d <= cutoff and d not in calendar.get('closed_dates', [])]
    expected = max(dates, default=None) if bounded else None
    synced = pointer.get('latest_synced_trading_date')
    stale = not expected or not synced or synced < expected
    return {**saved, 'status': 'STALE' if stale and saved.get('status') == 'UP_TO_DATE' else saved.get('status', 'STALE'),
            'latest_expected_trading_date': expected, 'latest_synced_trading_date': synced,
            'latest_available_trading_date': saved.get('latest_available_trading_date') or provisional.get('latest_provisional_trading_date'),
            'latest_provisional_trading_date': provisional.get('latest_provisional_trading_date'),
            'provisional_sessions': provisional.get('provisional_sessions', []),
            'calendar_health': 'BOUNDED_CALENDAR' if bounded else 'COVERAGE_UNKNOWN',
            'api_health': saved.get('api_health', 'NOT_CHECKED'), 'stale': bool(stale),
            'coverage': saved.get('coverage', []), 'checked_at': now.isoformat(),
            'cloud_connected': True, 'cloud_hosting_note': 'Vercel API · Supabase dataset; lịch thu thập chạy độc lập.'}


def dispatch(path, query, root):
    from src.react_dashboard_data import eod_payload, intraday_payload, provisional_payload
    from src.eod_preview import preview_source
    default_board = 'ALL' if path in ('stocks', 'sectors', 'regime/explain') else 'HOSE'
    if path == 'stocks':
        exchange = query.get('exchange', '').upper()
        if exchange in ('HSX', 'HOSE', 'HNX', 'UPCOM'):
            default_board = 'HOSE' if exchange == 'HSX' else exchange
    board = query.get('board', default_board)
    selected = query.get('date') or None
    if board not in ('HOSE', 'HNX', 'UPCOM', 'ALL'):
        raise ValueError('Sàn không hợp lệ.')
    if selected:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', selected):
            raise ValueError('Ngày không hợp lệ.')
        date.fromisoformat(selected)
    source = {'connected': True, 'mode': 'local_repository', 'sourceLabel': 'SSI · dữ liệu công bố trên Supabase',
              'lastFetchedAt': datetime.now(timezone.utc).isoformat(), 'errorMessage': None}
    if path == 'sync-status':
        return sync_status(root)
    if path == 'intraday':
        return {'status': 'available', 'data': intraday_payload(root, selected)}
    if path == 'news':
        from src.news.storage import news_snapshot
        news = news_snapshot(root, selected)
        items = news['items']
        if query.get('category') and query['category'] != 'Tất cả':
            items = [item for item in items if item['category'] == query['category']]
        if query.get('symbol'):
            items = [item for item in items if query['symbol'].upper() in item['symbols']]
        return {'status': 'available' if items else 'unavailable', 'data': items,
                'metadata': {**news['metadata'], 'autoCollectEnabled': False}, 'source': source}
    if path in ('technical/catalog', 'technical/history'):
        from src.stock_technical import stock_catalog, stock_history
        symbol, timeframe, dataset = query.get('symbol', 'FPT'), query.get('timeframe', '1d'), query.get('dataset', 'confirmed')
        if board == 'ALL' or not re.fullmatch(r'[A-Z][A-Z0-9]{1,9}', symbol) or timeframe not in ('1d', '1w') or dataset not in ('confirmed', 'preview'):
            raise ValueError('Mã, sàn hoặc khung thời gian không hợp lệ.')
        with preview_source(root, dataset == 'preview', selected):
            data = stock_catalog(root, selected) if path.endswith('catalog') else stock_history(root, board, symbol, selected, timeframe)
        return {'status': 'available', 'data': data}
    if path in ('regime/explain', 'regime/cases'):
        from src.regime_explainability import explain_payload
        from src.regime_case_studies import build_case_studies
        data = build_case_studies(root) if path.endswith('cases') else explain_payload(root, query.get('board', 'ALL'), selected)
        return {'status': 'available', 'data': data}
    if path == 'provisional':
        return {'status': 'available', 'data': provisional_payload(root, board, selected), 'source': source}
    if path not in ('overview', 'preview', 'stocks', 'sectors', 'health'):
        return None
    with preview_source(root, path == 'preview', selected):
        payload = eod_payload(root, board, selected)
    if path == 'health':
        return {'ok': True, 'hasData': bool(payload), 'source': source}
    if path == 'stocks':
        items = payload['stocks']
        exchange = query.get('exchange', '').upper()
        if exchange and exchange != 'ALL':
            items = [item for item in items if item['exchange'] == ('HSX' if exchange == 'HOSE' else exchange)]
        search = query.get('q', '').lower().strip()
        if search:
            items = [item for item in items if any(search in item.get(field, '').lower() for field in ('symbol', 'companyName', 'sector'))]
        payload = items
    elif path == 'sectors':
        payload = {'sectors': payload['sectors'], 'heatmap': payload['heatmap']}
    return {'status': 'available', 'data': payload, 'source': source}


class handler(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            url = urlsplit(self.path)
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            path = query.pop('route', None) or url.path.removeprefix('/api/market/').strip('/')
            result = dispatch(path, query, dataset_root())
            self.respond(404 if result is None else 200, result or {'status': 'error', 'message': 'API không tồn tại.'})
        except ValueError:
            self.respond(400, {'status': 'error', 'data': None, 'message': 'Tham số không hợp lệ hoặc chưa có dữ liệu cho lựa chọn này.'})
        except Exception:
            logging.exception('Dashboard API failed')
            self.respond(503, {'status': 'error', 'data': None, 'message': 'Không đọc được dữ liệu đã công bố trên Supabase.'})

    def do_POST(self):
        self.respond(405, {'status': 'error', 'message': 'Bản công khai chỉ cho phép đọc; công bố dữ liệu qua pipeline.'})

    do_DELETE = do_POST
    do_PUT = do_POST
