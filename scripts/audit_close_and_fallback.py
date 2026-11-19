"""Audit SSI close provenance and compare fallback policies without changing production.

Run with -X utf8. --fetch stores SSI v3 responses, resuming existing audit snapshots;
otherwise use saved responses. The snapshots retain their original fetch timestamps.
No inferred unadjusted close is treated as an independently observed market price.
"""
import argparse
import io
import json
import sys
import time
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.market_indicators import KEYS, prepare_market_data, calculate_market_indicators

PROCESSED = ROOT / "data" / "processed"
OUT = PROCESSED / "close_fallback_audit"
RAW = ROOT / "data" / "raw" / "close_audit"
METRICS = ["net_breadth_pct", "median_return_pct", "ew_return_pct", "ad_ratio",
           "avg_absolute_return_pct", "up_down_value_ratio", "net_breadth_ma5", "ad_line"]


def save_csv(df, name):
    df.to_csv(OUT / name, index=False, encoding="utf-8-sig")


def set_returns(frame, values, sources):
    frame = frame.copy()
    frame["return_pct"] = values
    frame["return_source"] = sources
    frame["direction"] = np.select(
        [values.gt(0), values.lt(0), values.eq(0)],
        ["UP", "DOWN", "FLAT"], default="UNKNOWN")
    return frame


def compare_indicators(before, after, scenario, metrics=METRICS):
    keys = ["board", "tradingDate"]
    joined = before.merge(after, on=keys, suffixes=("_before", "_after"),
                          validate="one_to_one")
    frames = []
    for metric in metrics:
        old, new = joined[metric + "_before"], joined[metric + "_after"]
        item = joined[keys].copy()
        item["scenario"] = scenario
        item["indicator"] = metric
        item["before"] = old
        item["after"] = new
        item["delta"] = new - old
        item["changed"] = ~np.isclose(old, new, equal_nan=True, rtol=1e-10, atol=1e-10)
        item["missing_status_changed"] = old.isna() != new.isna()
        frames.append(item)
    return pd.concat(frames, ignore_index=True)


def fetch_pages(client, endpoint, params, name):
    records = []
    for page in range(1, 101):
        query = dict(params, pageIndex=page, pageSize=1000)
        path = RAW / f"{name}_page{page}.json"
        if path.exists():
            response = json.loads(path.read_text(encoding="utf-8"))["response"]
        else:
            response = client.get(endpoint, query)
        if str(response.get("code", 200)) not in ("0", "200"):
            raise ValueError(f"SSI request failed: {name}, page {page}")
        data = response.get("data")
        if not isinstance(data, list):
            raise ValueError(f"SSI invalid data: {name}")
        envelope = {"fetched_at_utc": datetime.now(timezone.utc).isoformat(),
                    "endpoint": endpoint, "params": query, "response": response}
        if not path.exists():
            path.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
        records.extend(data)
        count = response.get("pagesCount", response.get("pageCount"))
        if (count is not None and page >= int(count)) or (count is None and len(data) < 1000):
            return records
        if not data:
            raise ValueError(f"Empty page before end: {name}")
        time.sleep(0.5)
    raise ValueError(f"Pagination limit: {name}")


def read_pages(name):
    paths = list(RAW.glob(f"{name}_page*.json"))
    if not paths:
        raise FileNotFoundError(f"Run --fetch first: {name}")
    records = []
    for path in sorted(paths, key=lambda p: int(p.stem.rsplit('page', 1)[1])):
        envelope = json.loads(path.read_text(encoding="utf-8"))
        records.extend(envelope["response"]["data"])
    return records


def normalized(rows):
    frame = pd.DataFrame(rows)
    frame["tradingDate"] = pd.to_datetime(
        frame["tradingDate"].astype(str).str[:10].str.replace("/", "-"), errors="raise")
    frame["symbol"] = frame["symbol"].str.strip().str.upper()
    return frame


def one_row(frame, symbol, date, board=None):
    match = frame[frame.symbol.eq(symbol) & frame.tradingDate.eq(date)]
    if board is not None:
        board_col = "exchange" if "exchange" in match else "board"
        match = match[match[board_col].eq(board)]
    if len(match) != 1:
        raise ValueError(f"Expected one row: {symbol} {date}, got {len(match)}")
    return match.iloc[0]


def audit_close(stock, fetch):
    # Two distinct symbols per board with the largest reference/close differences.
    samples = (stock.sort_values("close_reference_difference", ascending=False)
               .drop_duplicates(["board", "symbol"]).groupby("board").head(2)
               .sort_values(KEYS))
    save_csv(samples, "close_samples_selected.csv")
    if fetch:
        from src.ssi_api import SSIClient
        client = SSIClient()
        client.authenticate()
        for date in samples.tradingDate.unique():
            date = pd.Timestamp(date)
            text_date = date.strftime("%Y/%m/%d")
            fetch_pages(client, "/api/v3/data/masterdata", {"from": text_date, "to": text_date},
                        f"master_{date:%Y-%m-%d}")
        for row in samples.itertuples(index=False):
            date = row.tradingDate.strftime("%Y/%m/%d")
            for api in ("securitiesSummary", "ohlc"):
                params = {"symbol": row.symbol, "from": date, "to": date}
                if api == "ohlc":
                    params["timeFrame"] = "1d"
                    params.update({"from": date + " 00:00:00", "to": date + " 23:59:59"})
                fetch_pages(client, "/api/v3/data/" + api, params,
                            f"{api}_{row.symbol}_{row.tradingDate:%Y-%m-%d}")
                time.sleep(0.5)
            # Last traded minute is an additional observed SSI price, independent
            # of the algebraic refPrice + priceChange reconstruction.
            fetch_pages(client, "/api/v3/data/ohlc",
                        {"symbol": row.symbol, "from": date + " 00:00:00",
                         "to": date + " 23:59:59", "timeFrame": "1m"},
                        f"intraday_{row.symbol}_{row.tradingDate:%Y-%m-%d}")
    results = []
    for row in samples.itertuples(index=False):
        date = row.tradingDate
        live = {}
        for api in ("securitiesSummary", "ohlc"):
            live[api] = one_row(normalized(read_pages(f"{api}_{row.symbol}_{date:%Y-%m-%d}")),
                                row.symbol, date)
        master = one_row(normalized(read_pages(f"master_{date:%Y-%m-%d}")), row.symbol, date, row.board)
        checkpoints = {}
        for folder in ("summary_checkpoints", "ohlcv_checkpoints"):
            paths = list((ROOT / "data/raw" / folder).glob(f"*/{row.board}/{row.symbol}.csv"))
            candidates = [pd.read_csv(p) for p in paths]
            subset = pd.concat(candidates, ignore_index=True).drop_duplicates(KEYS)
            checkpoints[folder] = one_row(normalized(subset.to_dict("records")), row.symbol, date)
        summary_close = float(live["securitiesSummary"]["close"])
        ohlc_close = float(live["ohlc"]["close"])
        ref = float(master.refPrice)
        change = float(live["securitiesSummary"].priceChange)
        intraday = pd.DataFrame(read_pages(f"intraday_{row.symbol}_{date:%Y-%m-%d}"))
        intraday["timestamp"] = pd.to_datetime(intraday.tradingDate)
        intraday = intraday[pd.to_numeric(intraday.volume).gt(0)].sort_values("timestamp")
        if intraday.empty:
            raise ValueError(f"No traded intraday candles: {row.symbol} {date}")
        last = intraday.iloc[-1]
        observed_close = float(last.close)
        record = {"board": row.board, "symbol": row.symbol, "tradingDate": date,
                  "processed_close": row.close,
                  "summary_checkpoint_close": float(checkpoints["summary_checkpoints"].close),
                  "ohlcv_checkpoint_close": float(checkpoints["ohlcv_checkpoints"].close),
                  "ssi_live_summary_close": summary_close, "ssi_live_ohlc_close": ohlc_close,
                  "local_refPrice": row.refPrice, "ssi_live_refPrice": ref,
                  "ssi_live_priceChange": change,
                  "ssi_live_pct": float(live["securitiesSummary"].priceChangePercentage),
                  "ssi_last_traded_minute": last.timestamp,
                  "ssi_last_intraday_close": observed_close,
                  "intraday_return_from_ref_pct": (observed_close / ref - 1) * 100,
                  "intraday_close_matches_ref_plus_change": np.isclose(observed_close, ref + change),
                  "ref_plus_change_inferred_only": ref + change,
                  "close_to_inferred_ratio": summary_close / (ref + change),
                  "summary_normalization_unchanged": np.isclose(row.close, float(checkpoints["summary_checkpoints"].close)),
                  "ohlcv_normalization_unchanged": np.isclose(row.close, float(checkpoints["ohlcv_checkpoints"].close)),
                  "live_close_matches_processed": np.isclose(row.close, summary_close) and np.isclose(row.close, ohlc_close),
                  "live_reference_matches_local": np.isclose(ref, row.refPrice),
                  "daily_close_matches_last_intraday": np.isclose(summary_close, observed_close)}
        results.append(record)
    result = pd.DataFrame(results)
    save_csv(result, "close_source_audit.csv")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    with redirect_stdout(io.StringIO()):
        current = prepare_market_data(pd.read_csv(PROCESSED / "market_ohlcv_full.csv"),
                                      pd.read_csv(PROCESSED / "securities_summary_full.csv"),
                                      pd.read_csv(ROOT / "data/raw/masterdata.csv"))
    no_fallback = set_returns(current, current.priceChangePercentage,
                             np.where(current.priceChangePercentage.notna(), "SSI", "MISSING"))
    prev = current.groupby(["board", "symbol"]).close.shift()
    close_return = ((current.close / prev - 1) * 100).where(prev.gt(0))
    legacy_values = current.priceChangePercentage.combine_first(close_return)
    legacy = set_returns(current, legacy_values,
                         np.select([current.priceChangePercentage.notna(), close_return.notna()],
                                   ["SSI", "PREVIOUS_CLOSE"], default="MISSING"))
    versions = {"current_reference_fallback": current, "legacy_previous_close_fallback": legacy,
                "no_fallback": no_fallback}
    indicators = {}
    for name, panel in versions.items():
        daily = calculate_market_indicators(panel)
        indicators[name] = daily
        assert (daily.n_up + daily.n_down + daily.n_flat == daily.n_valid).all()
        assert daily.n_valid.le(daily.n_total).all()
        assert daily.net_breadth_pct.dropna().between(-100, 100).all()
        assert daily.net_trading_value_share.dropna().between(-100, 100).all()
        # A/D increments must equal daily advances minus declines, for each board.
        increments = daily.groupby("board").ad_line.diff().fillna(daily.ad_line)
        assert np.allclose(increments, daily.n_up - daily.n_down)
        save_csv(daily, f"indicators_{name}.csv")
    save_csv(no_fallback, "stock_no_fallback.csv")
    comparisons = pd.concat([compare_indicators(indicators[name], indicators["no_fallback"], name)
                             for name in versions if name != "no_fallback"], ignore_index=True)
    save_csv(comparisons, "indicator_comparison_detail.csv")
    summary = comparisons.assign(abs_delta=comparisons.delta.abs()).groupby(
        ["scenario", "board", "indicator"], as_index=False).agg(
            sessions=("changed", "size"), changed_sessions=("changed", "sum"),
            max_abs_delta=("abs_delta", "max"), missing_status_changes=("missing_status_changed", "sum"))
    save_csv(summary, "indicator_comparison_summary.csv")
    components = ["n_valid", "n_up", "n_down", "n_flat", "coverage_pct", "up_value",
                  "down_value", "flat_value", "net_trading_value_share", "value_coverage_pct"]
    ancillary = pd.concat([compare_indicators(indicators[name], indicators["no_fallback"],
                                             name, metrics=components)
                           for name in versions if name != "no_fallback"], ignore_index=True)
    save_csv(ancillary, "indicator_counts_liquidity_comparison.csv")
    affected = legacy[legacy.return_source.eq("PREVIOUS_CLOSE")].copy()
    save_csv(affected, "legacy_fallback_records.csv")
    coverage = pd.concat([panel.assign(scenario=name).groupby(["scenario", "board"], as_index=False)
                          .agg(rows=("symbol", "size"), valid=("return_pct", "count"))
                          for name, panel in versions.items()], ignore_index=True)
    coverage["missing"] = coverage.rows - coverage.valid
    save_csv(coverage, "coverage_comparison.csv")
    close_audit = audit_close(current, args.fetch)
    print("CLOSE AUDIT")
    print(close_audit.to_string(index=False))
    print("\nCOVERAGE")
    print(coverage.to_string(index=False))
    print("\nCHANGED INDICATORS")
    print(summary[summary.changed_sessions.gt(0)].to_string(index=False))
    print("\nOutputs:", OUT)


if __name__ == "__main__":
    main()
