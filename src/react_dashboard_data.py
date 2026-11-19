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
from src.eod_active import active_base
from src.eod_preview import preview_metadata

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
    indicator_keys = ("net_breadth_pct", "median_return_pct", "ew_return_pct", "ad_ratio", "avg_absolute_return_pct",
                      "return_dispersion_pct", "up_down_value_ratio", "net_breadth_ma5", "ad_line")
    for i, (_, row) in enumerate(scope.iterrows()):
        date = row.tradingDate
        if number(row.index_points) is not None and number(row.net_breadth_pct) is not None:
            charts["indexVsBreadth"].append({"date": date, "vnIndex": number(row.index_points), "netBreadth": number(row.net_breadth_pct)})
        if number(row.index_return_pct) is not None and number(row.ew_return_pct) is not None:
            charts["equalWeightVsIndex"].append({"date": date, "vnIndexReturnPct": number(row.index_return_pct), "equalWeightReturnPct": number(row.ew_return_pct)})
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
    regime = REGIMES.get(latest.regime, "Unclassified")
    tone = "positive" if regime in ("Broad Rally", "Narrow Rally") else "negative" if regime == "Broad Selloff" else "unknown" if regime == "Unclassified" else "neutral"
    latest_foreign = [row for row in stocks if row.get("foreignNetBillion") is not None]
    return {"lastUpdated": day, "sessionStatus": ("XEM TRƯỚC · EOD · " if preview['isPreview'] else "EOD · ") + day, "indices": indices,
        "marketStatus": {"sentimentLabel": "UNCLASSIFIED" if regime == "Unclassified" else regime, "tone": tone,
            "regime": regime, "summaryText": str(latest.regime_explanation)},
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
        "metadata": {**preview, "mode": "EOD", "board": board, "tradingDate": day, "availableDates": dates,
            "benchmarkLabel": INDEX[board][1] if board in INDEX else None,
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
