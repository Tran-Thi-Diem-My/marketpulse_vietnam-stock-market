"""Layer 2: literature-informed project rules, not a fitted predictive model."""
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

KEYS = ["board", "tradingDate"]
REGIMES = ("NARROW_RALLY", "BROAD_RALLY", "BROAD_SELL_OFF", "CHOPPY", "QUIET")


@dataclass(frozen=True)
class RegimeConfig:
    history_window: int = 20
    min_history: int = 20
    low_quantile: float = 0.25
    high_quantile: float = 0.75
    min_coverage_pct: float = 95.0
    min_valid_stocks: int = 2
    neutral_breadth_pct: float = 5.0
    neutral_ew_return_pct: float = 0.1
    neutral_median_return_pct: float = 0.1
    low_liquidity_ratio: float = 0.8
    min_sign_changes_5: int = 2

    def __post_init__(self):
        if not 1 <= self.min_history <= self.history_window:
            raise ValueError("Require 1 <= min_history <= history_window")
        if not 0 <= self.low_quantile < self.high_quantile <= 1:
            raise ValueError("Invalid quantiles")
        if not 0 <= self.min_coverage_pct <= 100 or self.min_valid_stocks < 2:
            raise ValueError("Invalid quality limits")
        if any(v < 0 or not np.isfinite(v) for v in (
            self.neutral_breadth_pct, self.neutral_ew_return_pct,
            self.neutral_median_return_pct, self.low_liquidity_ratio)):
            raise ValueError("Neutral/liquidity limits must be finite and nonnegative")
        if not 1 <= self.min_sign_changes_5 <= 4:
            raise ValueError("Five observations contain at most four sign changes")


def normalize(frame):
    frame = frame.copy()
    frame["board"] = frame.board.astype("string").str.strip().str.upper()
    frame["tradingDate"] = pd.to_datetime(frame.tradingDate, errors="raise").dt.normalize()
    if frame[KEYS].isna().any().any() or frame.board.eq("").any():
        raise ValueError("Missing board/date")
    return frame


def unique(frame, label):
    if frame.duplicated(KEYS).any():
        raise ValueError(f"Duplicate board/date: {label}")


def prepare_regime_features(indicators, stock_data, index_returns=None, config=None):
    """Compute supporting features and lagged, per-board historical thresholds.

    liquidity MA20 excludes today. Five-session sign changes compare four
    adjacent pairs; a zero does not count as a sign reversal or bridge a gap.
    ALL retains three-board indicators and uses same-session VNINDEX from HOSE
    as a reference benchmark, not as a composite index of the three boards.
    """
    cfg = config or RegimeConfig()
    daily = normalize(indicators)
    unique(daily, "indicators")
    stock = normalize(stock_data)
    if stock.duplicated(KEYS + ["symbol"]).any():
        raise ValueError("Duplicate stock observation")
    if stock.board.eq("ALL").any():
        raise ValueError("Stock panel must contain actual boards, not ALL aggregates")
    stock["totalMatchValue"] = pd.to_numeric(stock.totalMatchValue, errors="coerce")
    value = stock.totalMatchValue
    stock.loc[~np.isfinite(value) | value.lt(0), "totalMatchValue"] = np.nan
    # Include matched value of UNKNOWN-return stocks; never replace missing value by 0.
    def total(group):
        return group.totalMatchValue.sum(min_count=len(group)) if len(group) else np.nan
    totals = []
    for (board, date), group in stock.groupby(KEYS):
        totals.append({"board": board, "tradingDate": date, "total_trading_value": total(group)})
    for date, group in stock.groupby("tradingDate"):
        totals.append({"board": "ALL", "tradingDate": date, "total_trading_value": total(group)})
    daily = daily.merge(pd.DataFrame(totals), on=KEYS, how="left", validate="one_to_one")
    if index_returns is None:
        daily["index_return_pct"] = np.nan
        daily["index_symbol"] = pd.NA
    else:
        index = normalize(index_returns)
        unique(index, "index_returns")
        if "index_symbol" not in index:
            index["index_symbol"] = pd.NA
        if daily.board.eq('ALL').any():
            hose = index[index.board.eq('HOSE')].copy()
            wrong = hose.index_symbol.notna() & hose.index_symbol.ne('VNINDEX')
            if wrong.any():
                raise ValueError('ALL reference requires HOSE VNINDEX, not another index')
            reference = hose[hose.index_symbol.eq('VNINDEX').fillna(False)].copy()
            reference['board'] = 'ALL'
            explicit = index[index.board.eq('ALL')]
            if not explicit.empty:
                check = explicit.merge(reference[KEYS + ['index_return_pct']], on=KEYS, how='left',
                                       suffixes=('_provided', '_reference'), indicator=True)
                same = (check.index_return_pct_provided.eq(check.index_return_pct_reference)
                        | (check.index_return_pct_provided.isna() & check.index_return_pct_reference.isna()))
                if (not check._merge.eq('both').all() or not same.all()
                        or not explicit.index_symbol.eq('VNINDEX').fillna(False).all()):
                    raise ValueError('Conflicting ALL reference: must match same-date HOSE VNINDEX')
            index = pd.concat([index[~index.board.eq('ALL')], reference], ignore_index=True)
        daily = daily.merge(index[KEYS + ["index_return_pct", "index_symbol"]],
                            on=KEYS, how="left", validate="one_to_one")
    daily['benchmark_board'] = daily.board.where(daily.board.ne('ALL'), 'HOSE')
    daily['benchmark_scope'] = np.where(daily.board.eq('ALL'), 'HOSE_REFERENCE_NOT_THREE_BOARD_INDEX', 'OWN_BOARD_INDEX')
    daily['indicator_scope'] = np.where(daily.board.eq('ALL'), 'HOSE+HNX+UPCOM', daily.board)
    numeric = ["net_breadth_pct", "median_return_pct", "ew_return_pct", "ad_ratio",
               "avg_absolute_return_pct", "return_dispersion_pct", "up_value", "down_value",
               "net_breadth_ma5", "ad_line", "coverage_pct", "n_valid", "index_return_pct"]
    for col in numeric:
        daily[col] = pd.to_numeric(daily[col], errors="coerce")
        daily.loc[~np.isfinite(daily[col]), col] = np.nan
    daily = daily.sort_values(KEYS).reset_index(drop=True)
    groups = daily.groupby("board", sort=False)
    daily["liquidity_ma20_previous"] = groups.total_trading_value.transform(
        lambda s: s.shift(1).rolling(20, min_periods=20).mean())
    daily["liquidity_ratio_20"] = daily.total_trading_value / daily.liquidity_ma20_previous.where(
        daily.liquidity_ma20_previous.gt(0))
    daily["ad_line_change_5"] = groups.ad_line.diff(5)
    sign = np.sign(daily.net_breadth_pct)
    previous = sign.groupby(daily.board).shift(1)
    reversal = (sign * previous < 0).astype(float).where(sign.notna() & previous.notna())
    daily["breadth_sign_changes_5"] = reversal.groupby(daily.board).transform(
        lambda s: s.rolling(4, min_periods=4).sum())
    # Low-coverage dates cannot set calibration thresholds for later dates.
    history_ok = daily.coverage_pct.ge(cfg.min_coverage_pct) & daily.n_valid.ge(cfg.min_valid_stocks)
    for col, prefix in (("net_breadth_pct", "breadth"), ("return_dispersion_pct", "dispersion"),
                        ("avg_absolute_return_pct", "aar")):
        eligible = daily[col].where(history_ok)
        for quantile, suffix in ((cfg.low_quantile, "q25"), (cfg.high_quantile, "q75")):
            daily[f"{prefix}_{suffix}"] = eligible.groupby(daily.board).transform(
                lambda s, q=quantile: s.shift(1).rolling(
                    cfg.history_window, min_periods=cfg.min_history).quantile(q))
        daily[f"{prefix}_history_count"] = eligible.groupby(daily.board).transform(
            lambda s: s.shift(1).rolling(cfg.history_window, min_periods=1).count())
    daily["index_ew_gap_pct"] = daily.index_return_pct - daily.ew_return_pct
    return daily


def _and(*items):
    if any(x is not None and not bool(x) for x in items):
        return False
    return None if any(x is None for x in items) else True


def _or(*items):
    if any(x is not None and bool(x) for x in items):
        return True
    return None if any(x is None for x in items) else False


def primary_rule_evidence(row, config=None):
    """Single source for primary predicates, tri-state results and numeric evidence."""
    cfg = config or RegimeConfig()
    def value(key):
        v = row.get(key, np.nan)
        return float(v) if pd.notna(v) and np.isfinite(float(v)) else None
    def compare(left, right, operator):
        a, b = value(left), value(right) if isinstance(right, str) else right
        state = None if a is None or b is None else bool({'GT': lambda: a > b, 'LT': lambda: a < b,
            'LE': lambda: a <= b, 'ABS_LE': lambda: abs(a) <= b}[operator]())
        return {'field': left, 'thresholdField': right if isinstance(right, str) else None,
                'operator': operator, 'left': a, 'right': b, 'value': state}
    def combine(operator, *children):
        return {'operator': operator, 'children': list(children),
                'value': (_and if operator == 'AND' else _or)(*(child['value'] for child in children))}
    signs = []
    for field, eps in [('net_breadth_pct', cfg.neutral_breadth_pct), ('median_return_pct', cfg.neutral_median_return_pct), ('ew_return_pct', cfg.neutral_ew_return_pct)]:
        v = value(field)
        if v is not None and abs(v) > eps: signs.append(int(np.sign(v)))
    conflict = (min(signs) < 0 < max(signs)) if signs else False
    if len(signs) < 2 and any(value(field) is None for field in ['net_breadth_pct','median_return_pct','ew_return_pct']): conflict = None
    gt = lambda a, b: compare(a, b, 'GT')
    lt = lambda a, b: compare(a, b, 'LT')
    le = lambda a, b: compare(a, b, 'LE')
    near = lambda a, b: compare(a, b, 'ABS_LE')
    return {
        'NARROW_RALLY': combine('AND', gt('index_return_pct',0), combine('OR',le('net_breadth_pct',cfg.neutral_breadth_pct),le('median_return_pct',0))),
        'BROAD_RALLY': combine('AND',gt('net_breadth_pct','breadth_q75'),gt('net_breadth_pct',0),gt('median_return_pct',0),gt('ew_return_pct',0)),
        'BROAD_SELL_OFF': combine('AND',lt('net_breadth_pct','breadth_q25'),lt('net_breadth_pct',0),lt('median_return_pct',0),lt('ew_return_pct',0)),
        'CHOPPY': combine('AND',gt('return_dispersion_pct','dispersion_q75'),combine('OR',near('net_breadth_pct',cfg.neutral_breadth_pct),
            {'field':'direction_conflict','operator':'DIRECTION_CONFLICT','value':conflict,'inputs':{k:value(k) for k in ['net_breadth_pct','median_return_pct','ew_return_pct']},
             'neutralBounds':{'net_breadth_pct':cfg.neutral_breadth_pct,'median_return_pct':cfg.neutral_median_return_pct,'ew_return_pct':cfg.neutral_ew_return_pct}})),
        'QUIET': combine('AND',lt('avg_absolute_return_pct','aar_q25'),lt('return_dispersion_pct','dispersion_q25'),lt('liquidity_ratio_20',cfg.low_liquidity_ratio)),
    }


def classify_one(row, config=None):
    """Return explicit tri-state candidates, reasons, confirmations and conflicts."""
    cfg = config or RegimeConfig()
    def value(name):
        v = row.get(name, np.nan)
        return float(v) if pd.notna(v) and np.isfinite(float(v)) else None

    def compare(left, right, op):
        a = value(left)
        b = value(right) if isinstance(right, str) else right
        return None if a is None or b is None else bool(op(a, b))

    def gt(a, b): return compare(a, b, lambda x, y: x > y)
    def lt(a, b): return compare(a, b, lambda x, y: x < y)
    def le(a, b): return compare(a, b, lambda x, y: x <= y)
    def near(a, bound): return compare(a, bound, lambda x, y: abs(x) <= y)

    signals = {}
    candidates = {label: evidence['value'] for label, evidence in primary_rule_evidence(row, cfg).items()}
    required = ("coverage_pct", "n_valid", "net_breadth_pct", "median_return_pct", "ew_return_pct")
    missing = [col for col in required if value(col) is None]
    quality = not missing and cfg.min_coverage_pct <= value("coverage_pct") <= 100 and value("n_valid") >= cfg.min_valid_stocks
    regime, reason = "UNCLASSIFIED", "NO_RULE_MATCH"
    blocking = []
    if not quality:
        reason = "DATA_QUALITY"
    else:
        for label in REGIMES:
            state = candidates[label]
            if state is None:
                blocking.append(label)
            elif state:
                # An earlier unevaluable rule must not silently lose priority.
                if blocking:
                    reason = "EARLIER_RULE_NOT_EVALUABLE"
                else:
                    regime, reason = label, "PRIMARY_CONDITIONS_MET"
                break
        else:
            if blocking:
                reason = "INSUFFICIENT_FEATURES_OR_HISTORY"

    if regime == "BROAD_RALLY":
        signals = {"up_value_dominates": gt("up_value", "down_value"), "ad_ratio_above_one": gt("ad_ratio", 1),
                   "ma5_positive": gt("net_breadth_ma5", 0), "ad_line_rising_5": gt("ad_line_change_5", 0)}
    elif regime == "BROAD_SELL_OFF":
        signals = {"down_value_dominates": gt("down_value", "up_value"), "ad_ratio_below_one": lt("ad_ratio", 1),
                   "ma5_negative": lt("net_breadth_ma5", 0), "ad_line_falling_5": lt("ad_line_change_5", 0)}
    elif regime == "NARROW_RALLY":
        signals = {"index_above_ew": gt("index_return_pct", "ew_return_pct"), "ad_ratio_at_most_one": le("ad_ratio", 1),
                   "ma5_not_positive": le("net_breadth_ma5", 0), "ad_line_not_rising_5": le("ad_line_change_5", 0),
                   "dispersion_high": gt("return_dispersion_pct", "dispersion_q75")}
    elif regime == "CHOPPY":
        signals = {"aar_high": gt("avg_absolute_return_pct", "aar_q75"),
                   "median_neutral": near("median_return_pct", cfg.neutral_median_return_pct),
                   "ew_neutral": near("ew_return_pct", cfg.neutral_ew_return_pct),
                   "repeated_breadth_reversals": compare("breadth_sign_changes_5", cfg.min_sign_changes_5, lambda x, y: x >= y)}
    elif regime == "QUIET":
        signals = {"breadth_neutral": near("net_breadth_pct", cfg.neutral_breadth_pct),
                   "ew_neutral": near("ew_return_pct", cfg.neutral_ew_return_pct),
                   "median_neutral": near("median_return_pct", cfg.neutral_median_return_pct),
                   "ma5_neutral": near("net_breadth_ma5", cfg.neutral_breadth_pct)}
    support = [k for k, v in signals.items() if v is True]
    not_supporting = [k for k, v in signals.items() if v is False]
    # A neutral/absent optional confirmation is not automatically a contradiction.
    contrary = {}
    if regime == "BROAD_RALLY":
        contrary = {"down_value_dominates": gt("down_value", "up_value"), "ad_ratio_below_one": lt("ad_ratio", 1),
                    "ma5_negative": lt("net_breadth_ma5", 0), "ad_line_falling_5": lt("ad_line_change_5", 0)}
    elif regime == "BROAD_SELL_OFF":
        contrary = {"up_value_dominates": gt("up_value", "down_value"), "ad_ratio_above_one": gt("ad_ratio", 1),
                    "ma5_positive": gt("net_breadth_ma5", 0), "ad_line_rising_5": gt("ad_line_change_5", 0)}
    elif regime == "NARROW_RALLY":
        contrary = {"ew_not_below_index": compare("ew_return_pct", "index_return_pct", lambda x, y: x >= y),
                    "ma5_positive": gt("net_breadth_ma5", 0), "ad_line_rising_5": gt("ad_line_change_5", 0)}
    elif regime == "CHOPPY":
        contrary = {"aar_low": lt("avg_absolute_return_pct", "aar_q25")}
    elif regime == "QUIET":
        contrary = {"breadth_not_neutral": compare("net_breadth_pct", cfg.neutral_breadth_pct, lambda x, y: abs(x) > y),
                    "ew_not_neutral": compare("ew_return_pct", cfg.neutral_ew_return_pct, lambda x, y: abs(x) > y)}
    contradict = [k for k, v in contrary.items() if v is True]
    unavailable = [k for k, v in signals.items() if v is None]
    temporal_keys = {"ma5_positive", "ma5_negative", "ma5_not_positive", "ad_line_rising_5",
                     "ad_line_falling_5", "ad_line_not_rising_5", "repeated_breadth_reversals", "ma5_neutral"}
    result = {"regime": regime, "classification_reason": reason,
              "quality_pass": bool(quality), "missing_core_features": ";".join(missing),
              "unevaluable_rules": ";".join(k for k, v in candidates.items() if v is None),
              "matched_rules": ";".join(k for k, v in candidates.items() if v is True),
              "supporting_signals": ";".join(support), "contradicting_signals": ";".join(contradict),
              "not_supporting_signals": ";".join(not_supporting),
              "unavailable_confirmation_signals": ";".join(unavailable),
              "confirmation_support_count": len(support), "confirmation_evaluable_count": len(support) + len(not_supporting),
              "temporal_supporting_signals": ";".join(k for k in support if k in temporal_keys),
              "choppy_temporal_confirmed": regime == "CHOPPY" and signals.get("repeated_breadth_reversals") is True,
              "index_data_status": "AVAILABLE" if value("index_return_pct") is not None else "MISSING"}
    for label, state in candidates.items():
        result[f"candidate_{label.lower()}"] = "NOT_EVALUABLE" if state is None else "MATCH" if state else "NO_MATCH"
    return result


def classify_market_regimes(features, config=None):
    cfg = config or RegimeConfig()
    result = normalize(features)
    unique(result, "features")
    labels = pd.DataFrame([classify_one(row, cfg) for row in result.to_dict("records")], index=result.index)
    return pd.concat([result, labels], axis=1)
