# Dashboard: tách EOD và Intraday

## Hai tab phân tích EOD

Các màn hình phân tích EOD dùng hai tab ngang có chiều rộng bằng nhau:
**Verified Analytics** (mặc định) và **Provisional Analytics**. Chỉ nội dung tab đang
chọn được hiển thị. Mỗi kênh giữ phạm vi/ngày riêng khi chuyển qua lại; tab Provisional
không hiển thị biểu đồ, kết quả tìm kiếm hay trạng thái của Historical như dữ liệu sơ bộ.

Verified giữ lịch sử đã công bố và cảnh báo chất lượng legacy. Provisional giữ coverage,
missingness, release ID và các chỉ báo/Market Regime BLOCKED. Khi nguồn Provisional lỗi,
hiển thị lỗi tại kênh đó, không thay bằng nội dung Verified. Hai tab hỗ trợ phím mũi tên,
Home/End và vẫn nằm cùng hàng trên mobile; phần mô tả được rút gọn để vừa màn hình.

Bộ chọn **Đã xác nhận / Xem trước** và banner preview cũ đã được bỏ khỏi Dashboard.
Người dùng chọn luồng dữ liệu qua hai tab Verified và Provisional; biểu đồ kỹ thuật
dùng lịch sử đã công bố. API preview vẫn được giữ cho kiểm tra dữ liệu lưu và replay.
Intraday, tin tức và giải thích regime tiếp tục dùng các màn hình riêng. Thay đổi này
chỉ ở UI, không sửa pipeline/gate.

## Tương tác VN-Index Intraday

Biểu đồ **VN-Index Intraday** hỗ trợ tooltip khi rê chuột/chạm, kèm đường dóng và
điểm quan sát đang chọn. Tooltip lấy giá trị từ bản ghi hiển thị gần nhất theo thời
điểm nhận, ghi riêng giờ nhận và giờ sự kiện SSI (UTC+7). Khoảng trống trên 5 phút
được báo thiếu bản ghi, không nội suy giá. Có thể dùng ←/→ và Home/End khi focus
biểu đồ; thao tác chạm giữ tooltip sau khi nhấc tay. Dữ liệu collector được giữ nguyên.

## Bổ sung chuỗi điểm chỉ số

`scripts/build_eod_dashboard_data.py` chạy **offline** từ snapshot REST SSI hiện có trong `data/raw/regime_indices/`. Script kiểm tra endpoint, mã chỉ số, khóa ngày/sàn, giá trị điểm dương hữu hạn và xung đột giữa các snapshot; không lấy dữ liệu từ WebSocket, không suy ngược điểm chỉ số từ tỷ lệ thay đổi và không forward-fill ngày thiếu.

Chỉ dùng các ngày có trong bộ chỉ báo EOD. File xuất:

- `market_index_returns.csv`: giữ các tỷ lệ hiện có, bổ sung `index_points`; collector REST được cập nhật để giữ cột này ở lần chạy sau.
- `market_index_levels_daily.csv`: điểm chỉ số ba sàn, nguồn và file raw đối chiếu.
- `vnindex_daily.csv`: chuỗi **trading_date → vnindex_points**, kèm nguồn.
- `vnindex_net_breadth_daily.csv`: điểm VN-Index ghép 1–1 với Net Breadth **HOSE** theo trading_date.
- `market_eod_dashboard.csv`: bộ dữ liệu chỉ dành cho 5 biểu đồ EOD.
- `dashboard_data_manifest.json`: phạm vi phiên, số dòng và lý do UNCLASSIFIED.

Hiện có đủ **250 phiên 14/11/2025–17/11/2026**, ghép đủ 250 phiên HOSE. Bộ 32 phiên ban đầu đã được sao lưu khi [mở rộng lịch sử](eod_history_250.md). Chỉ số đại diện là VNINDEX/HOSE, HNXINDEX/HNX, UPCOMINDEX/UPCOM. ALL không được tự gán VN-Index.

## Giữ nguyên UNCLASSIFIED và giải thích lý do

Không đổi nhãn hoặc điều kiện phân loại. Dashboard giữ cả `regime`, `classification_reason` gốc và bổ sung `unclassified_reason_codes`, `regime_explanation` ở lớp hiển thị:

| Mã giải thích | Ý nghĩa |
| --- | --- |
| INSUFFICIENT_HISTORY | Chưa đủ lịch sử hợp lệ để hiệu chỉnh ngưỡng/MA20 cần thiết |
| NO_RULE_MATCH | Các điều kiện đánh giá được nhưng không khớp bộ quy tắc |
| MISSING_INDEX | Thiếu đầu vào chỉ số trong bộ tính Market Regime; bộ lịch sử ALL hiện có vẫn giữ kết quả đã tính |
| DATA_QUALITY | Không đạt kiểm tra chất lượng |
| MISSING_FEATURES | Thiếu đặc trưng hoặc quy tắc ưu tiên chưa đánh giá được |
| MISSING_CLASSIFICATION | Chưa có kết quả phân loại của phiên |

Một phiên có thể có đồng thời INSUFFICIENT_HISTORY và MISSING_INDEX. Không ép mọi trường hợp thành một trong hai nguyên nhân đầu. Ở bộ 32 phiên ban đầu, cả 74 nhãn UNCLASSIFIED đã được giữ nguyên. Sau mở rộng 250 phiên và tính lại trên lịch sử mới, có **459 dòng UNCLASSIFIED trong 1.000 dòng sàn–phiên**; xem số lượng từng lý do hiện hành trong `dashboard_data_manifest.json`. Dashboard giữ nhãn do classifier trả về, hiển thị lý do ở bảng và tooltip timeline; không đổi thành Sideways.

## Hai khu vực dữ liệu độc lập

| Nội dung | EOD — Theo phiên | Intraday — SSI WebSocket |
| --- | --- | --- |
| Nguồn | Bộ dữ liệu lịch sử SSI REST sau xử lý | File do collector SSI WebSocket ghi |
| Thời gian | tradingDate / ngày giao dịch | receive time và event time nếu SSI cung cấp |
| Biểu đồ | 5 biểu đồ theo phiên | VN-Index trong phiên |
| Breadth | Cuối phiên theo cùng ngày | Chưa có breadth realtime |
| Market Regime | Kết quả theo phiên, giữ UNCLASSIFIED | Chưa có Market Regime realtime |
| Cập nhật | Sau khi ETL EOD tạo lại dữ liệu; đọc lại khi mở/lọc trang | Đọc file WebSocket mỗi 15 giây khi màn hình mở |

Không nối điểm intraday với Net Breadth EOD hoặc dùng ngày EOD gần nhất để thay cho breadth của thời điểm hiện tại. Dashboard không gọi API, không xác thực lại SSI và không can thiệp collector đang chạy.

Biểu đồ đầu có hai trục: **trái là điểm chỉ số**, **phải là Net Breadth (%)**, ghép đúng sàn/ngày. So sánh EW với chỉ số dùng hai tỷ lệ thay đổi giá theo phiên cùng đơn vị %, không đặt EW (%) cạnh điểm chỉ số như cùng thang đo và không diễn giải là total return.

A/D Line giữ mốc tích lũy ban đầu ngay cả khi người dùng lọc khoảng ngày. Up/Down Trading Value là giá trị khớp lệnh, hiển thị tỷ đồng. ALL dùng **VN-Index (HOSE) làm benchmark tham chiếu**, còn Net Breadth, EW Return và các chỉ báo ALL vẫn gộp **HOSE + HNX + UPCOM**. Đây không phải chỉ số tổng hợp ba sàn. Cùng ánh xạ theo đúng ngày được dùng ở biểu đồ và pipeline phân loại; benchmark thiếu không được điền từ phiên trước. Kết quả phân loại được tính lại bằng nguyên ngưỡng và thứ tự quy tắc, lưu ở phiên bản dẫn xuất riêng; dữ liệu gốc được giữ nguyên. Ô trạng thái luôn lấy phiên xác nhận mới nhất của phạm vi đang chọn và hiển thị tín hiệu xác nhận trái chiều nếu có. Quiet mô tả biên độ/thanh khoản thấp tương đối, không đảm bảo hướng thị trường trung tính. Xem [báo cáo bốn ưu tiên](../report/market_regime_review_20261119.md).

Intraday dùng trục thời gian **nhận** theo UTC+7, tooltip giữ riêng event time SSI; không tạo event time khi thiếu. Giá trị gần nhất luôn kèm timestamp/tuổi dữ liệu. Nếu không có dữ liệu thì hiển thị trạng thái trống; không thay bằng dữ liệu EOD, REST hoặc giá giả. Tuổi dữ liệu lớn không tự được coi là mất kết nối.

## Chạy cục bộ

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.venv\Scripts\python.exe -X utf8 scripts/build_eod_dashboard_data.py
.venv\Scripts\python.exe -m streamlit run app.py
```

Mở `http://127.0.0.1:8501`. Mặc định chỉ bind loopback, không công khai dữ liệu SSI lên hosting. Giao diện dùng radio chọn EOD hoặc Intraday, mỗi lần chỉ thực thi nhánh đọc nguồn tương ứng. Intraday hiển thị ngay cả khi EOD chưa có file và ngược lại.

Khi cập nhật lịch sử, chạy pipeline REST/chỉ báo/phân loại hiện hành rồi chạy lại `build_eod_dashboard_data.py`. Không cần build EOD lại để nhận tick Intraday mới.

## Kiểm tra

Unit tests kiểm tra ghép đúng ngày/sàn, không bù ngày thiếu, không gán VN-Index cho ALL, từ chối xung đột raw, giữ nhãn/lý do, đúng hai trục và không đổi nguồn EOD/Intraday. Kiểm tra ứng dụng bằng Streamlit AppTest chạy cả hai khu vực và đổi phạm vi ALL; đây là kiểm tra ứng dụng, không thay cho kiểm tra hiển thị trực tiếp trên trình duyệt.
