"""Read-only per-stock OHLCV and causal indicators for the local dashboard."""
from datetime import date, timedelta
from pathlib import Path
import re

import numpy as np
import pandas as pd
from src.eod_active import processed_dir
from src.eod_preview import current_preview, preview_audit

SOURCE = 'data/processed/market_ohlcv_full.csv'
PRICE_COLUMNS = ['open', 'high', 'low', 'close']
INDICATORS = ['ma20', 'ma50', 'ma200', 'bbUpper', 'bbMiddle', 'bbLower',
              'volumeMa20', 'rsi14', 'macd', 'macdSignal', 'macdHistogram', 'atr14']


def load_prices(root, as_of=None):
    if as_of:
        date.fromisoformat(as_of)
    data = pd.read_csv(processed_dir(root) / 'market_ohlcv_full.csv', dtype={'board': str, 'symbol': str})
    required = {'board', 'symbol', 'tradingDate', *PRICE_COLUMNS, 'volume'}
    if not required.issubset(data.columns):
        raise ValueError('OHLCV source schema is incomplete')
    data['tradingDate'] = pd.to_datetime(data.tradingDate, format='%Y-%m-%d', errors='raise')
    data = data[data.board.isin(['HOSE', 'HNX', 'UPCOM'])]
    if as_of:
        data = data[data.tradingDate.le(pd.Timestamp(as_of))]
    for col in PRICE_COLUMNS + ['volume']:
        data[col] = pd.to_numeric(data[col], errors='coerce')
    return data


def stock_catalog(root, as_of=None):
    data = load_prices(root, as_of)
    names = {}
    path = processed_dir(root) / 'stock_universe.csv'
    if path.exists():
        universe = pd.read_csv(path, dtype=str).fillna('')
        for row in universe.to_dict('records'):
            names[(row.get('board'), row.get('symbol'))] = row.get('symbolNameVi') or row.get('symbol')
    groups = data.groupby(['board', 'symbol']).tradingDate.agg(['min', 'max', 'nunique'])
    items = [{'board': board, 'symbol': symbol, 'name': names.get((board, symbol), symbol),
              'firstDate': r['min'].strftime('%Y-%m-%d'), 'lastDate': r['max'].strftime('%Y-%m-%d'),
              'sessions': int(r['nunique'])} for (board, symbol), r in groups.iterrows()]
    if current_preview(root):
        audit = preview_audit(root)
        if as_of: audit = audit[audit.tradingDate.le(as_of)]
        existing = {(r['board'], r['symbol']) for r in items}
        for (board, symbol), group in audit.groupby(['board', 'symbol']):
            if (board, symbol) not in existing:
                items.append({'board': board, 'symbol': symbol, 'name': names.get((board, symbol), symbol),
                    'firstDate': group.tradingDate.min(), 'lastDate': group.tradingDate.max(), 'sessions': 0})
    return {'items': sorted(items, key=lambda r: (r['symbol'], r['board'])), 'isPreview': bool(current_preview(root)),
            'source': SOURCE, 'latestDate': None if data.empty else data.tradingDate.max().strftime('%Y-%m-%d')}


def with_indicators(bars):
    """SMA-seeded EMA, Wilder RSI/ATR. Invalid/missing bars reset all warm-up windows."""
    result = []
    closes, volumes, gains, losses, ranges, macds = [], [], [], [], [], []
    emas, avg_gain, avg_loss, atr, signal = {}, None, None, None, None
    for bar in bars:
        row = {**bar, **{key: None for key in INDICATORS}}
        if not bar['valid']:
            closes, volumes, gains, losses, ranges, macds = [], [], [], [], [], []
            emas, avg_gain, avg_loss, atr, signal = {}, None, None, None, None
            result.append(row)
            continue
        previous = closes[-1] if closes else None
        close = bar['close']
        closes.append(close)
        volumes.append(bar['volume'])
        for period in (20, 50, 200):
            if len(closes) >= period:
                row['ma' + str(period)] = float(np.mean(closes[-period:]))
        if len(closes) >= 20:
            middle, deviation = row['ma20'], float(np.std(closes[-20:], ddof=0))
            row.update(bbMiddle=middle, bbUpper=middle + 2 * deviation, bbLower=middle - 2 * deviation,
                       volumeMa20=float(np.mean(volumes[-20:])))
        for period in (12, 26):
            if len(closes) == period:
                emas[period] = float(np.mean(closes))
            elif len(closes) > period:
                emas[period] += 2 / (period + 1) * (close - emas[period])
        if 26 in emas:
            macd = emas[12] - emas[26]
            macds.append(macd)
            if len(macds) == 9:
                signal = float(np.mean(macds))
            elif len(macds) > 9:
                signal += 2 / 10 * (macd - signal)
            row.update(macd=macd, macdSignal=signal,
                       macdHistogram=None if signal is None else macd - signal)
        if previous is not None:
            change = close - previous
            gain, loss = max(change, 0), max(-change, 0)
            gains.append(gain)
            losses.append(loss)
            if len(gains) == 14:
                avg_gain, avg_loss = float(np.mean(gains)), float(np.mean(losses))
            elif len(gains) > 14:
                avg_gain, avg_loss = (avg_gain * 13 + gain) / 14, (avg_loss * 13 + loss) / 14
            if avg_gain is not None:
                row['rsi14'] = (50.0 if avg_gain == avg_loss == 0 else 100.0 if avg_loss == 0
                                else 100 - 100 / (1 + avg_gain / avg_loss))
        tr = bar['high'] - bar['low'] if previous is None else max(
            bar['high'] - bar['low'], abs(bar['high'] - previous), abs(bar['low'] - previous))
        ranges.append(tr)
        if len(ranges) == 14:
            atr = float(np.mean(ranges))
        elif len(ranges) > 14:
            atr = (atr * 13 + tr) / 14
        row['atr14'] = atr
        result.append(row)
    return result


def weekly_bars(bars):
    weeks = {}
    for bar in bars:
        day = date.fromisoformat(bar['date'])
        monday = day - timedelta(days=day.weekday())
        weeks.setdefault(monday, []).append(bar)
    result = []
    first, last = date.fromisoformat(bars[0]['date']), date.fromisoformat(bars[-1]['date'])
    for monday, rows in weeks.items():
        valid = all(r['valid'] for r in rows)
        result.append({'date': rows[-1]['date'], 'weekStart': monday.isoformat(),
                       'partial': monday < first or monday + timedelta(days=4) > last,
                       'valid': valid, 'reason': None if valid else 'INCOMPLETE_WEEK_DATA',
                       'open': rows[0]['open'] if valid else None,
                       'high': max(r['high'] for r in rows) if valid else None,
                       'low': min(r['low'] for r in rows) if valid else None,
                       'close': rows[-1]['close'] if valid else None,
                       'volume': sum(r['volume'] for r in rows) if valid else None})
    return result


def stock_history(root, board, symbol, as_of=None, timeframe='1d'):
    if board not in ('HOSE', 'HNX', 'UPCOM') or not re.fullmatch(r'[A-Z][A-Z0-9]{1,9}', symbol):
        raise ValueError('Invalid board or symbol')
    if timeframe not in ('1d', '1w'):
        raise ValueError('Unsupported timeframe')
    data = load_prices(root, as_of)
    selected = data[data.board.eq(board) & data.symbol.eq(symbol)].sort_values('tradingDate')
    audit = preview_audit(root)
    pending_days = []
    if not audit.empty:
        audit = audit[audit.board.eq(board) & audit.symbol.eq(symbol)]
        if as_of: audit = audit[audit.tradingDate.le(as_of)]
        pending_days = audit.loc[~audit.result.eq('VALID'), 'tradingDate'].tolist()
    metadata = {'symbol': symbol, 'board': board, 'timeframe': timeframe, 'source': SOURCE,
                'priceUnit': 'VND', 'priceBasis': 'SSI_DAILY_OHLCV_ADJUSTMENT_UNVERIFIED',
                'priceBasisLabel': 'OHLCV ngày SSI · quy tắc điều chỉnh quyền chưa xác minh',
                'requestedAsOf': as_of, 'isPreview': bool(current_preview(root)),
                'unknownDates': pending_days, 'invalidCandles': 0, 'missingSessions': 0, 'duplicateCopies': 0,
                'indicatorConvention': 'SMA seed EMA; Wilder RSI14/ATR14; flat RSI=50; BB20 population SD ×2; warm-up stays null; gaps reset indicators.'}
    if selected.empty and not pending_days:
        return {'metadata': {**metadata, 'firstDate': None, 'lastDate': None, 'sessions': 0, 'bars': 0}, 'bars': []}
    indexed = {}
    for day, group in selected.groupby('tradingDate', sort=True):
        values = group[PRICE_COLUMNS + ['volume']]
        conflict = len(values.drop_duplicates()) > 1
        metadata['duplicateCopies'] += max(0, len(group) - 1)
        row = values.iloc[0]
        valid = (not conflict and np.isfinite(row.to_numpy(dtype=float)).all()
                 and all(row[k] > 0 for k in PRICE_COLUMNS) and row.volume >= 0
                 and row.low <= min(row.open, row.close) <= max(row.open, row.close) <= row.high)
        if not valid:
            metadata['invalidCandles'] += 1
        indexed[day] = {'date': day.strftime('%Y-%m-%d'), 'valid': bool(valid),
                        'reason': None if valid else 'CONFLICTING_DUPLICATE' if conflict else 'INVALID_OHLCV',
                        **{k: float(row[k]) if valid else None for k in PRICE_COLUMNS + ['volume']}}
    # Explicit gaps only inside this stock's observed lifespan; no pre-listing/back/forward price fills.
    calendar = set(data.loc[data.board.eq(board) & data.tradingDate.between(selected.tradingDate.min(), selected.tradingDate.max()), 'tradingDate'].unique())
    calendar.update(pd.Timestamp(day).to_datetime64() for day in pending_days)
    calendar = sorted(calendar)
    bars = []
    for raw_day in calendar:
        day = pd.Timestamp(raw_day)
        if day not in indexed:
            metadata['missingSessions'] += 1
            bars.append({'date': day.strftime('%Y-%m-%d'), 'valid': False, 'reason': 'UNKNOWN' if day.strftime('%Y-%m-%d') in pending_days else 'MISSING_SESSION',
                         **{k: None for k in PRICE_COLUMNS + ['volume']}})
        else:
            bars.append(indexed[day])
    daily_count = len(indexed)
    if timeframe == '1w':
        bars = weekly_bars(bars)
    computed = with_indicators(bars)
    metadata.update(firstDate=computed[0]['date'], lastDate=computed[-1]['date'], sessions=daily_count,
                    bars=len(computed), partialWeeks=sum(bool(r.get('partial')) for r in computed))
    return {'metadata': metadata, 'bars': computed}
