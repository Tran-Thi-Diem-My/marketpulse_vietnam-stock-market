"""Read-only diagnostics for phase 1B; no publication or eligibility overrides."""
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.eod_sync.core import KEYS, atomic_json, invalid_ohlcv


EMPTY = 'EMPTY_UNRESOLVED'


def missing_streaks(days, missing_days):
    """Consecutive expected sessions, never calendar days or compressed observations."""
    current = maximum = 0
    for day in days:
        current = current + 1 if day in missing_days else 0
        maximum = max(maximum, current)
    return maximum, current


def verified_historical_pairs(ohlcv, summary):
    """Recheck the existing pair gate on historical rows without rewriting them."""
    if ohlcv.duplicated(KEYS).any() or summary.duplicated(KEYS).any():
        raise ValueError('Ambiguous historical pair keys')
    joined = ohlcv.merge(summary[KEYS + ['close', 'totalMatch', 'totalMatchValue']],
                         on=KEYS, suffixes=('', '_summary'), validate='one_to_one')
    fields = ['close_summary', 'totalMatch', 'totalMatchValue']
    for field in fields:
        joined[field] = pd.to_numeric(joined[field], errors='coerce')
    good = ~invalid_ohlcv(joined)
    good &= np.isfinite(joined[fields]).all(axis=1)
    good &= joined.close_summary.gt(0) & joined.totalMatch.ge(0) & joined.totalMatchValue.ge(0)
    good &= np.isclose(joined.close, joined.close_summary, rtol=1e-9, atol=1e-8)
    good &= joined.volume.eq(joined.totalMatch)
    return joined.loc[good, KEYS].copy()


def coverage_profiles(stock_days):
    """Listed/masterdata denominator only; not a new indicator denominator."""
    rows = []
    scopes = [(b, g) for b, g in stock_days.groupby('board')] + [('ALL', stock_days)]
    for board, group in scopes:
        rows.append({'board': board, 'stock_days': len(group), 'symbols': group.symbol.nunique(),
                     'valid_stock_days': int(group.result.eq('VALID').sum()),
                     'empty_stock_days': int(group.result.eq(EMPTY).sum()),
                     'other_stock_days': int((~group.result.isin(['VALID', EMPTY])).sum()),
                     'empty_rate_pct': group.result.eq(EMPTY).mean() * 100})
    return pd.DataFrame(rows)


def build_profiles(audit, universe, catalog, old_catalog, historical_pairs, master):
    """Statistical groups overlap (C is a subset of A); none establishes a cause."""
    for frame in (audit, universe, master):
        if frame.duplicated(KEYS).any():
            raise ValueError('Duplicate stock-day input')
    if catalog.duplicated(['board', 'symbol']).any():
        raise ValueError('Duplicate current catalog identity')
    if len(audit) != len(universe) or len(audit.merge(universe[KEYS], on=KEYS, validate='one_to_one')) != len(universe):
        raise ValueError('Audit/universe key mismatch')
    days = sorted(audit.tradingDate.unique())
    old_symbols = set(old_catalog.symbol)
    old_boards = old_catalog.groupby('symbol').board.agg(lambda x: sorted(set(x))).to_dict()
    identities = catalog.set_index(['board', 'symbol']).to_dict('index')
    symbol_rows = []
    for (board, symbol), group in audit.groupby(['board', 'symbol']):
        group = group.sort_values('tradingDate')
        empty = group[group.result.eq(EMPTY)].tradingDate.tolist()
        if not empty:
            continue
        prior = historical_pairs[historical_pairs.symbol.eq(symbol) & historical_pairs.tradingDate.lt(days[0])]
        prior_board = prior[prior.board.eq(board)]
        item = identities.get((board, symbol), {})
        first = item.get('firstTradingDate')
        first = '' if pd.isna(first) else str(first)
        last = item.get('lastTradingDate')
        last = '' if pd.isna(last) else str(last)
        maximum, trailing = missing_streaks(days, set(empty))
        all_five = len(group) == len(days) and len(empty) == len(days)
        partial = 0 < len(empty) < len(group)
        changed = symbol not in old_symbols or (bool(old_boards.get(symbol)) and board not in old_boards[symbol])
        cohorts = []
        if all_five:
            cohorts.append('A_ALL_TARGET_SESSIONS_EMPTY')
        if partial:
            cohorts.append('B_INTERMITTENT_EMPTY')
        if all_five and len(prior):
            cohorts.append('C_HISTORY_PRESENT_ALL_TARGET_EMPTY')
        if changed:
            cohorts.append('D_UNIVERSE_CHANGE_REQUIRES_VERIFICATION')
        cohorts.append('E_CAUSE_UNVERIFIED')
        symbol_rows.append({'board': board, 'symbol': symbol,
            'expected_sessions_global': len(days), 'sessions_in_dated_universe': len(group),
            'empty_sessions': len(empty), 'missing_frequency_pct': len(empty) / len(group) * 100,
            'max_consecutive_missing_sessions': maximum, 'trailing_missing_sessions': trailing,
            'streak_scope': 'Target expected sessions only; left-censored, no assumption before window',
            'empty_dates': '|'.join(empty), 'valid_dates': '|'.join(group[group.result.eq('VALID')].tradingDate),
            'last_valid_historical_pair_any_board': prior.tradingDate.max() if len(prior) else '',
            'last_valid_historical_pair_same_board': prior_board.tradingDate.max() if len(prior_board) else '',
            'historical_valid_pairs': len(prior), 'group_A': all_five, 'group_B': partial,
            'group_C': all_five and bool(len(prior)), 'group_D': changed,
            'group_E': True, 'statistical_groups': '|'.join(cohorts),
            'catalog_stock_type': item.get('stockType', 'NOT_IN_CURRENT_CATALOG'),
            'catalog_first_trading_date': first, 'catalog_last_trading_date': last,
            'new_to_active_catalog': symbol not in old_symbols,
            'old_catalog_boards': '|'.join(old_boards.get(symbol, [])),
            'current_catalog_board': board if item else 'UNKNOWN',
            'listing_status_at_target': 'UNKNOWN_POINT_IN_TIME',
            'trading_status_at_target': 'UNKNOWN_NO_DAY_STATUS_FEED',
            'official_cause': 'UNVERIFIED', 'supplementary_official_status': 'NOT_VERIFIED'})
    profile = pd.DataFrame(symbol_rows)
    empty_days = audit[audit.result.eq(EMPTY)].copy()
    empty_days = empty_days.merge(profile, on=['board', 'symbol'], validate='many_to_one')
    master_keys = set(map(tuple, master[KEYS].itertuples(index=False, name=None)))
    histories = {key: sorted(group.tradingDate.tolist()) for key, group in
                 historical_pairs.groupby(['board', 'symbol'])}
    # Include real VALID recovery rows when reporting latest observed trade before a missing day.
    for key, group in audit[audit.result.eq('VALID')].groupby(['board', 'symbol']):
        histories[key] = sorted(set(histories.get(key, []) + group.tradingDate.tolist()))
    latest = []
    for row in empty_days.itertuples(index=False):
        prior = [day for day in histories.get((row.board, row.symbol), []) if day < row.tradingDate]
        latest.append(max(prior) if prior else '')
    empty_days['last_valid_pair_before_stock_day'] = latest
    empty_days['masterdata_available'] = [tuple(row) in master_keys for row in
                                         empty_days[KEYS].itertuples(index=False, name=None)]
    empty_days['ohlcv_availability'] = 'NATIVE_EMPTY_CONFIRMED_BY_CHECKPOINT_AUDIT'
    empty_days['summary_availability'] = 'NATIVE_EMPTY_CONFIRMED_BY_CHECKPOINT_AUDIT'
    empty_days['proposed_eligibility'] = 'UNKNOWN'
    empty_days['resolved_status'] = EMPTY
    by_session = []
    for day, group in audit.groupby('tradingDate'):
        frame = coverage_profiles(group)
        frame.insert(0, 'tradingDate', day)
        by_session.append(frame)
    return profile, empty_days, coverage_profiles(audit), pd.concat(by_session, ignore_index=True)


def sample_query_plan(profile, audit, old_catalog, max_symbols=15):
    """Deterministic stratified sample, fixed before fetching; not a prevalence estimate."""
    selections = {}
    for board in ('HOSE', 'HNX', 'UPCOM'):
        subset = profile[profile.board.eq(board)].sort_values('symbol')
        for label, mask in [('A_WITHOUT_HISTORY', subset.group_A & ~subset.group_C),
                            ('C_WITH_HISTORY', subset.group_C), ('B_INTERMITTENT', subset.group_B)]:
            chosen = subset[mask].head(1)
            if len(chosen):
                symbol = chosen.iloc[0].symbol
                selections.setdefault((board, symbol), []).append(label)
    new = audit[~audit.symbol.isin(set(old_catalog.symbol))][['board', 'symbol']].drop_duplicates()
    for row in new.sort_values(['board', 'symbol']).head(3).itertuples(index=False):
        selections.setdefault((row.board, row.symbol), []).append('D_NEW_TO_ACTIVE_CATALOG')
    for board, symbol in [('HOSE', 'FPT'), ('HNX', 'SHS'), ('UPCOM', 'BNW')]:
        if len(audit[audit.board.eq(board) & audit.symbol.eq(symbol)]):
            selections.setdefault((board, symbol), []).append('CONTROL_OR_BNW')
    if len(selections) > max_symbols:
        raise ValueError('Query sample exceeds explicit symbol budget')
    result = []
    for (board, symbol), groups in selections.items():
        group = audit[audit.board.eq(board) & audit.symbol.eq(symbol)].sort_values('tradingDate')
        missing = group[group.result.eq(EMPTY)].tradingDate.tolist()
        singles = sorted(set([missing[0], missing[-1]])) if missing else [group.tradingDate.max()]
        result.append({'board': board, 'symbol': symbol, 'groups': groups,
                       'single_days': singles, 'range_from': audit.tradingDate.min(),
                       'range_to': audit.tradingDate.max(), 'dates_in_universe': group.tradingDate.tolist()})
    return result


def query_dates(rows, symbol):
    if any(row.get('symbol') != symbol for row in rows):
        raise ValueError('Wrong symbol in probe response')
    return sorted({str(row['tradingDate']).replace('/', '-')[:10] for row in rows})


def net_breadth_missing_bounds(up, down, observed, unresolved):
    """Identification interval for directions only; never fabricated stock returns."""
    if min(up, down, observed, unresolved) < 0 or up + down > observed:
        raise ValueError('Invalid breadth counts')
    total = observed + unresolved
    if not total:
        return (None, None)
    return ((up - down - unresolved) / total * 100,
            (up - down + unresolved) / total * 100)


def audit_universe(universe, catalog, old_catalog, historical_pairs):
    known = set(catalog[catalog.stockType.eq('Stock')].symbol) | set(old_catalog.symbol)
    frame = universe.merge(catalog[['board', 'symbol', 'stockType', 'firstTradingDate', 'lastTradingDate']],
                           on=['board', 'symbol'], how='left', validate='many_to_one')
    old_symbols = set(old_catalog.symbol)
    old_board = old_catalog.groupby('symbol').board.agg(set).to_dict()
    issues = []
    for (board, symbol), group in frame.groupby(['board', 'symbol']):
        first = pd.to_datetime(group.firstTradingDate.iloc[0], errors='coerce')
        before_first = group[pd.to_datetime(group.tradingDate).lt(first)] if pd.notna(first) else group.iloc[:0]
        flags = []
        if symbol not in old_symbols:
            flags.append('NEW_TO_ACTIVE_CATALOG')
        if symbol in old_board and board not in old_board[symbol]:
            flags.append('BOARD_DIFFERS_FROM_ACTIVE_CATALOG')
        if len(before_first):
            flags.append('MASTERDATA_BEFORE_CATALOG_FIRST_TRADE_REQUIRES_VERIFICATION')
        if group.stockType.isna().all():
            flags.append('LEGACY_IDENTITY_ABSENT_CURRENT_CATALOG')
        if group.stockType.notna().any() and group.stockType.dropna().ne('Stock').any():
            flags.append('CURRENT_NONSTOCK_LEGACY_INCLUSION')
        if flags:
            issues.append({'board': board, 'symbol': symbol, 'flags': '|'.join(flags),
                           'target_dates': '|'.join(sorted(group.tradingDate)),
                           'catalog_first_trade': str(first.date()) if pd.notna(first) else '',
                           'action': 'Verify lifecycle dates; no automatic exclusion'})
    summary = {'dated_stock_days': len(universe), 'dated_symbols': universe.symbol.nunique(),
        'daily_counts': universe.groupby(['tradingDate', 'board']).size().rename('symbols').reset_index().to_dict('records'),
        'current_catalog_stock_symbols': catalog[catalog.stockType.eq('Stock')].symbol.nunique(),
        'universe_symbols_not_in_stock_or_legacy': sorted(set(universe.symbol) - known),
        'nonstock_rows_in_universe': int((frame.stockType.notna() & frame.stockType.ne('Stock')).sum()),
        'dated_universe_without_current_catalog': int(frame.stockType.isna().sum()),
        'symbols_with_first_trade_metadata': int(frame[['board','symbol','firstTradingDate']].drop_duplicates().firstTradingDate.notna().sum()),
        'symbols_with_last_trade_metadata': int(frame[['board','symbol','lastTradingDate']].drop_duplicates().lastTradingDate.notna().sum()),
        'historical_only_symbols_absent_current_catalog': sorted(set(historical_pairs.symbol) - set(catalog.symbol)),
        'new_symbols': sorted(set(universe.symbol) - old_symbols),
        'point_in_time_eligibility_proven': False,
        'construction': 'Same-date MasterData AND (current SSI Stock catalog OR legacy stock universe)',
        'limitations': ['Catalog observed later than target date; first/last fields often absent.',
                        'MasterData presence is reference-price availability, not trading permission.',
                        'Legacy/current type union cannot prove past delistings or suspended/restricted status.',
                        'No missing/empty response excludes a symbol.']}
    return summary, pd.DataFrame(issues, columns=['board','symbol','flags','target_dates','catalog_first_trade','action'])
