"""Collect exactly 250 real SSI sessions, validate in staging, then promote safely.

No WebSocket files or scheduled tasks are touched. Re-run the same command to resume.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
from contextlib import redirect_stdout

import numpy as np
import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_history import CachedSSI, normalize_dates, response_records, select_sessions, write_json, deduplicate_analysis_records
from src.market_indicators import prepare_market_data, calculate_market_indicators, OFFICIAL_RETURN_METHOD
from src.market_regime_classifier import RegimeConfig, prepare_regime_features, classify_market_regimes
from src.dashboard_data import make_eod_view
from src.intraday.protocol import now_vn

KEYS = ["board", "symbol", "tradingDate"]
BOARDS = {"HOSE": "VNINDEX", "HNX": "HNXINDEX", "UPCOM": "UPCOMINDEX"}


def csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    frame.to_csv(temp, index=False, encoding="utf-8-sig")
    temp.replace(path)


def collect_stocks(client, universe, start, end, root, workers):
    def collect(row):
        for kind, endpoint in (("ohlcv", "/api/v3/data/ohlc"), ("summary", "/api/v3/data/securitiesSummary")):
            params = {"symbol": row.symbol, "from": start.strftime("%Y/%m/%d"), "to": end.strftime("%Y/%m/%d")}
            if kind == "ohlcv":
                params.update(timeFrame="1d", **{"from": params["from"] + " 00:00:00", "to": params["to"] + " 23:59:59"})
            client.pages(endpoint, params, root / "raw" / kind / row.board, row.symbol)
        return row.symbol
    failures = []
    completed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(collect, row): row for row in universe.itertuples(index=False)}
        for future in as_completed(futures):
            row = futures[future]
            try:
                future.result()
            except Exception as exc:
                failures.append({"board": row.board, "symbol": row.symbol, "error_type": type(exc).__name__})
            completed += 1
            if completed % 25 == 0 or completed == len(universe):
                state = {"stage": "STOCK_DOWNLOAD", "completed": completed, "total": len(universe), "failures": failures}
                write_json(root / "progress.json", state)
                print(f"STOCKS {completed}/{len(universe)}, failed={len(failures)}", flush=True)
    if failures:
        write_json(root / "stock_failures.json", failures)
        raise RuntimeError(f"{len(failures)} symbols incomplete; re-run to resume, production unchanged")


def load_stock_frames(root, universe, dates, master):
    mapping = master[master.board.isin(BOARDS)][KEYS].drop_duplicates()
    ambiguous = mapping.duplicated(["symbol", "tradingDate"], keep=False)
    if ambiguous.any():
        raise ValueError("Ambiguous official board for symbol/date in masterdata")
    historical_boards = mapping.set_index(["symbol", "tradingDate"]).board
    outputs = {}
    for kind in ("ohlcv", "summary"):
        frames = []
        for row in universe.itertuples(index=False):
            records = []
            paths = sorted((root / "raw" / kind / row.board).glob(f"{row.symbol}_page*.json"),
                           key=lambda p: int(p.stem.rsplit("_page", 1)[1]))
            if not paths:
                raise ValueError(f"Missing {kind} checkpoint for {row.symbol}")
            for path in paths:
                envelope = json.loads(path.read_text(encoding="utf-8"))
                if envelope["params"].get("symbol") != row.symbol:
                    raise ValueError("Wrong symbol in raw checkpoint parameters")
                response = envelope["response"]
                if path == paths[0] and isinstance(response, dict):
                    pages = response.get("pagesCount", response.get("pageCount"))
                    if pages is not None and len(paths) != max(1, int(pages)):
                        raise ValueError(f"Incomplete {kind} pagination for {row.symbol}")
                records.extend(response_records(response))
            if not records:
                continue
            df = normalize_dates(pd.DataFrame(records))
            df["symbol"] = df.symbol.astype(str).str.strip().str.upper()
            if not df.symbol.eq(row.symbol).all():
                raise ValueError(f"Wrong symbol returned for {row.symbol}")
            df = df[df.tradingDate.isin(dates)].copy()
            lookup = pd.MultiIndex.from_frame(df[["symbol", "tradingDate"]])
            boards = historical_boards.reindex(lookup).to_numpy()
            df["board"] = pd.Series(boards, index=df.index).fillna(row.board)
            df["board_source"] = np.where(pd.notna(boards), "SSI_MASTERDATA_SAME_DATE", "CURRENT_UNIVERSE_FALLBACK")
            numeric = ["open", "high", "low", "close", "volume", "value"] if kind == "ohlcv" else [
                "priceChange", "priceChangePercentage", "close", "totalMatch", "totalMatchValue"]
            for name in numeric:
                df[name] = pd.to_numeric(df[name], errors="coerce")
                df.loc[~np.isfinite(df[name]), name] = np.nan
            frames.append(df[KEYS + numeric + ["board_source"]])
        if not frames:
            raise ValueError(f"No {kind} observations collected")
        result = pd.concat(frames, ignore_index=True).sort_values(KEYS).reset_index(drop=True)
        financial_fields = [c for c in result if c not in KEYS + ["board_source"]]
        result, duplicates = deduplicate_analysis_records(result, KEYS, financial_fields)
        csv(duplicates, root / "processed" / f"{kind}_duplicate_copies.csv")
        outputs[kind] = result
    mismatch = outputs["ohlcv"][KEYS].merge(outputs["summary"][KEYS], on=KEYS, how="outer", indicator=True)
    mismatch = mismatch[mismatch._merge.ne("both")]
    csv(mismatch, root / "processed/ohlcv_summary_key_mismatches.csv")
    if len(mismatch):
        raise ValueError(f"{len(mismatch)} unmatched OHLCV/Summary keys; inspect staging before promotion")
    return outputs["ohlcv"], outputs["summary"]


def process(root, universe, dates, index_records, master):
    output = root / "processed"
    output.mkdir(parents=True, exist_ok=True)
    ohlcv, summary = load_stock_frames(root, universe, dates, master)
    with redirect_stdout(io.StringIO()):
        panel = prepare_market_data(ohlcv, summary, master)
    daily = calculate_market_indicators(panel)
    if not daily.groupby("board").tradingDate.nunique().eq(len(dates)).all() or len(daily) != 4 * len(dates):
        raise ValueError("Not exactly requested sessions in every board/ALL")
    assert (daily.n_up + daily.n_down + daily.n_flat == daily.n_valid).all()
    assert daily.net_breadth_pct.dropna().between(-100, 100).all()
    # Independent second-moment check for the new cross-sectional dispersion.
    for board, date in daily[["board", "tradingDate"]].itertuples(index=False, name=None):
        rows = panel[panel.tradingDate.eq(date)]
        if board != "ALL":
            rows = rows[rows.board.eq(board)]
        values = rows.return_pct.dropna().to_numpy()
        actual = daily[daily.board.eq(board) & daily.tradingDate.eq(date)].iloc[0]
        if len(values):
            assert np.isclose(actual.return_dispersion_pct ** 2 + actual.ew_return_pct ** 2, np.mean(values ** 2))
    indices, levels = [], []
    for board, code in BOARDS.items():
        frame = normalize_dates(pd.DataFrame(index_records[board]))
        frame = frame[frame.tradingDate.isin(dates)].copy()
        if not frame.symbol.eq(code).all() or frame.tradingDate.duplicated().any() or len(frame) != len(dates):
            raise ValueError(f"Index calendar mismatch for {board}")
        frame["board"], frame["index_symbol"] = board, code
        frame["index_return_pct"] = pd.to_numeric(frame.priceChangePercentage, errors="raise")
        frame["index_points"] = pd.to_numeric(frame.close, errors="raise")
        if not np.isfinite(frame.index_points).all() or not frame.index_points.gt(0).all():
            raise ValueError("Invalid index points")
        frame["source"], frame["source_file"] = "SSI_REST_EOD", f"{dates[0]:%Y-%m-%d}_{dates[-1]:%Y-%m-%d}/{board}_page1.json"
        indices.append(frame[["board", "tradingDate", "index_symbol", "index_return_pct", "index_points"]])
        levels.append(frame[["board", "tradingDate", "index_symbol", "index_points", "source", "source_file"]])
    indices, levels = pd.concat(indices, ignore_index=True), pd.concat(levels, ignore_index=True)
    cfg = RegimeConfig(**json.loads((ROOT / "configs/market_regime.json").read_text(encoding="utf-8")))
    features = prepare_regime_features(daily, panel, indices, cfg)
    regimes = classify_market_regimes(features, cfg)
    view = make_eod_view(daily, regimes, levels, cfg.min_history)
    coverage = panel.groupby("board").agg(n_total=("symbol", "size"), n_valid=("return_pct", "count"))
    coverage.loc["ALL"] = [len(panel), panel.return_pct.notna().sum()]
    coverage["n_unknown"] = coverage.n_total - coverage.n_valid
    coverage["coverage_pct"] = coverage.n_valid / coverage.n_total * 100
    coverage["return_method"] = OFFICIAL_RETURN_METHOD
    vn = levels[levels.board.eq("HOSE")].sort_values("tradingDate").rename(
        columns={"tradingDate": "trading_date", "index_points": "vnindex_points"})
    vn = vn[["trading_date", "vnindex_points", "source", "source_file"]]
    calendar = indices[["board", "tradingDate"]].sort_values(["board", "tradingDate"]).copy()
    calendar["calendar_source"] = "SSI_INDEX_OBSERVED"
    calendar["officially_verified"] = False  # Observed history, not a forecast holiday calendar.
    calendar["previous_session"] = calendar.groupby("board").tradingDate.shift(1)
    vb = vn.merge(daily[daily.board.eq("HOSE")][["tradingDate", "net_breadth_pct", "coverage_pct"]].rename(
        columns={"tradingDate": "trading_date"}), on="trading_date", validate="one_to_one")
    frames = {"market_ohlcv_full.csv": ohlcv, "securities_summary_full.csv": summary,
              "market_stock_daily.csv": panel, "market_indicators_daily.csv": daily,
              "market_index_returns.csv": indices, "market_index_levels_daily.csv": levels,
              "market_regime_features.csv": features, "market_regimes_daily.csv": regimes,
              "market_eod_dashboard.csv": view, "vnindex_daily.csv": vn, "vnindex_net_breadth_daily.csv": vb,
              "trading_calendar.csv": calendar,
              "market_return_coverage.csv": coverage.reset_index(),
              "market_regime_summary.csv": regimes.groupby(["board", "regime", "classification_reason"]).size().rename("sessions").reset_index(),
              "summary_missing_change.csv": summary[summary.priceChange.isna() | summary.priceChangePercentage.isna()]}
    for name, frame in frames.items():
        csv(frame, output / name)
    csv(master, root / "raw/masterdata.csv")
    # Retain methodology details from the current pipeline, update current-dataset counters.
    for name in ("market_indicator_methodology.json", "market_regime_methodology.json"):
        meta_path = ROOT / "data/processed" / name
        metadata = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        if name == "market_indicator_methodology.json":
            metadata.update(rows=len(panel), unknown_rows=int(panel.return_pct.isna().sum()))
        else:
            metadata.update(index_rows_available=int(regimes.index_return_pct.notna().sum()))
        metadata["history_sessions"] = len(dates)
        write_json(output / name, metadata)
    write_json(output / "dashboard_data_manifest.json", {"mode": "EOD", "source": "SSI REST raw securitiesSummary",
               "start_date": str(dates[0].date()), "end_date": str(dates[-1].date()), "sessions": len(dates),
               "rows": len(view), "vnindex_rows": len(vn), "unclassified_count": int(view.regime.eq("UNCLASSIFIED").sum()),
               "labels_preserved": True, "intraday_joined": False})
    report = {"sessions": len(dates), "start_date": str(dates[0].date()), "end_date": str(dates[-1].date()),
              "universe_snapshot_symbols": len(universe), "symbols_with_observations": panel.symbol.nunique(),
              "stock_rows": len(panel), "unknown_rows": int(panel.return_pct.isna().sum()),
              "indicator_rows": len(daily), "index_rows": len(indices), "duplicate_stock_keys": int(panel.duplicated(KEYS).sum()),
              "unmatched_ohlcv_summary_keys": 0, "return_method": OFFICIAL_RETURN_METHOD,
              "return_sources": panel.return_source.value_counts().to_dict(),
              "reference_status": panel.return_validation_status.value_counts().to_dict(),
              "current_universe_board_fallback_rows": int(ohlcv.board_source.eq("CURRENT_UNIVERSE_FALLBACK").sum()),
              "duplicate_analysis_copies_removed": {
                  kind: int(pd.read_csv(output / f"{kind}_duplicate_copies.csv").removed_copies.sum())
                  if (output / f"{kind}_duplicate_copies.csv").exists() else 0
                  for kind in ("ohlcv", "summary")},
              "regime_counts": regimes.regime.value_counts().to_dict(),
              "limitations": ["Current stock-universe snapshot: delisted/historical-only securities may be missing (survivorship bias)",
                              "Historical exchange assigned from same-day SSI masterdata where available; otherwise current-universe board is explicitly flagged",
                              "Coverage denominator is observed stock records, not proven complete historical listing universe",
                              "Daily close/reference basis limitation remains; close never used to fill returns",
                              "250 trading sessions approximate a year, not necessarily an exact calendar year"]}
    write_json(output / "eod_history_quality.json", report)
    return report


def promote(root, plan):
    backup = root / "backup_before_promotion"
    operations = [(p, ROOT / "data/processed" / p.name) for p in (root / "processed").glob("*.csv") if p.name != "ohlcv_summary_key_mismatches.csv"]
    operations += [(p, ROOT / "data/processed" / p.name) for p in (root / "processed").glob("*.json")]
    operations.append((root / "raw/masterdata.csv", ROOT / "data/raw/masterdata.csv"))
    # Back up everything before replacing any active file; resume keeps the original backup.
    manifest = []
    for source, target in operations:
        relative = target.relative_to(ROOT)
        saved = backup / relative
        if target.exists() and not saved.exists():
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, saved)
        manifest.append({"target": str(relative), "staged_sha256": hashlib.sha256(source.read_bytes()).hexdigest()})
    write_json(backup / "manifest.json", manifest)
    try:
        for source, target in operations:
            temporary = target.with_suffix(target.suffix + ".expanding")
            shutil.copy2(source, temporary)
            temporary.replace(target)
    except Exception:
        for _, target in operations:
            saved = backup / target.relative_to(ROOT)
            if saved.exists():
                shutil.copy2(saved, target)
        raise
    destination = ROOT / "data/raw/regime_indices" / f"{plan['start_date']}_{plan['end_date']}"
    destination.mkdir(parents=True, exist_ok=True)
    for source in (root / "raw/indices").glob("*.json"):
        shutil.copy2(source, destination / source.name)
    write_json(ROOT / "configs/eod_history.json", {**plan, "status": "ACTIVE", "staging_run": str(root.relative_to(ROOT))})
    write_json(root / "progress.json", {"stage": "COMPLETE", **plan})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=250)
    parser.add_argument("--end-date", type=str)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--requests-per-second", type=float, default=4)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--process-only", action="store_true", help="Require complete cached raw files, skip stock download loop")
    args = parser.parse_args()
    if args.sessions < 20 or not 1 <= args.workers <= 8:
        parser.error("sessions >= 20 and 1 <= workers <= 8 required")
    load_dotenv(ROOT / ".env")
    now = now_vn()
    latest = now.date() if now.hour >= 16 else now.date() - timedelta(days=1)
    end = pd.Timestamp(args.end_date or latest)
    if end.date() > latest:
        parser.error("Requested end date is not a completed EOD date")
    root = ROOT / "data/eod_runs" / f"{args.sessions}_sessions_{end:%Y-%m-%d}"
    root.mkdir(parents=True, exist_ok=True)
    client = CachedSSI(args.requests_per_second)
    lookback = end - pd.Timedelta(days=int(args.sessions * 1.8) + 30)
    params = {"index": "VNINDEX", "from": lookback.strftime("%Y/%m/%d"), "to": end.strftime("%Y/%m/%d")}
    vn_records = client.pages("/api/v3/data/securitiesSummary", params, root / "raw/indices", "HOSE")
    dates = select_sessions(vn_records, args.sessions, end)
    start, end = dates[0], dates[-1]
    plan = {"sessions": len(dates), "start_date": str(start.date()), "end_date": str(end.date()),
            "trading_dates": [str(d.date()) for d in dates], "calendar_source": "Actual VNINDEX trading dates from SSI"}
    write_json(root / "plan.json", plan)
    print(f"PLAN: {len(dates)} actual sessions, {start:%Y-%m-%d} through {end:%Y-%m-%d}", flush=True)
    if args.plan_only:
        return
    snapshot = root / "raw/stock_universe.csv"
    if not snapshot.exists():
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "data/processed/stock_universe.csv", snapshot)
    universe = pd.read_csv(snapshot)
    universe = universe[universe.board.isin(BOARDS) & universe.stockType.eq("Stock")][["board", "symbol"]].drop_duplicates()
    if universe.symbol.duplicated().any():
        raise ValueError("Ambiguous current stock universe symbols")
    index_records = {"HOSE": vn_records}
    for board, code in BOARDS.items():
        if board != "HOSE":
            index_records[board] = client.pages("/api/v3/data/securitiesSummary",
                {"index": code, "from": lookback.strftime("%Y/%m/%d"), "to": pd.Timestamp(plan["end_date"]).strftime("%Y/%m/%d")},
                root / "raw/indices", board)
    write_json(root / "progress.json", {"stage": "MASTERDATA", **plan})
    print("Downloading official historical reference prices...", flush=True)
    records = client.pages("/api/v3/data/masterdata", {"from": start.strftime("%Y/%m/%d"), "to": end.strftime("%Y/%m/%d")},
                           root / "raw/master_pages", "master", workers=args.workers)
    master = normalize_dates(pd.DataFrame(records))
    if "exchange" in master and "board" not in master:
        master = master.rename(columns={"exchange": "board"})
    master = master[master.tradingDate.isin(dates)].copy()
    for col in ("board", "symbol"):
        master[col] = master[col].astype(str).str.strip().str.upper()
    for col in ("refPrice", "ceiling", "floor"):
        master[col] = pd.to_numeric(master[col], errors="coerce")
    master = master[KEYS + ["ceiling", "floor", "refPrice"]]
    if master.duplicated(KEYS).any():
        raise ValueError("Duplicate historical masterdata keys")
    if not args.process_only:
        collect_stocks(client, universe, start, end, root, args.workers)
    write_json(root / "progress.json", {"stage": "PROCESSING", **plan})
    report = process(root, universe, dates, index_records, master)
    print("VALIDATED:", json.dumps(report, ensure_ascii=False), flush=True)
    promote(root, plan)
    print("COMPLETE: active EOD data updated; previous dataset backed up at", root / "backup_before_promotion", flush=True)


if __name__ == "__main__":
    main()
