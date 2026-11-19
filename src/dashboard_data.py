"""EOD-only views. This module never reads WebSocket intraday files."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

KEYS = ["board", "tradingDate"]
INDEX_CODES = {"HOSE": "VNINDEX", "HNX": "HNXINDEX", "UPCOM": "UPCOMINDEX"}
REASON_LABELS = {
    "INSUFFICIENT_HISTORY": "Chưa đủ dữ liệu lịch sử để hiệu chỉnh chỉ báo/ngưỡng",
    "NO_RULE_MATCH": "Không thỏa bộ quy tắc phân loại dù đã đánh giá được các điều kiện",
    "MISSING_INDEX": "Thiếu dữ liệu hoặc chưa chọn chỉ số đại diện",
    "DATA_QUALITY": "Dữ liệu không đạt điều kiện chất lượng",
    "MISSING_FEATURES": "Thiếu đặc trưng cần thiết hoặc chưa đánh giá được quy tắc ưu tiên",
    "MISSING_CLASSIFICATION": "Chưa có kết quả phân loại cho phiên",
}


def normalized(frame, label):
    frame = frame.copy()
    frame["board"] = frame.board.astype("string").str.strip().str.upper()
    frame["tradingDate"] = pd.to_datetime(frame.tradingDate, errors="raise").dt.normalize()
    if frame[KEYS].isna().any().any() or frame.duplicated(KEYS).any():
        raise ValueError(f"Invalid or duplicate EOD keys: {label}")
    return frame


def extract_index_levels(raw_dir):
    """Extract recorded SSI index close in points; reject conflicting snapshots."""
    root = Path(raw_dir)
    rows = []
    for board, code in INDEX_CODES.items():
        for path in sorted(root.glob(f"*/{board}_page*.json")):
            envelope = json.loads(path.read_text(encoding="utf-8"))
            if envelope.get("endpoint") != "/api/v3/data/securitiesSummary" or envelope.get("params", {}).get("index") != code:
                raise ValueError(f"Unexpected raw index source: {path.name}")
            response = envelope["response"]
            records = response.get("data") if isinstance(response, dict) else response
            if not isinstance(records, list):
                raise ValueError(f"Invalid index response: {path.name}")
            for item in records:
                if item.get("symbol") != code:
                    raise ValueError(f"Wrong index code: {path.name}")
                stamp = pd.to_datetime(str(item["tradingDate"])[:10].replace("/", "-"), format="%Y-%m-%d")
                points = float(item["close"])
                if not np.isfinite(points) or points <= 0:
                    raise ValueError(f"Invalid index points: {code} {stamp}")
                rows.append({"board": board, "tradingDate": stamp, "index_symbol": code,
                             "index_points": points, "source": "SSI_REST_EOD",
                             "source_file": str(path.relative_to(root))})
    if not rows:
        raise FileNotFoundError("No SSI REST index snapshots found")
    result = pd.DataFrame(rows)
    if (result.groupby(KEYS).index_points.nunique() > 1).any():
        raise ValueError("Conflicting index point snapshots: reconcile raw sources first")
    return result.groupby(KEYS + ["index_symbol", "index_points", "source"], as_index=False).agg(
        source_file=("source_file", lambda s: ";".join(sorted(set(s)))))


def enrich_index_returns(returns, levels):
    returns = normalized(returns, "index returns")
    levels = normalized(levels, "index levels")
    # Preserve the current index-change values exactly; points are a new field.
    result = returns.drop(columns="index_points", errors="ignore").merge(
        levels[KEYS + ["index_symbol", "index_points"]], on=KEYS + ["index_symbol"],
        how="left", validate="one_to_one")
    if result.index_points.isna().any():
        raise ValueError("Missing EOD point values for existing index-return dates")
    return result


def explain_unclassified(row, min_history=20):
    if pd.isna(row.get("regime")):
        return "MISSING_CLASSIFICATION", REASON_LABELS["MISSING_CLASSIFICATION"]
    if row["regime"] != "UNCLASSIFIED":
        return "CLASSIFIED", "Đã thỏa điều kiện chính của quy tắc"
    reason = row.get("classification_reason")
    if reason == "DATA_QUALITY":
        return "DATA_QUALITY", REASON_LABELS["DATA_QUALITY"]
    if reason == "NO_RULE_MATCH":
        return "NO_RULE_MATCH", REASON_LABELS["NO_RULE_MATCH"]
    codes = []
    threshold_candidates = ["broad_rally", "broad_sell_off", "choppy", "quiet"]
    thresholds_needed = any(row.get("candidate_" + name) == "NOT_EVALUABLE" for name in threshold_candidates)
    counts = [row.get(prefix + "_history_count", np.nan) for prefix in ("breadth", "dispersion", "aar")]
    too_short = any(pd.notna(v) and v < min_history for v in counts)
    liquidity_short = pd.notna(row.get("liquidity_history_count", np.nan)) and row["liquidity_history_count"] < 20
    if thresholds_needed and (too_short or liquidity_short):
        codes.append("INSUFFICIENT_HISTORY")
    if row.get("candidate_narrow_rally") == "NOT_EVALUABLE" and pd.isna(row.get("index_return_pct", np.nan)):
        codes.append("MISSING_INDEX")
    if not codes:
        codes.append("MISSING_FEATURES")
    return ";".join(codes), "; ".join(REASON_LABELS[c] for c in codes)


def make_eod_view(indicators, regimes, levels, min_history=20):
    indicators = normalized(indicators, "indicators")
    regimes = normalized(regimes, "regimes")
    levels = normalized(levels, "index points")
    extra = [c for c in regimes if c not in indicators and c not in KEYS]
    result = indicators.merge(regimes[KEYS + extra], on=KEYS, how="left", validate="one_to_one")
    result = result.merge(levels[KEYS + ["index_points", "source_file"]], on=KEYS,
                          how="left", validate="one_to_one")
    result = result.sort_values(KEYS).reset_index(drop=True)
    result["liquidity_history_count"] = result.groupby("board").total_trading_value.transform(
        lambda s: s.shift(1).rolling(20, min_periods=1).count())
    explanations = [explain_unclassified(row, min_history) for row in result.to_dict("records")]
    result["unclassified_reason_codes"] = [item[0] for item in explanations]
    result["regime_explanation"] = [item[1] for item in explanations]
    result["data_mode"] = "EOD"
    result["data_source"] = "SSI_REST_EOD"
    return result
