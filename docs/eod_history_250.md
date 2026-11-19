# Mở rộng EOD lên đúng 250 phiên SSI

Mục tiêu đã chốt: **250 phiên giao dịch gần nhất**, tương đương khoảng một năm giao dịch, không mặc định bằng 250 ngày làm việc hoặc đúng một năm dương lịch.

SSI trả đủ lịch sử chỉ số để chọn 250 phiên từ **14/11/2025 đến 17/11/2026**. Ngày cuối được lấy sau khi phiên đã kết thúc; ngày nghỉ được loại bằng ngày quan sát thực tế của VNINDEX, không suy đoán từ thứ Hai–thứ Sáu. Lịch HNXINDEX/UPCOMINDEX cũng được kiểm tra đủ cùng bộ ngày.

## Kết quả hoàn thành ngày 17/11/2026

| Nội dung | Kết quả |
| --- | ---: |
| Phiên mỗi sàn và ALL | 250 |
| Mã trong snapshot thu thập | 1.517 |
| Mã có quan sát trong năm | 1.461 |
| Bản ghi mã–phiên | 229.914 |
| Dòng chỉ báo / Market Regime | 1.000 |
| Dòng dữ liệu chỉ số ba sàn | 750 |
| Tỷ lệ thay đổi giá hợp lệ | 227.642 |
| Chưa xác định tỷ lệ thay đổi | 2.272 |
| Coverage theo số bản ghi | 99,0118% |
| Khóa OHLCV–Summary không ghép được | 0 |
| Khóa trùng sau xử lý | 0 |

Coverage HOSE 100%; HNX 98,9290% (547 UNKNOWN); UPCOM 97,9923% (1.725 UNKNOWN). Chưa có trường hợp đủ điều kiện bù tham chiếu trong tập này: 227.642 tỷ lệ hợp lệ đều do SSI cung cấp trực tiếp. Tất cả trường hợp đủ dữ liệu đối chiếu priceChange/refPrice đều khớp trong ngưỡng hiện hành.

SSI trả lặp 20 bản sao Summary có các trường phân tích giống nhau. Chỉ gộp các bản sao tài chính giống nhau, không chọn giữa các giá trị mâu thuẫn; bảng kiểm toán nằm trong `summary_duplicate_copies.csv` và raw được giữ nguyên.

Trong phần ngày trùng bộ cũ: đủ cả 28.236 mã–phiên khi ghép theo mã/ngày; tỷ lệ thay đổi và hướng giá giữ nguyên, 71 trường hợp UNKNOWN cũ vẫn UNKNOWN. Có 57 mã–phiên được sửa sàn từ HOSE sang UPCOM theo masterdata cùng ngày: DSH 11, GDA 20, HIO 26. Do đó chỉ báo theo sàn có thể thay đổi so với cách gán theo sàn hiện tại trước đây; đây là sửa metadata lịch sử có bằng chứng, không phải thay tỷ lệ thay đổi giá.

Bộ cũ 32 phiên đã lưu trong `data/eod_runs/250_sessions_2026-11-17/backup_before_promotion/`. Các validator thị trường, Summary, chỉ báo, Market Regime đều đạt; 67 unit tests đạt. Streamlit AppTest kiểm tra đủ 5 biểu đồ EOD trên bộ mới và khu vực Intraday độc lập. Kết quả khảo sát Dispersion/AAR/Net Breadth 250 phiên đã xuất riêng, không ghi đè khảo sát 32 phiên ban đầu.

## Thu thập và khôi phục

```powershell
.venv\Scripts\python.exe -X utf8 scripts/expand_eod_history.py --sessions 250 --end-date 2026-11-17
```

Chạy lại chính lệnh trên để tiếp tục từ checkpoint. Thư mục tải/staging độc lập: `data/eod_runs/250_sessions_2026-11-17/`. Raw JSON giữ endpoint, tham số và thời điểm lấy, không lưu token. Tiến độ nằm trong `progress.json`. Mặc định 6 worker, giới hạn tổng **4 yêu cầu/giây**, có retry/backoff và xác thực lại khi cần.

Các bước:

1. Chọn đúng 250 phiên từ lịch sử SSI VNINDEX.
2. Tải điểm/tỷ lệ thay đổi ba chỉ số và masterdata tham chiếu lịch sử.
3. Tải OHLCV và securitiesSummary cho 1.517 mã Stock trong snapshot universe hiện tại.
4. Kiểm tra phân trang, khóa, ngày, ghép OHLCV–Summary và công thức chỉ báo trong staging.
5. Tính lại 9 chỉ báo, các cửa sổ MA5/MA20, phân vị quá khứ, Market Regime và dữ liệu dashboard EOD.
6. Sao lưu các file đang sử dụng vào `backup_before_promotion/` rồi mới chuyển bộ mới sang đường dẫn chính. Nếu thay file lỗi, khôi phục các bản cũ từ backup.

Intraday WebSocket, file tick và Task Scheduler **không được dùng hoặc sửa** bởi luồng mở rộng EOD này.

## Phương pháp giữ nguyên

- Nguồn biến động vẫn là `current_reference_fallback`: ưu tiên tỷ lệ SSI, chỉ bù bằng priceChange/refPrice khi hợp lệ; không dùng close/previous_close.
- Trường hợp thiếu vẫn UNKNOWN; số lượng thiếu mới có thể khác 71 vì tập lịch sử lớn hơn. Không ép số lượng thiếu bằng kết quả của tập 32 phiên.
- UNCLASSIFIED giữ nguyên; không tự chuyển thành Sideways. Lịch sử dài hơn cung cấp thêm dữ liệu hiệu chỉnh, nhưng không tự giải quyết việc ALL chưa có benchmark.
- MA5, A/D Line và các đặc trưng theo thời gian được tính lại từ đầu lịch sử mới. A/D Line có thể có mốc khác bộ 32 phiên cũ; đây là hệ quả của mở rộng chuỗi tích lũy, không phải tự thay đổi quy tắc đếm.
- Các ngưỡng Market Regime vẫn theo cấu hình hiện hành; không tự tối ưu lại ngưỡng để có nhiều phiên được gán nhãn.

`configs/eod_history.json` chỉ được ghi ACTIVE sau khi bộ mới đã được xử lý thành công. Các entry point thu thập cũ nhận thêm `--start-date/--end-date` và ưu tiên khoảng ACTIVE, tránh vô tình quay lại 32 phiên do ngày hardcode. Khuyến nghị dùng script mở rộng có staging/checkpoint cho các lần tải lớn.

## Kiểm định sau khi chuyển bộ dữ liệu

```powershell
.venv\Scripts\python.exe -X utf8 scripts/validate_full_market.py
.venv\Scripts\python.exe -X utf8 scripts/validate_full_summary.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_regimes.py
.venv\Scripts\python.exe -X utf8 scripts/build_eod_dashboard_data.py
.venv\Scripts\python.exe -X utf8 scripts/survey_market_indicator_distributions.py
```

Khảo sát mới tự lưu vào `data/processed/dispersion_research/250_sessions/`, giữ nguyên kết quả khảo sát 32 phiên ban đầu. Baseline Dispersion cũ được giữ làm bằng chứng; khi phạm vi ngày khác, không so A/D Line/MA5 theo cách yêu cầu toàn bộ chuỗi mới bằng chuỗi cũ. Công thức Dispersion vẫn được kiểm tra độc lập trên bộ mới.

Kiểm tra không dùng dữ liệu tương lai của Market Regime gồm các unit test và các prefix dữ liệu thực tại ranh giới warm-up, giữa kỳ và cuối kỳ. Báo cáo ghi rõ kiểm tra toàn bộ hay lấy các prefix đại diện; không tuyên bố đã chạy mọi prefix khi chỉ lấy mẫu.

Kết quả bộ dữ liệu mới: xem `data/processed/eod_history_quality.json`, `market_return_coverage.csv`, `dashboard_data_manifest.json` và báo cáo kiểm định. Dashboard đọc các file mới ở cùng đường dẫn chính sau khi promotion hoàn tất.

## Giới hạn cần giữ trong báo cáo đồ án

Tập mã được tải là **snapshot universe hiện tại của dự án**, không phải danh sách niêm yết point-in-time được tái dựng đầy đủ trong cả năm. Có thể thiếu mã đã hủy niêm yết/đổi mã, gây survivorship bias. Khi SSI masterdata xác định được sàn của mã tại từng phiên thì dùng sàn lịch sử đó; khi không xác định được, dùng sàn snapshot hiện tại và ghi cờ `CURRENT_UNIVERSE_FALLBACK` để kiểm tra.

Coverage tính trên các mã–phiên có quan sát, không chứng minh đầy đủ toàn bộ mã từng niêm yết. Không tạo dòng hoặc tỷ lệ giả cho những ngày cổ phiếu không được nguồn trả về. Vấn đề khác cơ sở giá close vẫn được ghi nhận và không dùng close để bù biến động.

Một số file phân tích legacy như `market_enriched.csv`, `market_breadth_daily.csv` và tài liệu khảo sát 32 phiên phản ánh giai đoạn trước; bộ chính thức cho dashboard là `market_stock_daily.csv`, `market_indicators_daily.csv`, `market_regimes_daily.csv` và `market_eod_dashboard.csv`. Không trộn các file legacy với bộ mới khi vẽ hoặc báo cáo.
