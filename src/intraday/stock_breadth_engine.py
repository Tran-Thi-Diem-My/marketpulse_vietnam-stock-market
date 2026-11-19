"""Incremental pilot A-D with an explicit universe; no EOD or index collector dependencies."""
from collections import Counter
from decimal import Decimal

from .stock_breadth_protocol import (SYMBOLS, STATES, VERSION, Trade, classify,
                                     references, timestamp, validate_symbols, scope_label, validate_dynamic_symbols)


class StockBreadthEngine:
    def __init__(self, day, reference_document, symbols=SYMBOLS, allow_dynamic=False):
        self.day = day
        self.allow_dynamic = allow_dynamic
        self.universe_revision = 0
        self.symbols = (validate_dynamic_symbols if allow_dynamic else validate_symbols)(symbols)
        self.reference_document = reference_document
        self.reference_at, self.reference_book, self.reference_errors = references(reference_document, day, self.symbols)
        self.references_active = False
        self.clock = None
        self.latest = {s: None for s in self.symbols}
        self.blocked = {s: None for s in self.symbols}
        self.states = {s: 'UNKNOWN' for s in self.symbols}
        self.counts = Counter({s: 0 for s in STATES})
        self.counts['UNKNOWN'] = len(self.symbols)
        self.seen = {}  # Local journal IDs only, never claimed to be source event IDs.
        self.outcomes = Counter()
        self.transitions = Counter()

    def _state(self, symbol):
        event = self.latest[symbol]
        return classify(event.price if event else None,
                        self.reference_book.get(symbol) if self.references_active else None,
                        bool(self.blocked[symbol]))

    def _update(self, symbol):
        before, after = self.states[symbol], self._state(symbol)
        if before != after:
            self.counts[before] -= 1
            self.counts[after] += 1
            self.transitions[before + '->' + after] += 1
            self.states[symbol] = after

    def advance(self, at):
        if self.clock is not None and at < self.clock:
            raise ValueError('engine_clock_regression')
        self.clock = at
        if not self.references_active and at >= self.reference_at:
            self.references_active = True
            for symbol in self.symbols:
                self._update(symbol)
        self.verify()

    def set_references(self, document):
        at, book, errors = references(document, self.day, self.symbols)
        if self.clock is not None and at < self.clock:
            raise ValueError('reference_update_arrived_before_engine_clock')
        self.advance(at)
        self.reference_document, self.reference_at = document, at
        self.reference_book, self.reference_errors = book, errors
        self.references_active = True
        for symbol in self.symbols:
            self._update(symbol)
        self.verify()

    def resize(self, symbols, at, revision):
        if not self.allow_dynamic:
            raise ValueError('Dynamic membership is not enabled for this engine')
        symbols = validate_dynamic_symbols(symbols)
        if type(revision) is not int or revision != self.universe_revision + 1:
            raise ValueError('Nonsequential universe revision')
        self.advance(at)
        self.latest = {s: self.latest.get(s) for s in symbols}
        self.blocked = {s: self.blocked.get(s) for s in symbols}
        self.symbols, self.universe_revision = symbols, revision
        _, self.reference_book, self.reference_errors = references(self.reference_document, self.day, symbols)
        self.states = {s: self._state(s) for s in symbols}
        self.counts = Counter({s: 0 for s in STATES})
        self.counts.update(self.states.values())
        self.verify()

    def apply(self, event):
        if event.symbol not in self.symbols or event.source_at.date().isoformat() != self.day:
            raise ValueError('wrong_engine_event_identity')
        fingerprint = event.fingerprint()
        if event.raw_id in self.seen:
            outcome = 'DUPLICATE_LOCAL' if self.seen[event.raw_id] == fingerprint else 'RAW_ID_CONFLICT'
            self.outcomes[outcome] += 1
            if outcome == 'RAW_ID_CONFLICT':
                self.blocked[event.symbol] = outcome
                self._update(event.symbol)
            self.verify()
            return outcome
        if self.clock is not None and event.received_at < self.clock:
            raise ValueError('receive_order_regression')
        self.advance(event.received_at)
        self.seen[event.raw_id] = fingerprint
        previous = self.latest[event.symbol]
        reference = self.reference_book.get(event.symbol) if self.references_active else None
        if reference and not Decimal(reference['floor']) <= event.price <= Decimal(reference['ceiling']):
            outcome = 'INVALID_PRICE_LIMITS'  # Preserve last valid observation; retain rejection evidence.
        elif previous and (event.source_at < previous.source_at or
                           (event.source_at == previous.source_at and event.volume < previous.volume)):
            outcome = 'LATE_IGNORED'
        elif previous and event.volume == previous.volume:
            if (event.source_at, event.price, event.quantity) == (previous.source_at, previous.price, previous.quantity):
                outcome = 'REDUNDANT_SOURCE_UPDATE'  # Retained, not asserted to be a duplicate source event.
            else:
                outcome = 'AMBIGUOUS_SAME_VOLUME'
                self.blocked[event.symbol] = outcome
        elif previous and event.volume < previous.volume:
            outcome = 'UNSUPPORTED_VOLUME_RESET'
            self.blocked[event.symbol] = outcome
        else:
            delta = event.volume - (previous.volume if previous else 0)
            outcome = 'APPLIED' if delta == event.quantity else 'APPLIED_WITH_VOLUME_GAP'
            self.latest[event.symbol] = event
        # Ambiguous corrections latch UNKNOWN until explicit operator reconciliation/new session.
        self._update(event.symbol)
        self.outcomes[outcome] += 1
        self.verify()
        return outcome

    def recompute(self):
        result = Counter({s: 0 for s in STATES})
        for symbol in self.symbols:
            result[self._state(symbol)] += 1
        return result

    def verify(self):
        if set(self.states) != set(self.symbols) or any(s not in STATES for s in self.states.values()):
            raise AssertionError('invalid_stock_states')
        if (any(self.counts[s] < 0 for s in STATES) or sum(self.counts.values()) != len(self.symbols)
                or self.counts != self.recompute() or Counter(self.states.values()) != +self.counts):
            raise AssertionError('breadth_invariant_or_recompute_failure')

    def snapshot(self, at):
        self.advance(at)
        counts = {'A': self.counts['ADVANCING'], 'D': self.counts['DECLINING'],
                  'U': self.counts['UNCHANGED'], 'UNKNOWN': self.counts['UNKNOWN']}
        stocks = {}
        for symbol in self.symbols:
            event = self.latest[symbol]
            ref = self.reference_book.get(symbol) if self.references_active else None
            stocks[symbol] = {'state': self.states[symbol], 'price_vnd': str(event.price) if event else None,
                              'ref_price_vnd': ref['refPrice'] if ref else None,
                              'source_at': event.source_at.isoformat() if event else None,
                              'received_at': event.received_at.isoformat() if event else None,
                              'raw_id': event.raw_id if event else None, 'raw_line': event.raw_line if event else None,
                              'age_seconds': (at - event.received_at).total_seconds() if event else None,
                              'reason': self.blocked[symbol] or ('NO_PRICE' if not event else
                                        'NO_REFERENCE' if not ref else 'OUTSIDE_REFERENCE_LIMITS'
                                        if self.states[symbol] == 'UNKNOWN' else None)}
        return {**({'universe_revision': self.universe_revision} if self.allow_dynamic else {}),
                'as_of': at.isoformat(), 'scope': scope_label(self.symbols), 'symbols': list(self.symbols),
                'clock': 'RECEIVE_TIME', 'N': len(self.symbols), **counts, 'net_breadth': counts['A'] - counts['D'],
                'invariant_pass': sum(counts.values()) == len(self.symbols), 'stocks': stocks}

    def dump(self):
        return {'version': VERSION, 'day': self.day, 'symbols': list(self.symbols), 'allow_dynamic': self.allow_dynamic,
                'universe_revision': self.universe_revision, 'reference_document': self.reference_document,
                'clock': self.clock.isoformat() if self.clock else None, 'references_active': self.references_active,
                'latest': {s: e.dump() if e else None for s, e in self.latest.items()}, 'blocked': self.blocked,
                'states': self.states, 'counts': dict(self.counts), 'seen': self.seen,
                'outcomes': dict(self.outcomes), 'transitions': dict(self.transitions)}

    @classmethod
    def restore(cls, data):
        if data['version'] != VERSION:
            raise ValueError('checkpoint_version_mismatch')
        engine = cls(data['day'], data['reference_document'], data.get('symbols', SYMBOLS), data.get('allow_dynamic', False))
        engine.universe_revision = data.get('universe_revision', 0)
        engine.clock = timestamp(data['clock']) if data['clock'] else None
        engine.references_active = data['references_active']
        if engine.references_active != bool(engine.clock and engine.clock >= engine.reference_at):
            raise ValueError('checkpoint_reference_time_mismatch')
        engine.latest = {s: Trade.load(e) if e else None for s, e in data['latest'].items()}
        engine.blocked, engine.states = dict(data['blocked']), dict(data['states'])
        engine.counts, engine.outcomes = Counter(data['counts']), Counter(data['outcomes'])
        engine.seen, engine.transitions = dict(data['seen']), Counter(data['transitions'])
        for s, event in engine.latest.items():
            if event and (event.symbol != s or event.received_at > engine.clock or
                          event.source_at.date().isoformat() != engine.day or event.raw_id not in engine.seen):
                raise ValueError('invalid_checkpoint_event')
        engine.verify()
        return engine
