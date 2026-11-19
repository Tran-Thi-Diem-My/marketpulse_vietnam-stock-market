"""Plotly figures with explicit EOD/Intraday provenance and distinct units."""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

REGIME_COLORS = {"BROAD_RALLY": "#22c55e", "NARROW_RALLY": "#eab308", "BROAD_SELL_OFF": "#ef4444",
                 "CHOPPY": "#a78bfa", "QUIET": "#38bdf8", "UNCLASSIFIED": "#94a3b8"}


def style(fig, title, mode="EOD"):
    fig.update_layout(title=title, template="plotly_dark", height=360,
                      margin=dict(l=30, r=30, t=65, b=25), hovermode="x unified",
                      legend=dict(orientation="h", y=1.15, x=0),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      meta={"data_mode": mode})
    fig.update_xaxes(title="Ngày giao dịch" if mode == "EOD" else "Thời điểm nhận — UTC+7", showgrid=False)
    return fig


def eod_figures(frame, index_name):
    if not frame.data_mode.eq("EOD").all():
        raise ValueError("EOD charts only accept EOD observations")
    data = frame.sort_values("tradingDate")
    dates = data.tradingDate
    combined = make_subplots(specs=[[{"secondary_y": True}]])
    if data.index_points.notna().any():
        combined.add_trace(go.Scatter(x=dates, y=data.index_points, name=f"{index_name} (điểm)",
                                      line=dict(color="#38bdf8", width=2.5), connectgaps=False), secondary_y=False)
    combined.add_trace(go.Bar(x=dates, y=data.net_breadth_pct, name="Net Breadth (%)",
                              marker_color=["#22c55e" if x >= 0 else "#ef4444" for x in data.net_breadth_pct],
                              opacity=.45), secondary_y=True)
    combined.update_yaxes(title_text=f"{index_name} — điểm", secondary_y=False)
    combined.update_yaxes(title_text="Net Breadth — %", secondary_y=True)
    style(combined, f"{index_name} & Net Breadth — EOD")

    comparison = go.Figure()
    comparison.add_trace(go.Scatter(x=dates, y=data.ew_return_pct, name="Equal-Weighted Return (%)",
                                    line=dict(color="#a78bfa", width=2)))
    if data.index_return_pct.notna().any():
        comparison.add_trace(go.Scatter(x=dates, y=data.index_return_pct, name=f"Thay đổi {index_name} (%)",
                                        line=dict(color="#38bdf8", width=2), connectgaps=False))
    comparison.add_hline(y=0, line_dash="dot", line_color="#64748b")
    comparison.update_yaxes(title_text="Tỷ lệ thay đổi giá theo phiên — %")
    style(comparison, "Equal-Weighted Return & chỉ số — EOD")

    ad = go.Figure(go.Scatter(x=dates, y=data.ad_line, name="Cumulative A/D Line",
                              line=dict(color="#38bdf8", width=2), fill="tozeroy"))
    ad.update_yaxes(title_text="Chênh lệch số mã tăng–giảm tích lũy")
    style(ad, "Cumulative A/D Line — EOD")

    value = go.Figure()
    value.add_trace(go.Bar(x=dates, y=data.up_value / 1e9, name="Up Trading Value", marker_color="#22c55e"))
    value.add_trace(go.Bar(x=dates, y=data.down_value / 1e9, name="Down Trading Value", marker_color="#ef4444"))
    value.update_layout(barmode="group")
    value.update_yaxes(title_text="Giá trị khớp lệnh — tỷ đồng")
    style(value, "Up/Down Trading Value — EOD")

    regime = go.Figure()
    for label, color in REGIME_COLORS.items():
        selected = data[data.regime.eq(label)]
        if not selected.empty:
            regime.add_trace(go.Scatter(
                x=selected.tradingDate, y=[1] * len(selected), mode="markers", name=label,
                marker=dict(color=color, symbol="square", size=17),
                customdata=selected[["regime_explanation", "classification_reason"]].fillna("").to_numpy(),
                hovertemplate="%{x|%d/%m/%Y}<br>" + label + "<br>%{customdata[0]}<br>Mã gốc: %{customdata[1]}<extra></extra>"))
    regime.update_yaxes(visible=False)
    style(regime, "Market Regime theo phiên — giữ nguyên UNCLASSIFIED")
    return combined, comparison, ad, value, regime


def intraday_figure(snapshot):
    if snapshot.get("source") != "SSI_WEBSOCKET":
        raise ValueError("Intraday chart requires SSI_WEBSOCKET source")
    series = pd.DataFrame(snapshot["series"])
    fig = go.Figure()
    if not series.empty:
        # Explicitly plot Vietnam receive-clock times, not an invented event timestamp.
        clock = pd.to_datetime(series.received_at).dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)
        fig.add_trace(go.Scatter(x=clock, y=series.index_value, name="VN-Index nhận qua WebSocket",
                                 line=dict(color="#38bdf8", width=2),
                                 customdata=series[["event_time", "received_at"]].fillna("").to_numpy(),
                                 hovertemplate="%{x|%H:%M:%S} UTC+7<br>%{y:.2f} điểm<br>SSI: %{customdata[0]}<br>Nhận: %{customdata[1]}<extra></extra>"))
    fig.update_yaxes(title_text="VN-Index — điểm")
    return style(fig, "VN-Index trong phiên — SSI WebSocket", "INTRADAY")
