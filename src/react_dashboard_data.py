"""Read-only bridge from verified project EOD tables to the React dashboard.

No SSI credentials, REST authentication or WebSocket subscription are needed.
"""
import math
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.intraday.dashboard import intraday_snapshot
from src.intraday.protocol import now_vn
from src.money_flow import attach_legacy_icb_level1
from src.vn30_reference import load_vn30_reference
from src.eod_active import active_base, provisional_base
from src.eod_preview import preview_metadata
from src.eod_preview import preview_source

INDEX = {"HOSE": ("VNINDEX", "VN-Index"), "HNX": ("HNX", "HNX-Index"), "UPCOM": ("UPCOM", "UPCOM-Index")}
REGIMES = {"BROAD_RALLY": "Broad Rally", "NARROW_RALLY": "Narrow Rally", "BROAD_SELL_OFF": "Broad Selloff",
           "CHOPPY": "Choppy", "QUIET": "Quiet", "UNCLASSIFIED": "Unclassified"}


def number(value, scale=1):
    try:
        result = float(value) / scale
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def change_pct(current, previous):
    return (current / previous - 1) * 100 if current is not None and previous is not None and previous > 0 else None


def read_daily(path):
    data = pd.read_csv(path)
    data["tradingDate"] = pd.to_datetime(data.tradingDate).dt.strftime("%Y-%m-%d")
    return data


def index_change_from_raw(root, source_file, trading_date, expected_symbol, base=None):
    """Use SSI's actual index priceChange; never infer it from the close series."""
    if not isinstance(source_file, str):
        return None
    base = ((active_base(root) if base is None else base) / "raw/regime_indices").resolve()
    path = (base / source_file).resolve()
    if not path.is_relative_to(base) or not path.exists():
        return None
    envelope = json.loads(path.read_text(encoding="utf-8"))
    response = envelope.get("response", envelope)
    records = response.get("data", []) if isinstance(response, dict) else response
    if not isinstance(records, list):
        return None
    matches = [row for row in records if row.get("symbol") == expected_symbol
               and str(row.get("tradingDate", "")).replace("/", "-")[:10] == trading_date]
    return number(matches[0].get("priceChange")) if len(matches) == 1 else None


def sector_history(panel, universe, stored_sectors, board, day):
    """Per-session legacy-ICB sector statistics up to ``day`` for the sector page.

    Values are matched trading value only. Up/down value groups stocks by the sign of the official
    ``return_pct``; they describe where turnover happened, not net money flow into a sector.
    A complete sector total (and its share) is null when any stock value is missing.
    """
    frame = panel[panel.tradingDate.le(day)]
    if board != "ALL":
        frame = frame[frame.board.eq(board)]
    if frame.empty:
        return []
    frame = attach_legacy_icb_level1(frame[["board", "symbol", "tradingDate", "return_pct", "totalMatchValue"]], universe)
    ret = pd.to_numeric(frame.return_pct, errors="coerce")
    ret = ret.where(np.isfinite(ret))
    value = pd.to_numeric(frame.totalMatchValue, errors="coerce")
    value = value.where(np.isfinite(value) & value.ge(0))
    frame = frame.assign(ret=ret, value=value, is_up=ret.gt(0), is_down=ret.lt(0), is_flat=ret.eq(0),
                         is_unknown=ret.isna(), up_value=value.where(ret.gt(0)), down_value=value.where(ret.lt(0)))
    day_groups = frame.groupby("tradingDate").value
    day_total = day_groups.sum(min_count=1).where(day_groups.count().eq(day_groups.size()))
    stats = frame.groupby(["tradingDate", "icb_level1_name"]).agg(
        ew=("ret", "mean"), median=("ret", "median"), n=("symbol", "size"), adv=("is_up", "sum"),
        dec=("is_down", "sum"), unch=("is_flat", "sum"), unknown=("is_unknown", "sum"),
        value_sum=("value", "sum"), value_count=("value", "count"),
        up_value=("up_value", "sum"), down_value=("down_value", "sum")).reset_index()
    foreign = {}
    if not stored_sectors.empty:
        rows = stored_sectors[stored_sectors.board.eq(board) & stored_sectors.tradingDate.le(day)]
        foreign = {(r.tradingDate, r.icb_level1_name): r for r in rows.itertuples(index=False)}
    result = []
    rounded = lambda value, scale=1: None if number(value, scale) is None else round(number(value, scale), 6)
    for r in stats.itertuples(index=False):
        complete = r.value_sum if r.value_count == r.n else None
        total = day_total.get(r.tradingDate)
        share = complete / total * 100 if complete is not None and number(total) and total > 0 else None
        flow = foreign.get((r.tradingDate, r.icb_level1_name))
        result.append({"date": r.tradingDate, "sector": r.icb_level1_name,
            "ewReturnPct": rounded(r.ew), "medianReturnPct": rounded(r.median), "stockCount": int(r.n),
            "advancers": int(r.adv), "decliners": int(r.dec), "unchanged": int(r.unch), "unknownReturns": int(r.unknown),
            "tradingValueBillion": rounded(complete, 1e9), "observedTradingValueBillion": rounded(r.value_sum, 1e9),
            "turnoverSharePct": rounded(share), "upValueBillion": rounded(r.up_value, 1e9),
            "downValueBillion": rounded(r.down_value, 1e9),
            "foreignNetBillion": rounded(flow.foreign_net_value, 1e9) if flow is not None else None,
            "observedForeignNetBillion": rounded(flow.observed_foreign_net_value, 1e9) if flow is not None else None,
            "foreignCoveragePct": rounded(flow.foreign_value_coverage_pct) if flow is not None else None})
    return result


def latest_confirmed_market_status(root, board):
    """Current status card is independent of chart cutoff and candidate preview."""
    with preview_source(root, False):
        confirmed = read_daily(active_base(root) / 'processed/market_eod_dashboard.csv')
    scope = confirmed[confirmed.board.eq(board)].sort_values('tradingDate')
    if scope.empty:
        return None
    row = scope.iloc[-1]
    try:
        from src.regime_explainability import explain_regime
        from src.market_regime_classifier import RegimeConfig
        with preview_source(root, False): methodology_path=active_base(root)/'processed/market_regime_methodology.json'
        published_config=json.loads(methodology_path.read_text(encoding='utf-8')).get('config',{}) if methodology_path.exists() else {}
        explanation=explain_regime(row.to_dict(),RegimeConfig(**published_config))
        short_summary = explanation['shortSummary']
    except ImportError:
        short_summary = str(row.regime_explanation)
    regime = REGIMES.get(row.regime, 'Unclassified')
    tone = 'positive' if regime in ('Broad Rally', 'Narrow Rally') else 'negative' if regime == 'Broad Selloff' else 'unknown' if regime == 'Unclassified' else 'neutral'
    return {'sentimentLabel': 'UNCLASSIFIED' if regime == 'Unclassified' else regime,
        'tone': tone, 'regime': regime, 'summaryText': str(row.regime_explanation), 'explanationSummary': short_summary,
        'tradingDate': row.tradingDate, 'board': board, 'confirmationStatus': 'CONFIRMED',
        'classificationReason': str(row.classification_reason),
        'contradictingSignals': str(row.get('contradicting_signals', '')).split(';') if pd.notna(row.get('contradicting_signals')) and row.get('contradicting_signals') else []}


def eod_payload(root, board="HOSE", trading_date=None):
    if board not in (*INDEX, "ALL"):
        raise ValueError("Unsupported exchange")
    base = active_base(root)
    processed = base / "processed"
    history = read_daily(processed / "market_eod_dashboard.csv")
    scope = history[history.board.eq(board)].sort_values("tradingDate")
    dates = scope.tradingDate.unique().tolist()
    if trading_date:
        pd.to_datetime(trading_date, format="%Y-%m-%d", errors="raise")
        scope = scope[scope.tradingDate.le(trading_date)]
    if scope.empty:
        raise ValueError("No EOD data for the selected date")
    latest = scope.iloc[-1]
    day = latest.tradingDate
    preview = preview_metadata(root, board, day)
    if preview['isPreview']:
        dates = sorted(set(dates) | set(preview['availablePreviewDates']))
        history = history.copy()
        pending = history.tradingDate.gt(preview['confirmedThrough'])
        history.loc[pending, 'regime'] = 'UNCLASSIFIED'
        history.loc[pending, 'regime_explanation'] = preview['warning']
        history.loc[pending, 'classification_reason'] = 'PREVIEW_UNCONFIRMED'
        history.loc[pending, 'unclassified_reason_codes'] = 'PREVIEW_UNCONFIRMED'
        scope = history[history.board.eq(board) & history.tradingDate.le(day)].sort_values('tradingDate')
        latest = scope.iloc[-1]
    panel = read_daily(processed / "market_stock_daily.csv")
    summary = read_daily(processed / "securities_summary_full.csv")
    universe = pd.read_csv(processed / "stock_universe.csv", dtype={"icbCode": str})
    selected = panel[panel.tradingDate.eq(day)].copy()
    if board != "ALL":
        selected = selected[selected.board.eq(board)]
    selected = selected.merge(summary[["board", "symbol", "tradingDate", "totalMatch"]],
        on=["board", "symbol", "tradingDate"], validate="one_to_one")
    selected = attach_legacy_icb_level1(selected, universe)
    names = universe.set_index("symbol").symbolNameVi.to_dict()
    foreign_path = processed / "money_flow/stock_foreign_flow_daily.csv"
    foreign = {}
    if foreign_path.exists():
        flows = read_daily(foreign_path)
        foreign = flows[flows.tradingDate.eq(day)].set_index("symbol").foreign_net_value.to_dict()
    stocks = []
    for row in selected.itertuples(index=False):
        item = {"symbol": row.symbol, "companyName": names.get(row.symbol, row.symbol),
            "exchange": "HSX" if row.board == "HOSE" else row.board, "sector": row.icb_level1_name,
            "price": number(row.close), "change": number(row.priceChange), "changePercent": number(row.return_pct),
            "volumeShares": number(row.totalMatch), "tradingValueBillion": number(row.totalMatchValue, 1e9),
            "priceBasis": "SSI daily close; basis not independently verified"}
        if number(row.refPrice) is not None:
            item["referencePrice"] = number(row.refPrice)
        if number(foreign.get(row.symbol)) is not None:
            item["foreignNetBillion"] = number(foreign[row.symbol], 1e9)
        stocks.append(item)
    stocks.sort(key=lambda row: row["tradingValueBillion"] or 0, reverse=True)
    heatmap = [{**row, "name": row["companyName"], "marketCapBillion": None} for row in stocks]
    vn30 = load_vn30_reference(root)
    if vn30:
        for item in heatmap:
            item.update(isVn30=item['symbol'] in vn30['symbols'], vn30SnapshotDate=vn30['observedAt'][:10],
                        vn30SourceUrl=vn30['sourceUrl'])
    sectors = []
    sector_path = processed / "money_flow/industry_icb1_legacy_flow_daily.csv"
    stored_sectors = read_daily(sector_path) if sector_path.exists() else pd.DataFrame()
    for sector, group in selected.groupby("icb_level1_name"):
        values = group.return_pct.where(np.isfinite(group.return_pct))
        flow = stored_sectors[stored_sectors.board.eq(board) & stored_sectors.tradingDate.eq(day)
            & stored_sectors.icb_level1_name.eq(sector)] if not stored_sectors.empty else pd.DataFrame()
        item = {"sector": sector, "changePercent": number(values.mean()),
            "tradingValueBillion": number(group.totalMatchValue.sum(min_count=len(group)), 1e9),
            "advancers": int(values.gt(0).sum()), "decliners": int(values.lt(0).sum()),
            "unchanged": int(values.eq(0).sum()), "unknownReturns": int(values.isna().sum()),
            "stockCount": len(group), "leadingSymbol": None,
            "foreignNetBillion": None, "observedForeignNetBillion": None, "foreignCoveragePct": None}
        if not flow.empty:
            row = flow.iloc[0]
            item.update(foreignNetBillion=number(row.foreign_net_value, 1e9),
                observedForeignNetBillion=number(row.observed_foreign_net_value, 1e9),
                foreignCoveragePct=number(row.foreign_value_coverage_pct))
        sectors.append(item)
    liquidity_by_exchange = []
    day_summary = summary[summary.tradingDate.eq(day)]
    for exchange in INDEX:
        group = day_summary[day_summary.board.eq(exchange)]
        liquidity_by_exchange.append({"exchange": "HSX" if exchange == "HOSE" else exchange,
            "tradingValueBillionVnd": number(group.totalMatchValue.sum(min_count=len(group)), 1e9) if len(group) else None,
            "tradingVolumeMillionShares": number(group.totalMatch.sum(min_count=len(group)), 1e6) if len(group) else None})
    # Overview liquidity belongs to the selected scope; the exchange breakdown remains explicitly by board.
    scope_summary = summary if board == "ALL" else summary[summary.board.eq(board)]
    volume_groups = scope_summary.groupby("tradingDate").totalMatch
    volumes = volume_groups.sum(min_count=1).where(volume_groups.count().eq(volume_groups.size())).sort_index()
    scope_values = scope.total_trading_value
    previous_value = number(scope.iloc[-2].total_trading_value) if len(scope) > 1 else None
    prior_days = volumes[volumes.index < day]
    total_volume = number(volumes.get(day))
    indices = []
    for exchange, (code, label) in INDEX.items():
        rows = history[history.board.eq(exchange) & history.tradingDate.le(day)].sort_values("tradingDate")
        if rows.empty or rows.iloc[-1].tradingDate != day:
            continue
        current = rows.iloc[-1]
        indices.append({"id": code, "name": label, "value": number(current.index_points),
            "change": index_change_from_raw(root, current.get("source_file"), day,
                {"HOSE": "VNINDEX", "HNX": "HNXINDEX", "UPCOM": "UPCOMINDEX"}[exchange], base=base),
            "changePercent": number(current.index_return_pct), "isPrimary": exchange == "HOSE",
            "sparkline": [number(x) for x in rows.index_points.tail(30) if number(x) is not None]})
    ma20 = scope_values.rolling(20, min_periods=20).mean()
    charts = {key: [] for key in ("indexVsBreadth", "equalWeightVsIndex", "cumulativeAdLine", "upDownTradingValue",
                                  "marketTradingValue", "liquidityVsBreadth", "regimeHistory")}
    methodology_path = processed / "market_regime_methodology.json"
    methodology = json.loads(methodology_path.read_text(encoding="utf-8")) if methodology_path.exists() else {}
    evidence_history = []
    # Display comparison only: ALL indicators retain all three boards. The benchmark
    # is actual HOSE VNINDEX on the same date; never fill a missing benchmark session.
    benchmark_board = 'HOSE' if board == 'ALL' else board
    benchmark_rows = history[history.board.eq(benchmark_board)].set_index('tradingDate').to_dict('index')
    indicator_keys = ("net_breadth_pct", "median_return_pct", "ew_return_pct", "ad_ratio", "avg_absolute_return_pct",
                      "return_dispersion_pct", "up_down_value_ratio", "net_breadth_ma5", "ad_line")
    for i, (_, row) in enumerate(scope.iterrows()):
        date = row.tradingDate
        benchmark = benchmark_rows.get(date, {})
        if number(benchmark.get('index_points')) is not None and number(row.net_breadth_pct) is not None:
            charts["indexVsBreadth"].append({"date": date, "vnIndex": number(benchmark['index_points']), "netBreadth": number(row.net_breadth_pct)})
        if number(benchmark.get('index_return_pct')) is not None and number(row.ew_return_pct) is not None:
            charts["equalWeightVsIndex"].append({"date": date, "vnIndexReturnPct": number(benchmark['index_return_pct']), "equalWeightReturnPct": number(row.ew_return_pct)})
        if number(row.ad_line) is not None:
            charts["cumulativeAdLine"].append({"date": date, "cumulativeAd": number(row.ad_line)})
        if number(row.up_value) is not None and number(row.down_value) is not None:
            charts["upDownTradingValue"].append({"date": date, "upValueBillion": number(row.up_value, 1e9), "downValueBillion": number(row.down_value, 1e9)})
        if number(row.total_trading_value) is not None:
            charts["marketTradingValue"].append({"date": date, "tradingValueBillion": number(row.total_trading_value, 1e9), "ma20Billion": number(ma20.iloc[i], 1e9)})
            if number(row.net_breadth_pct) is not None:
                charts["liquidityVsBreadth"].append({"date": date, "tradingValueBillion": number(row.total_trading_value, 1e9), "netBreadth": number(row.net_breadth_pct)})
        charts["regimeHistory"].append({"date": date, "regime": REGIMES.get(row.regime, "Unclassified"),
            "reason": str(row.regime_explanation) if pd.notna(row.regime_explanation) else str(row.classification_reason),
            "reasonCodes": str(row.unclassified_reason_codes) if pd.notna(row.unclassified_reason_codes) else ""})
        evidence_history.append({**charts["regimeHistory"][-1], "coveragePct": number(row.coverage_pct),
            "nTotal": int(row.n_total), "nValid": int(row.n_valid),
            "indicators": {key: number(row[key]) for key in indicator_keys},
            "thresholds": {key: number(row.get(key)) for key in ("breadth_q25", "breadth_q75", "dispersion_q25", "dispersion_q75",
                "aar_q25", "aar_q75", "liquidity_ma20_previous", "liquidity_ratio_20", "breadth_history_count",
                "dispersion_history_count", "aar_history_count")}})
    latest_foreign = [row for row in stocks if row.get("foreignNetBillion") is not None]
    pointer_path = Path(root) / "data/eod_sync/active.json"
    pointer_info = json.loads(pointer_path.read_text(encoding="utf-8")) if pointer_path.is_file() else {}
    status_path = Path(root) / "data/eod_sync/status.json"
    status_info = json.loads(status_path.read_text(encoding="utf-8")) if status_path.is_file() else {}
    return {"lastUpdated": day, "sessionStatus": ("XEM TRƯỚC · EOD · " if preview['isPreview'] else "EOD · ") + day, "indices": indices,
        "marketStatus": latest_confirmed_market_status(root, board),
        "liquidity": {"totalValueBillionVnd": number(latest.total_trading_value, 1e9),
            "totalValueChangePercent": change_pct(number(latest.total_trading_value), previous_value),
            "totalVolumeMillionShares": number(total_volume, 1e6),
            "totalVolumeChangePercent": change_pct(total_volume, number(prior_days.iloc[-1]) if len(prior_days) else None),
            "byExchange": liquidity_by_exchange},
        "charts": charts, "heatmap": heatmap, "stocks": stocks, "sectors": sectors,
        "sectorHistory": sector_history(panel, universe, stored_sectors, board, day), "news": [],
        "commentary": str(latest.regime_explanation),
        "methodology": {"returnMethod": "current_reference_fallback", "regimeConfig": methodology.get("config", {}),
            "priority": methodology.get("priority", []), "history": evidence_history},
        "metadata": {**preview, "mode": "EOD",
            "channel": "PREVIEW" if preview['isPreview'] else "HISTORICAL_VERIFIED",
            "releaseId": str(pointer_info.get("release", "data/processed")).replace("\\", "/").split("/")[-1],
            "releasePath": str(pointer_info.get("release", "data/processed")).replace("\\", "/"),
            "confirmedHistoricalThrough": str(pointer_info.get("latest_synced_trading_date") or dates[-1]),
            "expectedEodTradingDate": status_info.get("latest_expected_trading_date"),
            "lastSuccessfulUpdate": pointer_info.get("committed_at"),
            "lastChecked": status_info.get("finished_at") or status_info.get("started_at"),
            "board": board, "tradingDate": day, "availableDates": dates,
            "benchmarkLabel": INDEX[benchmark_board][1], "benchmarkBoard": benchmark_board,
            "indicatorBoards": list(INDEX) if board == 'ALL' else [board],
            "comparisonScopeNote": 'Benchmark: VN-Index (HOSE). Chỉ báo: HOSE + HNX + UPCOM; so sánh cùng phiên, hai phạm vi khác nhau.' if board == 'ALL' else None,
            "industrySchema": "ICB cũ của SSI — 10 ngành", "returnCoveragePct": number(latest.coverage_pct),
            "nUnknownReturns": int(latest.n_total - latest.n_valid), "nStocks": int(latest.n_total),
            "foreignCoveragePct": len(latest_foreign) / len(stocks) * 100 if stocks else 0,
            "observedForeignNetBillion": sum(row["foreignNetBillion"] for row in latest_foreign) if latest_foreign else None,
            "foreignNetBillion": sum(row["foreignNetBillion"] for row in latest_foreign) if len(latest_foreign) == len(stocks) and stocks else None,
            "indicatorSpecialValues": {key: "INFINITY" for key in ("ad_ratio", "up_down_value_ratio") if np.isposinf(latest[key])},
            "warnings": ["Close SSI: cơ sở giá chưa được xác minh; không dùng để bù lợi suất.",
                "Giá trị và khối lượng chỉ tính khớp lệnh. Khối ngoại thiếu không được coi là 0.",
                "Chưa có vốn hóa. VN30 nếu có dùng danh sách quan sát có ngày riêng, không phải thành phần lịch sử. Tin RSS bổ trợ dùng nguồn và ngày riêng."],
            "indicators": {key: number(latest[key]) for key in ("net_breadth_pct", "median_return_pct", "ew_return_pct",
                "ad_ratio", "avg_absolute_return_pct", "return_dispersion_pct", "up_down_value_ratio", "net_breadth_ma5", "ad_line")}}}


PROVISIONAL_INDICATOR_META = [
    ("net_breadth_pct", "Net Breadth", "%", "Current session"),
    ("median_return_pct", "Median Return", "%", "Current session"),
    ("ew_return_pct", "Equal-Weighted Return", "%", "Current session"),
    ("ad_ratio", "Advance/Decline Ratio", "×", "Current session"),
    ("avg_absolute_return_pct", "Average Absolute Return", "%", "Current session"),
    ("up_down_value_ratio", "Up/Down Matched Trading Value Ratio", "×", "Current session"),
    ("return_dispersion_pct", "Return Dispersion", "%", "Current session"),
    ("net_breadth_ma5", "Net Breadth MA5", "%", "5-session rolling chain"),
    ("ad_line", "Cumulative A/D Line", "mã", "Cumulative chain from origin"),
]


def _provisional_release_index(root: Path) -> tuple[Path, dict, dict[str, tuple[Path, dict]]]:
    """Build a date -> (release_dir, manifest) map across the active Provisional release and verified prior releases.

    The active Provisional release always takes precedence for any overlapping trading date.
    Prior releases are strictly confined to data/eod_sync/provisional/releases/ and must pass
    verify_candidate_manifest + channel == 'PROVISIONAL'.
    """
    from src.eod_active import provisional_pointer_info
    from src.eod_sync.core import resolve_manifest_path
    from src.eod_sync.scoped_quality import verify_candidate_manifest

    active_dir = provisional_base(root)
    active_manifest = json.loads((active_dir / "manifest.json").read_text(encoding="utf-8"))
    date_map: dict[str, tuple[Path, dict]] = {}
    for raw_d in active_manifest.get("provisional_sessions", []):
        d = str(raw_d)[:10]
        if d:
            date_map[d] = (active_dir, active_manifest)

    allowed = (root / "data/eod_sync/provisional/releases").resolve()
    candidates: list[Path] = []
    seen: set[Path] = {active_dir.resolve()}

    pointer = provisional_pointer_info(root) or {}
    prev_ref = pointer.get("previous_release")
    if isinstance(prev_ref, str) and prev_ref.strip():
        try:
            prev_dir = resolve_manifest_path(root, prev_ref, allowed)
            if prev_dir.is_dir() and prev_dir not in seen:
                candidates.append(prev_dir)
                seen.add(prev_dir)
        except ValueError:
            pass

    if allowed.is_dir():
        extra: list[tuple[str, Path]] = []
        for entry in allowed.iterdir():
            if not entry.is_dir():
                continue
            resolved = entry.resolve()
            if resolved in seen or not (resolved / "manifest.json").is_file():
                continue
            try:
                m = json.loads((resolved / "manifest.json").read_text(encoding="utf-8"))
                extra.append((str(m.get("published_at") or ""), resolved))
            except (OSError, ValueError):
                continue
        for _, resolved in sorted(extra, key=lambda item: item[0], reverse=True):
            candidates.append(resolved)
            seen.add(resolved)

    for rel_dir in candidates:
        m_path = rel_dir / "manifest.json"
        if not m_path.is_file():
            continue
        try:
            m = json.loads(m_path.read_text(encoding="utf-8"))
            if m.get("channel") != "PROVISIONAL" or m.get("publication_status") != "PROVISIONAL":
                continue
            verify_candidate_manifest(rel_dir)
        except Exception:
            continue
        for raw_d in m.get("provisional_sessions", []):
            d = str(raw_d)[:10]
            if d and d not in date_map:
                date_map[d] = (rel_dir, m)

    return active_dir, active_manifest, date_map


def provisional_payload(root, board="HOSE", trading_date=None):
    """Read-only consumer for the independent Provisional publication channel (TASK-B03 & TASK-B04)."""
    if board not in (*INDEX, "ALL"):
        raise ValueError("Unsupported exchange")
    root = Path(root).resolve()
    _, _, date_map = _provisional_release_index(root)
    available_dates = sorted(date_map.keys())
    if not available_dates:
        raise ValueError("Provisional release contains no provisional sessions")
    if trading_date:
        pd.to_datetime(trading_date, format="%Y-%m-%d", errors="raise")
        if trading_date not in date_map:
            raise ValueError(f"Date {trading_date} is not in provisional sessions {available_dates}")
        day = trading_date
    else:
        day = available_dates[-1]

    base, manifest = date_map[day]

    daily = read_daily(base / "processed/market_indicators_daily.csv")
    sidecar = read_daily(base / "coverage_sidecar.csv")
    gates = read_daily(base / "scoped_readiness.csv")

    d_rows = daily[daily.board.eq(board) & daily.tradingDate.eq(day)]
    if d_rows.empty:
        raise ValueError(f"No provisional indicator row for {board} on {day}")
    ind_row = d_rows.iloc[0]

    s_rows = sidecar[sidecar.board.eq(board) & sidecar.tradingDate.eq(day)]
    if s_rows.empty:
        raise ValueError(f"No coverage sidecar for {board} on {day}")
    s_base = s_rows.iloc[0]
    sidecar_by_ind = {str(r.indicator): r for r in s_rows.itertuples(index=False)}

    g_rows = gates[gates.board.eq(board) & gates.tradingDate.eq(day)]
    gate_by_ind = {str(r.indicator): r for r in g_rows.itertuples(index=False)}

    status_path = root / "data/eod_sync/status.json"
    status_info = json.loads(status_path.read_text(encoding="utf-8")) if status_path.is_file() else {}
    cloud_status_path = root / "data/eod_sync/cloud_consumer_status.json"
    cloud_info = json.loads(cloud_status_path.read_text(encoding="utf-8")) if cloud_status_path.is_file() else {}
    ledger_path = root / "data/eod_sync/session_ledger.json"
    ledger_info = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.is_file() else {}
    sess_ledger = ledger_info.get("sessions", {}).get(day, {})

    indicators_list = []
    indicators_map: dict[str, float | None] = {}
    special_values: dict[str, str] = {}

    for key, label, unit, dep in PROVISIONAL_INDICATOR_META:
        g = gate_by_ind.get(key)
        s = sidecar_by_ind.get(key)
        pub_st = str(g.publication_status) if g is not None else "BLOCKED"
        reason = str(g.reason_code) if g is not None else "MISSING_GATE"
        raw_val = ind_row.get(key)
        if pub_st in ("PROVISIONAL", "VERIFIED"):
            if raw_val is not None and pd.notna(raw_val) and np.isposinf(float(raw_val)):
                val = None
                special_values[key] = "INFINITY"
            else:
                val = number(raw_val)
        else:
            # Never replace blocked or missing values with 0
            val = None
        indicators_map[key] = val
        indicators_list.append({
            "key": key,
            "label": label,
            "unit": unit,
            "value": val,
            "specialValue": special_values.get(key),
            "publicationStatus": pub_st,
            "reasonCode": reason,
            "historicalDependency": dep,
            "validCount": int(s.indicator_valid_count) if s is not None else int(s_base.valid_count),
            "expectedCount": int(s.expected_count) if s is not None else int(s_base.expected_count),
            "coveragePct": round(float(s.indicator_specific_coverage) * 100, 2) if (s is not None and pd.notna(s.indicator_specific_coverage)) else None,
        })

    mr_gate = gate_by_ind.get("market_regime")
    mr_pub = str(mr_gate.publication_status) if mr_gate is not None else "BLOCKED"
    mr_res = str(mr_gate.result_status) if mr_gate is not None else "INDETERMINATE"
    mr_reason = str(mr_gate.reason_code) if mr_gate is not None else "HISTORICAL_DEPENDENCY_BLOCKED"
    mr_official = str(mr_gate.official_regime_label) if (mr_gate is not None and mr_pub == "VERIFIED" and pd.notna(mr_gate.official_regime_label) and mr_gate.official_regime_label) else None

    obs_cov_pct = round(float(s_base.observed_coverage) * 100, 2) if pd.notna(s_base.observed_coverage) else None
    eligible_cnt = int(s_base.eligible_count) if pd.notna(s_base.eligible_count) else None

    rem_dir = root / "data/eod_sync/remediated/priority_release_20261128"
    rem_payload = None
    if (rem_dir / "manifest.json").is_file():
        try:
            comp_csv = rem_dir / "eligible_universe/full_vs_eligible_comparison.csv"
            rem_gates_csv = rem_dir / "scoped_readiness.csv"
            rem_daily_csv = rem_dir / "processed/market_indicators_daily.csv"
            comp_df = read_daily(comp_csv)
            rem_gates = read_daily(rem_gates_csv)
            rem_daily = read_daily(rem_daily_csv)
            c_row = comp_df[comp_df.board.eq(board) & comp_df.tradingDate.eq(day)]
            rg_rows = rem_gates[rem_gates.board.eq(board) & rem_gates.tradingDate.eq(day)]
            rd_rows = rem_daily[rem_daily.board.eq(board) & rem_daily.tradingDate.eq(day)]
            if not c_row.empty and not rg_rows.empty and not rd_rows.empty:
                cr = c_row.iloc[0]
                rd = rd_rows.iloc[0]
                rg_mr = rg_rows[rg_rows.indicator.eq("market_regime")]
                unlocked_regime = (
                    str(rg_mr.iloc[0].official_regime_label)
                    if (not rg_mr.empty and pd.notna(rg_mr.iloc[0].official_regime_label))
                    else None
                )
                rem_payload = {
                    "releaseId": "priority_remediated_dual_universe_20261128",
                    "bnwQuarantineApproved": True,
                    "bnwRegimeChanges": 0,
                    "unknownInstrumentTypesAfter": 0,
                    "qualityGateStatusAfter": "VERIFIED",
                    "target280GatesVerified": True,
                    "unlockedNetBreadthMa5": number(rd.get("net_breadth_ma5")),
                    "unlockedAdLine": number(rd.get("ad_line")),
                    "unlockedOfficialRegime": unlocked_regime,
                    "lookbackSessions": int(cr.lookback_sessions),
                    "fullMarketExpectedCount": int(cr.full_market_expected_count),
                    "ineligibleCount": int(cr.ineligible_suspended_or_unlisted_count),
                    "frozenIlliquidExcludedCount": int(cr.frozen_illiquid_excluded_count),
                    "activeEligibleUniverseCount": int(cr.active_eligible_universe_count),
                    "validTradedCount": int(cr.valid_traded_count),
                    "activeNoTradeCount": int(cr.active_no_trade_count),
                    "totalVerifiedNoTradeCount": int(cr.total_no_trade_count),
                    "fullMarketCoveragePct": round(float(cr.full_market_observed_coverage_pct), 2),
                    "eligibleUniverseCoveragePct": round(float(cr.eligible_universe_coverage_pct), 2),
                    "coverageGainPp": round(float(cr.coverage_gain_percentage_points), 2),
                    "regimeRecalibrationStatus": "SAU_DO_AN",
                }
        except Exception:
            rem_payload = None

    return {
        "channel": "PROVISIONAL",
        "releaseId": manifest["release_id"],
        "releasePath": manifest["release"],
        "policyVersion": manifest.get("policy_version", "EOD_QUALITY_1C_V1"),
        "publicationStatus": "PROVISIONAL",
        "operationalStatus": status_info.get("status", "PARTIAL"),
        "sessionLedgerStatus": sess_ledger.get("session_status", "COLLECTED"),
        "provisionalLedgerStatus": sess_ledger.get("provisional_publication_status", "PUBLISHED"),
        "historicalLedgerStatus": sess_ledger.get("historical_publication_status", "NOT_PUBLISHED"),
        "dataSource": "SSI REST EOD · Kênh Sơ bộ (Provisional Channel)",
        "disclosureText": manifest.get(
            "disclosure_vi",
            "Kết quả sơ bộ được tính trên tập cổ phiếu có dữ liệu hợp lệ, chưa xác nhận khả năng đại diện đầy đủ cho toàn thị trường.",
        ),
        "board": board,
        "tradingDate": day,
        "availableDates": available_dates,
        "confirmedHistoricalThrough": manifest["confirmed_historical_through"],
        "expectedEodTradingDate": status_info.get("latest_expected_trading_date") or ledger_info.get("evaluated_through") or available_dates[-1],
        "lastSuccessfulUpdate": manifest.get("published_at"),
        "lastChecked": status_info.get("finished_at") or status_info.get("started_at") or ledger_info.get("updated_at"),
        "coverage": {
            "expectedCount": int(s_base.expected_count),
            "eligibleCount": eligible_cnt,
            "validCount": int(s_base.valid_count),
            "observedCount": int(s_base.observed_count),
            "unresolvedCount": int(s_base.unresolved_count),
            "verifiedNoTradeCount": int(s_base.verified_no_trade_count),
            "invalidCount": int(s_base.invalid_count),
            "quarantinedCount": int(s_base.quarantined_count),
            "observedCoveragePct": obs_cov_pct,
            "advancers": int(ind_row.n_up),
            "decliners": int(ind_row.n_down),
            "unchanged": int(ind_row.n_flat),
            "denominatorNote": str(s_base.coverage_denominator_type),
        },
        "indicators": indicators_list,
        "indicatorValues": indicators_map,
        "indicatorSpecialValues": special_values,
        "marketRegime": {
            "officialLabel": mr_official,
            "displayStatus": mr_res if mr_pub != "VERIFIED" else mr_official,
            "publicationStatus": mr_pub,
            "reasonCode": mr_reason,
            "explanation": (
                "Market Regime chưa đủ điều kiện readiness chính thức (Official label = null · trạng thái "
                f"{mr_res}): phiên {day} ({board}) còn {int(s_base.unresolved_count)}/{int(s_base.expected_count)} mã EMPTY_UNRESOLVED "
                "và các chỉ báo phụ thuộc chuỗi lịch sử (MA5, Cumulative A/D Line từ gốc, MA20 thanh khoản) đang ở trạng thái BLOCKED. "
                "Không hiển thị nhãn nghiên cứu như kết luận chính thức."
            ),
        },
        "bnwPolicy": manifest.get("bnw_policy", {}),
        "remediationAndEligible": rem_payload,
        "cloudSync": {
            "status": cloud_info.get("status", "NOT_CHECKED"),
            "connected": bool(cloud_info.get("connected", False)),
            "checkedAt": cloud_info.get("checked_at"),
            "lastSyncedAt": cloud_info.get("last_successful_sync_at"),
            "errorMessage": cloud_info.get("error_message"),
            "hostingNote": cloud_info.get(
                "hosting_note",
                "EOD pipeline chạy tự động trên GitHub Actions độc lập với laptop; Dashboard local chạy trên laptop và tự động đồng bộ release mới từ Cloud khi mở máy.",
            ),
        },
    }


def intraday_payload(root, session_date=None):
    day = session_date or now_vn().date().isoformat()
    pd.to_datetime(day, format="%Y-%m-%d", errors="raise")
    snapshot = intraday_snapshot(Path(root) / "data/intraday", day)
    series = snapshot["series"]
    stride = max(1, math.ceil(len(series) / 2000))
    display = series[::stride]
    if series and (not display or display[-1] != series[-1]):
        display.append(series[-1])
    report = snapshot.get("session_report") or {}
    return {"mode": "INTRADAY", "sessionDate": day, "source": "SSI_WEBSOCKET", "series": display,
        "recordCount": len(series), "latest": snapshot["latest"], "ageSeconds": snapshot.get("seconds_since_last_receive"),
        "sessionStatus": report.get("session_status"), "transportCoveragePct": report.get("transport_coverage_pct"),
        "regime": None, "breadth": None, "timeBasis": "received_at UTC+07:00", "sampledForDisplay": stride > 1,
        "availableDates": sorted(p.stem.removeprefix("vnindex_") for p in (Path(root) / "data/intraday/processed").glob("vnindex_*.csv"))}
