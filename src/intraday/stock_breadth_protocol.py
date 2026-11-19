"""Strict SSI stock trade mapping; default five stocks or an explicit 20..50-stock pilot."""
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

from .protocol import VN

SYMBOLS = ('FPT', 'HPG', 'SSI', 'TCB', 'VNM')
STATES = ('ADVANCING', 'DECLINING', 'UNCHANGED', 'UNKNOWN')
VERSION = 1


def validate_symbols(symbols):
    values = tuple(symbols)
    if (values != SYMBOLS and not 20 <= len(values) <= 50) or len(values) != len(set(values)):
        raise ValueError('Expected original five or 20..50 unique symbols')
    if any(not isinstance(s, str) or not re.fullmatch(r'[A-Z][A-Z0-9]{1,9}', s) for s in values):
        raise ValueError('Invalid or wildcard stock symbol')
    return values


def scope_label(symbols):
    return 'FIVE_STOCK_PILOT_ONLY' if tuple(symbols) == SYMBOLS else f'PILOT_{len(symbols)}_STOCKS_ONLY'


def validate_dynamic_symbols(symbols):
    if not isinstance(symbols, (list, tuple)) or not 1 <= len(symbols) <= 50:
        raise ValueError('Dynamic universe requires 1..50 explicit stock symbols')
    if any(not isinstance(s, str) or not re.fullmatch(r'[A-Z][A-Z0-9]{1,9}', s) for s in symbols):
        raise ValueError('Invalid or wildcard stock symbol')
    if len(set(symbols)) != len(symbols):
        raise ValueError('Duplicate stock symbols')
    return tuple(symbols)


def stock_topics(symbols):
    return tuple(f'{kind}.{s}' + ('@tick' if kind != 'market' else '')
                 for kind in ('trade', 'market', 'quote') for s in symbols)


class InvalidTrade(ValueError):
    pass


def decimal_value(value, name, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise InvalidTrade('invalid_' + name)
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError):
        raise InvalidTrade('invalid_' + name) from None
    if not result.is_finite() or result <= 0 or (integer and result != result.to_integral_value()):
        raise InvalidTrade('invalid_' + name)
    return result


def timestamp(value, *, source=False):
    if not isinstance(value, str) or ('T' not in value and ' ' not in value):
        raise InvalidTrade('invalid_timestamp')
    try:
        stamp = datetime.fromisoformat(value.replace('/', '-'))
    except ValueError:
        raise InvalidTrade('invalid_timestamp') from None
    if stamp.tzinfo is None:
        if not source:
            raise InvalidTrade('receive_timezone_required')
        stamp = stamp.replace(tzinfo=VN)
    return stamp.astimezone(VN)


@dataclass(frozen=True)
class Trade:
    symbol: str
    price: Decimal
    quantity: Decimal
    volume: Decimal
    source_at: datetime
    received_at: datetime
    raw_id: str
    raw_line: int

    def dump(self):
        result = asdict(self)
        for key in ('price', 'quantity', 'volume'):
            result[key] = str(result[key])
        for key in ('source_at', 'received_at'):
            result[key] = result[key].isoformat()
        return result

    @classmethod
    def load(cls, data):
        values = dict(data)
        for key in ('price', 'quantity', 'volume'):
            values[key] = decimal_value(values[key], key)
        for key in ('source_at', 'received_at'):
            values[key] = timestamp(values[key])
        return cls(**values)

    def fingerprint(self):
        values = self.dump()
        values.pop('raw_line')  # Line numbers may change when a local record is replayed.
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def parse_trade(envelope, day, raw_line=0, symbols=SYMBOLS):
    if not isinstance(envelope, dict):
        raise InvalidTrade('envelope_not_object')
    if envelope.get('direction') == 'SENT':
        return None
    if envelope.get('direction') != 'RECEIVED':
        raise InvalidTrade('invalid_direction')
    frame = envelope.get('frame')
    if not isinstance(frame, dict):
        raise InvalidTrade('frame_not_object')
    if frame.get('invalid_json'):
        raise InvalidTrade('invalid_frame_json')
    topic = frame.get('topic', '')
    if not isinstance(topic, str):
        raise InvalidTrade('invalid_topic')
    if not topic.startswith('trade.'):
        return None  # Quotes, market, control and index data never supply a stock last price.
    base, _, interval = topic.partition('@')
    symbol = base.removeprefix('trade.')
    if symbol not in symbols:
        return None
    if interval not in ('', 'tick'):
        raise InvalidTrade('unexpected_trade_interval')
    payload = frame.get('data')
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            raise InvalidTrade('invalid_nested_json') from None
    if not isinstance(payload, dict) or payload.get('s') != symbol:
        raise InvalidTrade('symbol_mismatch')
    received = timestamp(envelope.get('received_at'))
    source = timestamp(payload.get('t'), source=True)
    if source.date().isoformat() != day or received.date().isoformat() != day:
        raise InvalidTrade('wrong_session_date')
    if source > received:
        raise InvalidTrade('future_source_timestamp')
    raw_id = envelope.get('raw_id')
    if not isinstance(raw_id, str) or not raw_id:
        raise InvalidTrade('missing_raw_id')
    price = decimal_value(payload.get('p'), 'price')
    quantity = decimal_value(payload.get('q'), 'quantity', integer=True)
    volume = decimal_value(payload.get('v'), 'volume', integer=True)
    if volume < quantity:
        raise InvalidTrade('volume_less_than_quantity')
    return Trade(symbol, price, quantity, volume, source, received, raw_id, raw_line)


def references(document, day, symbols=SYMBOLS):
    """Validate references and preserve when they became available, without early injection."""
    if document.get('session_date') != day or document.get('source') != 'SSI_REST_MASTERDATA':
        raise InvalidTrade('wrong_reference_session_or_source')
    available_at = timestamp(document.get('received_at'))
    if available_at.date().isoformat() != day:
        raise InvalidTrade('wrong_reference_receive_date')
    result, errors = {}, {}
    for symbol in symbols:
        try:
            row = document.get('data', {}).get(symbol, {})
            if (row.get('symbol') != symbol or (row.get('board') or row.get('exchange')) != 'HOSE'
                    or str(row.get('tradingDate')).replace('/', '-') != day):
                raise InvalidTrade('missing_or_wrong_reference_identity')
            ref, floor, ceiling = (decimal_value(row.get(k), k) for k in ('refPrice', 'floor', 'ceiling'))
            if not floor <= ref <= ceiling:
                raise InvalidTrade('invalid_reference_limits')
            result[symbol] = {'refPrice': str(ref), 'floor': str(floor), 'ceiling': str(ceiling)}
        except InvalidTrade as exc:
            errors[symbol] = str(exc)
    return available_at, result, errors


def classify(price, reference, blocked=False):
    if price is None or reference is None or blocked:
        return 'UNKNOWN'
    if not Decimal(reference['floor']) <= price <= Decimal(reference['ceiling']):
        return 'UNKNOWN'
    ref = Decimal(reference['refPrice'])
    return 'ADVANCING' if price > ref else 'DECLINING' if price < ref else 'UNCHANGED'
