"""Local Market Pulse dashboard. EOD and WebSocket intraday remain separate."""
from pathlib import Path
import json

import pandas as pd
import streamlit as st

from src.dashboard_charts import eod_figures, intraday_figure
from src.intraday.dashboard import intraday_snapshot
from src.intraday.protocol import now_vn
from src.eod_active import processed_dir

ROOT = Path(__file__).resolve().parent
PROCESSED = processed_dir(ROOT)
INDEX_NAMES = {"HOSE": "VN-Index", "HNX": "HNX-Index", "UPCOM": "UPCOM-Index", "ALL": "Toàn thị trường (không có benchmark)"}

st.set_page_config(page_title="Market Pulse Việt Nam", page_icon="📈", layout="wide")
st.title("Nhịp thị trường Việt Nam")
st.caption("Độ rộng · Thanh khoản · Trạng thái thị trường")
mode = st.radio("Nguồn dữ liệu", ["EOD — Theo phiên", "Intraday — SSI WebSocket"], horizontal=True)


def show_eod():
    path = PROCESSED / "market_eod_dashboard.csv"
    if not path.exists():
        st.info("Chưa có dữ liệu EOD cho dashboard. Chạy scripts/build_eod_dashboard_data.py trước.")
        return
    data = pd.read_csv(path, parse_dates=["tradingDate"])
    if not data.data_mode.eq("EOD").all():
        st.error("Nguồn EOD không hợp lệ; không hiển thị dữ liệu trộn với Intraday.")
        return
    st.info(f"EOD · Dữ liệu cuối phiên {data.tradingDate.min():%d/%m/%Y}–{data.tradingDate.max():%d/%m/%Y}. Không phải độ rộng hoặc Market Regime realtime.")
    board = st.selectbox("Phạm vi thị trường", ["HOSE", "HNX", "UPCOM", "ALL"])
    selected = data[data.board.eq(board)].sort_values("tradingDate")
    date_range = st.date_input("Khoảng ngày giao dịch", value=(selected.tradingDate.min().date(), selected.tradingDate.max().date()),
                               min_value=data.tradingDate.min().date(), max_value=data.tradingDate.max().date())
    if len(date_range) != 2:
        st.info("Chọn ngày bắt đầu và ngày kết thúc.")
        return
    selected = selected[selected.tradingDate.between(pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1]))]
    if selected.empty:
        st.info("Không có phiên giao dịch trong khoảng đã chọn.")
        return
    last = selected.iloc[-1]
    columns = st.columns(4)
    columns[0].metric("Phiên EOD gần nhất", last.tradingDate.strftime("%d/%m/%Y"))
    columns[1].metric("Net Breadth cuối phiên", f"{last.net_breadth_pct:.2f}%")
    columns[2].metric("Coverage phiên gần nhất", f"{last.coverage_pct:.2f}%")
    columns[3].metric("Market Regime theo ngày", str(last.regime))
    if board == "ALL":
        st.warning("ALL chưa chọn chỉ số đại diện. Không ghép VN-Index HOSE với ALL như thể đó là benchmark toàn thị trường.")
    figures = eod_figures(selected, INDEX_NAMES[board])
    st.plotly_chart(figures[0], width="stretch", key="eod_index_breadth")
    st.plotly_chart(figures[1], width="stretch", key="eod_ew_index")
    st.caption("So sánh cùng đơn vị % thay đổi giá theo phiên; không mặc nhiên là tổng lợi suất đã điều chỉnh cổ tức.")
    left, right = st.columns(2)
    with left:
        st.plotly_chart(figures[2], width="stretch", key="eod_ad")
        st.caption("A/D Line tích lũy từ đầu lịch sử dữ liệu, không khởi động lại khi đổi khoảng lọc.")
    with right:
        st.plotly_chart(figures[3], width="stretch", key="eod_values")
    st.plotly_chart(figures[4], width="stretch", key="eod_regimes")
    unknown = selected[selected.regime.eq("UNCLASSIFIED")].copy()
    st.subheader("Các phiên UNCLASSIFIED và lý do")
    st.caption("Giữ nguyên nhãn. Thiếu lịch sử, không khớp quy tắc và thiếu chỉ số đại diện là các nguyên nhân khác nhau; một phiên có thể có nhiều nguyên nhân thiếu dữ liệu.")
    if unknown.empty:
        st.success("Không có phiên UNCLASSIFIED trong phạm vi đã chọn.")
    else:
        st.dataframe(unknown[["tradingDate", "regime", "regime_explanation", "classification_reason", "unclassified_reason_codes"]],
                     hide_index=True, width="stretch")
    with st.expander("Dữ liệu EOD và nguồn đối chiếu"):
        st.dataframe(selected[["tradingDate", "board", "index_points", "index_return_pct", "net_breadth_pct", "ew_return_pct", "regime", "regime_explanation", "data_source", "source_file"]],
                     hide_index=True, width="stretch")
        st.download_button("Tải CSV EOD đã lọc", selected.to_csv(index=False).encode("utf-8-sig"),
                            file_name=f"marketpulse_eod_{board.lower()}.csv", mime="text/csv")


@st.fragment(run_every="15s")
def show_intraday():
    st.info("INTRADAY · Chỉ đọc dữ liệu SSI WebSocket đã nhận và lưu. Không có Net Breadth EOD hoặc Market Regime theo ngày trong khu vực này.")
    session_date = st.date_input("Ngày thu thập WebSocket", value=now_vn().date(), key="intraday_date")
    snapshot = intraday_snapshot(ROOT / "data/intraday", session_date)
    latest, report = snapshot["latest"], snapshot["session_report"]
    if latest is None:
        st.warning("Chưa có bản ghi giá VN-Index WebSocket hợp lệ cho ngày này. Không thay thế bằng dữ liệu REST hoặc EOD.")
    else:
        cols = st.columns(3)
        cols[0].metric("VN-Index nhận gần nhất", f"{latest['index_value']:,.2f} điểm")
        cols[1].metric("Thời điểm nhận — UTC+7", latest["received_at"])
        cols[2].metric("Bản ghi giá đã lưu", len(snapshot["series"]))
        st.caption("Thời điểm sự kiện SSI: " + str(latest["event_time"] or "SSI không cung cấp") +
                   f" · Đã {snapshot.get('seconds_since_last_receive', 0):.0f} giây từ lần nhận gần nhất. Tuổi dữ liệu không tự chứng minh mất kết nối.")
        st.plotly_chart(intraday_figure(snapshot), width="stretch", key="intraday_index")
    if report:
        st.caption("Báo cáo collector cập nhật: " + report["generated_at"] + " · Trạng thái: " + report["session_status"])
        with st.expander("Nghiệm thu và báo cáo phiên WebSocket"):
            st.json({"acceptance": report["acceptance"], "valid_records": report["valid_records"],
                     "raw_frames_including_controls": report["raw_messages"], "reconnect_count": report["reconnect_count"]})
    st.caption("Màn hình đọc lại file mỗi 15 giây khi đang mở; collector chạy độc lập, không gọi thêm REST từ dashboard.")


if mode == "EOD — Theo phiên":
    show_eod()
else:
    show_intraday()
