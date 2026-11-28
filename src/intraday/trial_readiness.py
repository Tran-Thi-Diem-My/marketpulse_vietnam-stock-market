"""Offline preparation and conservative quality labels; never operates a collector."""
from collections import Counter
from decimal import Decimal

from .stock_breadth_protocol import stock_topics, timestamp, validate_symbols


def validate_staged_config(config, baseline, membership):
    symbols = validate_symbols(config['symbols'])
    if len(symbols) != 50 or not set(baseline['symbols']).issubset(symbols):
        raise ValueError('Exactly fifty including the twenty control stocks required')
    if (config['deployment_state'] != 'PREPARED_DISABLED' or config['activation_enabled'] is not False
            or config['data_dir'] != 'data/intraday/stock_trial_50'
            or config['control_data_dir'] != 'data/intraday/stock_trial_20'
            or config['topic_count'] != len(stock_topics(symbols))):
        raise ValueError('Staged deployment must remain disabled and isolated')
    if not set(symbols).issubset(membership['symbols']) or membership['constituent_count'] != 100:
        raise ValueError('All fifty must be in the captured VN100 source')
    return symbols


def validate_ssi_rows(symbols, securities, masterdata, day):
    """Reject duplicates, wrong board/type/day and invalid reference limits."""
    result = []
    for symbol in symbols:
        stocks = [r for r in securities if r.get('symbol') == symbol]
        refs = [r for r in masterdata if r.get('symbol') == symbol
                and str(r.get('tradingDate', '')).replace('/', '-') == day
                and (r.get('board') or r.get('exchange')) == 'HOSE']
        reasons = []
        if (len(stocks) != 1 or str(stocks[0].get('stockType', '')).lower() != 'stock'
                or (stocks[0].get('board') or stocks[0].get('exchange')) != 'HOSE'):
            reasons.append('SECURITY_IDENTITY')
        if len(refs) != 1:
            reasons.append('REFERENCE_IDENTITY_OR_DUPLICATE')
        else:
            try:
                values = [Decimal(str(refs[0][k])) for k in ('floor', 'refPrice', 'ceiling')]
                if (any(isinstance(refs[0][k], bool) for k in ('floor', 'refPrice', 'ceiling'))
                        or not all(v.is_finite() and v > 0 for v in values)
                        or not values[0] <= values[1] <= values[2]):
                    reasons.append('REFERENCE_LIMITS')
            except (KeyError, ArithmeticError, ValueError):
                reasons.append('REFERENCE_LIMITS')
        result.append({'symbol': symbol, 'status': 'FAIL' if reasons else 'PASS',
                       'reasons': reasons, 'security': stocks[0] if len(stocks) == 1 else None,
                       'reference': refs[0] if len(refs) == 1 else None})
    return result


def volume_observation(event, previous):
    """ATC is a diagnostic candidate, never an exemption from completeness checks."""
    if previous is None:
        return None  # Baseline volume predating subscription is not inferred as loss.
    delta = event.volume - previous.volume
    if delta == event.quantity:
        return None
    candidate = (event.source_at.strftime('%H:%M:%S') == '14:45:00'
                 and previous.source_at.strftime('%H:%M:%S') < '14:30:00'
                 and delta > event.quantity)
    return {'symbol': event.symbol, 'raw_line': event.raw_line, 'raw_id': event.raw_id,
            'source_at': event.source_at.isoformat(), 'received_at': event.received_at.isoformat(),
            'previous_volume': str(previous.volume), 'volume': str(event.volume),
            'quantity': str(event.quantity), 'delta_volume': str(delta),
            'unexplained_volume': str(delta - event.quantity),
            'category': 'ATC_BATCH_CANDIDATE' if candidate else 'VOLUME_DISCONTINUITY',
            'resolution': 'UNRESOLVED', 'blocks_expansion': True,
            'note': 'Time pattern is evidence for investigation, not confirmed SSI semantics.'}


def snapshot_checks(snapshot):
    counts = Counter(s['state'] for s in snapshot['stocks'].values())
    keys = {'A': 'ADVANCING', 'D': 'DECLINING', 'U': 'UNCHANGED', 'UNKNOWN': 'UNKNOWN'}
    at = timestamp(snapshot['as_of'])
    return (set(snapshot['symbols']) == set(snapshot['stocks'])
            and all(snapshot[k] == counts[v] for k, v in keys.items())
            and sum(snapshot[k] for k in keys) == snapshot['N'] == len(snapshot['symbols'])
            and snapshot['net_breadth'] == snapshot['A'] - snapshot['D']
            and all(not s['received_at'] or timestamp(s['received_at']) <= at
                    for s in snapshot['stocks'].values()))


def expansion_blockers(evidence, phase='PRE_ACTIVATION'):
    required = ('ssi_50_same_session', 'control_20_healthy',
                'coverage_complete', 'incremental_recompute_match', 'replay_restart_match',
                'volume_reconciled', 'disconnect_reconciled', 'independent_prices_match',
                'resources_acceptable', 'session_23_opening_checked')
    if phase == 'POST_CONNECT':
        required += ('exact_150_topics', 'trial_50_trade_coverage_complete')
    elif phase != 'PRE_ACTIVATION':
        raise ValueError('Unknown gate phase')
    return [key for key in required if evidence.get(key) is not True]
