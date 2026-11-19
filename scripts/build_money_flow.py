"""Extract SSI foreign flows and turnover using explicitly LEGACY ICB level 1.

Offline: no authentication, network request or WebSocket change.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_history import response_records, normalize_dates, deduplicate_analysis_records, write_json
from src.money_flow import KEYS, ICB_LEVEL1_CURRENT, normalize_foreign, attach_legacy_icb_level1, aggregate_flows


def save_csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    frame.to_csv(temp, index=False, encoding="utf-8-sig")
    temp.replace(path)


def extract_cached(run, base, universe):
    frames, sources = [], []
    dates = pd.DatetimeIndex(base.tradingDate.unique())
    for stock_number, stock in enumerate(universe.itertuples(index=False), 1):
        folder = run / "raw/summary" / stock.board
        paths = sorted(folder.glob(f"{stock.symbol}_page*.json"), key=lambda p: int(p.stem.rsplit("_page", 1)[1]))
        if not paths:
            raise ValueError(f"Missing raw summary: {stock.symbol}")
        records = []
        for number, path in enumerate(paths, 1):
            content = path.read_bytes()
            envelope = json.loads(content)
            params = envelope["params"]
            if (envelope["endpoint"] != "/api/v3/data/securitiesSummary" or
                    params["symbol"] != stock.symbol or int(params["pageIndex"]) != number):
                raise ValueError(f"Wrong raw checkpoint: {path}")
            response = envelope["response"]
            if number == 1 and isinstance(response, dict):
                pages = response.get("pagesCount", response.get("pageCount"))
                if pages is not None and max(1, int(pages)) != len(paths):
                    raise ValueError(f"Incomplete pagination: {stock.symbol}")
            records.extend(response_records(response))
            sources.append({"file": str(path.relative_to(run)), "sha256": hashlib.sha256(content).hexdigest()})
        if not records:
            continue
        frame = normalize_dates(pd.DataFrame(records))
        if not frame.symbol.eq(stock.symbol).all():
            raise ValueError(f"Unexpected symbol: {stock.symbol}")
        frame = frame[frame.tradingDate.isin(dates)]
        frame = normalize_foreign(frame)
        frame["raw_source_folder"] = str(folder.relative_to(run))
        fields = ["symbol", "tradingDate", "totalMatchValue", "raw_source_folder"]
        fields += [c for c in frame if c.startswith("foreign_")]
        frame["totalMatchValue"] = pd.to_numeric(frame.totalMatchValue, errors="raise")
        frames.append(frame[fields])
        if stock_number % 250 == 0:
            print(f"EXTRACT {stock_number}/{len(universe)} symbols", flush=True)
    raw = pd.concat(frames, ignore_index=True)
    comparison = [c for c in raw if c not in ["symbol", "tradingDate", "raw_source_folder"]]
    raw, duplicates = deduplicate_analysis_records(raw, ["symbol", "tradingDate"], comparison)
    merged = base[KEYS + ["totalMatchValue"]].merge(raw, on=["symbol", "tradingDate"], how="outer",
        validate="one_to_one", suffixes=("", "_raw"), indicator=True)
    if not merged._merge.eq("both").all():
        raise ValueError("Raw summary keys differ from the active EOD data")
    if not np.array_equal(merged.totalMatchValue, merged.totalMatchValue_raw, equal_nan=True):
        raise ValueError("Raw matched values differ from the active EOD data")
    return merged.drop(columns=["_merge", "totalMatchValue_raw"]), duplicates, sources


def validate_reconciliation(stocks, market, sectors):
    if stocks.duplicated(KEYS).any():
        raise ValueError("Duplicate stock keys")
    metrics = ["observed_matched_value", "observed_foreign_buy_value", "observed_foreign_sell_value", "observed_foreign_net_value"]
    for metric in metrics:
        expected = market.set_index(["board", "tradingDate"])[metric].sort_index()
        actual = sectors.groupby(["board", "tradingDate"])[metric].sum(min_count=1).sort_index()
        if not expected.index.equals(actual.index) or not np.allclose(expected, actual, rtol=1e-12, atol=.01, equal_nan=True):
            raise ValueError(f"Industry reconciliation failed: {metric}")
        boards = market[market.board.ne("ALL")].groupby("tradingDate")[metric].sum(min_count=1).sort_index()
        all_market = market[market.board.eq("ALL")].set_index("tradingDate")[metric].sort_index()
        if not np.allclose(boards, all_market, rtol=1e-12, atol=.01, equal_nan=True):
            raise ValueError(f"Board reconciliation failed: {metric}")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/processed/money_flow")
    args = parser.parse_args()
    config = json.loads((ROOT / "configs/eod_history.json").read_text(encoding="utf-8"))
    run = args.run_dir or ROOT / config["staging_run"]
    # Each run uses its own board/date keys and industry snapshot; no historic board fallback.
    universe_path = run / "raw/stock_universe.csv"
    universe = pd.read_csv(universe_path, dtype={"icbCode": "string"})
    universe = universe[universe.board.isin(["HOSE", "HNX", "UPCOM"]) & universe.stockType.eq("Stock")]
    base = normalize_dates(pd.read_csv(run / "processed/securities_summary_full.csv"))
    stocks, duplicates, sources = extract_cached(run, base, universe)
    print(f"EXTRACT COMPLETE: {len(stocks)} symbol-days; aggregating...", flush=True)
    stocks = attach_legacy_icb_level1(stocks, universe).sort_values(KEYS)
    market = aggregate_flows(stocks)
    sectors = aggregate_flows(stocks, by_industry=True)
    validate_reconciliation(stocks, market, sectors)
    statuses = [c for c in stocks if c.endswith("_status")]
    issues = stocks[stocks[statuses].ne("VALID").any(axis=1) | stocks.icb_level1_code.eq("UNKNOWN")]
    files = {"stock_foreign_flow_daily.csv": stocks,
             "market_foreign_flow_daily.csv": market,
             "industry_icb1_legacy_flow_daily.csv": sectors.assign(icb_schema="LEGACY_10_INDUSTRIES"),
             "icb1_current_taxonomy.csv": pd.DataFrame([
                 {"industry_code": code, "industry_name_en": names[0], "industry_name_vi": names[1]}
                 for code, names in ICB_LEVEL1_CURRENT.items()]),
             "data_quality_issues.csv": issues,
             "duplicate_copies.csv": duplicates}
    for name, frame in files.items():
        save_csv(frame, args.output_dir / name)
    coverage = stocks.foreign_net_value.notna()
    report = {
        "status": "COMPLETE", "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "EOD", "source": "SSI_REST_SECURITIES_SUMMARY",
        "start_date": str(stocks.tradingDate.min().date()), "end_date": str(stocks.tradingDate.max().date()),
        "sessions": int(stocks.tradingDate.nunique()), "stock_rows": len(stocks),
        "symbols": int(stocks.symbol.nunique()), "industry_count": int(stocks.icb_level1_code.nunique()),
        "foreign_value_valid_rows": int(coverage.sum()), "foreign_value_coverage_pct": float(coverage.mean() * 100),
        "foreign_value_missing_rows": int((~coverage).sum()),
        "foreign_coverage_by_board_pct": stocks.groupby("board").foreign_net_value.apply(lambda s: float(s.notna().mean() * 100)).to_dict(),
        "complete_market_foreign_groups": int(market.foreign_value_coverage_pct.eq(100).sum()),
        "minimum_turnover_coverage_pct": float(market.turnover_coverage_pct.min()),
        "field_status_counts": {c: stocks[c].value_counts().to_dict() for c in statuses},
        "unknown_industry_rows": int(stocks.icb_level1_code.eq("UNKNOWN").sum()),
        "removed_duplicate_copies": int(duplicates.removed_copies.sum()),
        "reconciliation": "PASS: sector sums = board totals; board sums = ALL",
        "icb_level": 1, "icb_structure": "Legacy four-digit ICB / ten industries, matching SSI source codes",
        "icb_schema": "LEGACY_10_INDUSTRIES",
        "current_icb_industry_count": 11,
        "current_icb_mapping_status": "NOT_AVAILABLE: verified legacy-to-current mapping or current symbol classifications required",
        "industry_mapping": "Current universe snapshot applied to all dates; not point-in-time industry history",
        "universe_sha256": hashlib.sha256(universe_path.read_bytes()).hexdigest(),
        "source_run": str(run), "money_unit": "SSI source value units; VND expected, not independently verified; no scaling applied",
        "foreign_trade_scope": "As reported by SSI; matched versus negotiated split not independently verified",
        "missing_policy": "No zero fill. Complete aggregate null on partial coverage; observed_* sums use valid pairs only.",
        "turnover_definition": "Sum totalMatchValue; activity, not net capital inflow. Share denominator is board/day including UNKNOWN.",
        "coverage_denominator": "Observed symbol-days in the collected universe, not all historical listed securities",
        "limitations": ["Current-universe survivorship bias", "Unresolved daily close basis is not used in these formulas"],
        "sources": {"ssi": "https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary",
                    "icb_legacy": "https://research.ftserussell.com/products/downloads/icbstructure-eng.pdf",
                    "icb_current": "https://www.lseg.com/en/ftse-russell/industry-classification-benchmark-icb"},
        "raw_files": sources,
        "outputs": {name: {"rows": len(frame), "sha256": hashlib.sha256((args.output_dir / name).read_bytes()).hexdigest()}
                    for name, frame in files.items()},
    }
    write_json(args.output_dir / "manifest.json", report)
    print(json.dumps({k: v for k, v in report.items() if k in (
        "status", "sessions", "stock_rows", "symbols", "industry_count", "foreign_value_coverage_pct",
        "unknown_industry_rows", "removed_duplicate_copies", "reconciliation", "field_status_counts")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
