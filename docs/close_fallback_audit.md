# Đối chiếu close và thử nghiệm bỏ fallback — 16/11/2026

**Quyết định sau kiểm tra:** ngày 16/11/2026, đã chọn `current_reference_fallback` làm phương pháp chính thức. Xem [quy tắc hiện hành](reference_price_validation.md). Nội dung bên dưới giữ nguyên bối cảnh và kết quả thử nghiệm trước khi chốt.

Đây là kết quả kiểm tra trước khi quyết định phương pháp. Không thay đổi chính sách tính toán trong `src/market_indicators.py`, không ghi đè các CSV chỉ báo hiện hành. Dữ liệu thử nghiệm được lưu riêng tại `data/processed/close_fallback_audit/`.

## 1. Truy vết close về phản hồi SSI

Chọn hai mã khác nhau có chênh lệch close/tham chiếu lớn nhất trên mỗi sàn. Truy vấn trực tiếp SSI v3 bằng cấu hình sẵn có, lưu nguyên phản hồi thị trường và thời điểm lấy dữ liệu tại `data/raw/close_audit/`. Các nguồn:

- [securitiesSummary](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary): close, priceChange, priceChangePercentage của ngày mẫu.
- [ohlc](https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc): nến ngày và nến 1 phút của cùng mã, cùng ngày. API thực tế yêu cầu timestamp đầy đủ cho truy vấn OHLC; script dùng đầu/cuối ngày.
- [masterdata](https://developers.ssi.com.vn/en/docs/api-reference/data-masterData): lấy đầy đủ các trang theo ngày rồi lọc đúng mã và sàn để đối chiếu refPrice.

Nến phút dùng để đối chiếu là nến cuối cùng có volume > 0 trong ngày; thời điểm thực tế được lưu, không mặc định UPCOM luôn có giao dịch đúng giờ kết thúc phiên. Đây là một quan sát giá riêng từ SSI, khác với phép suy ra đại số `refPrice + priceChange`. Phạm vi giao dịch/lô lẻ của endpoint chưa được xác nhận độc lập.

Đơn vị bảng dưới là đồng. Giá close dạng ngày giống nhau ở cả OHLC ngày, Summary, checkpoint cũ và file processed trong cả sáu mẫu.

| Sàn | Mã | Ngày | close dạng ngày | refPrice | priceChange | Close nến phút cuối có giao dịch | close ngày / close phút |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| HNX | CTP | 02/10/2026 | 6.333,08 | 7.000 | 600 | 7.600 | 0,833300 |
| HNX | TJC | 14/10/2026 | 9.151,37 | 9.700 | 800 | 10.500 | 0,871559 |
| HOSE | GMD | 01/10/2026 | 52.335,95 | 78.100 | 400 | 78.500 | 0,666700 |
| HOSE | TCB | 20/10/2026 | 22.634,465 | 33.250 | 700 | 33.950 | 0,666700 |
| UPCOM | NNT | 12/10/2026 | 26.174,70 | 59.800 | 8.900 | 68.700 | 0,381000 |
| UPCOM | PMJ | 20/10/2026 | 8.764,18 | 13.000 | 1.900 | 14.900 | 0,588200 |

Kết quả 6/6 mẫu:

- close processed bằng close checkpoint và close SSI vừa truy vấn; refPrice lưu cũ bằng refPrice SSI vừa truy vấn.
- Close nến phút cuối bằng `refPrice + priceChange`, và tỷ lệ tính bằng giá nến phút/tham chiếu khớp tỷ lệ SSI trong ngưỡng 0,1 điểm phần trăm.
- Close dạng ngày khác close nến phút. Bộ thu thập hiện tại chỉ chuyển trường số sang numeric, không nhân/chia hệ số giá; chênh lệch đã xuất hiện trong phản hồi SSI trước bước chuẩn hóa.

**Kết luận trong phạm vi mẫu:** chưa thấy lỗi chuẩn hóa làm đổi close; có sự khác biệt cơ sở giá ngay giữa các trường/endpoint của SSI. Các hệ số nhân quan sát được phù hợp với giả thuyết giá ngày đã điều chỉnh, nhưng chưa đủ để xác nhận quy tắc điều chỉnh, sự kiện hay thời điểm hiệu lực. Không tự đổi close hoặc ghi nhận close phút là `ClosePrice` của một API khác.

Chưa đối chiếu trực tiếp cặp `ClosePrice`/`ClosePriceAdjusted` từ DailyStockPrice. [FastConnect v2](https://guide.ssi.com.vn/ssi-products/fastconnect-data/api-specs) yêu cầu consumerID/consumerSecret; môi trường hiện chỉ có cấu hình API v3. Không coi tên trường giữa hai API là tự động tương đương. Việc xác định chính thức close ngày là giá điều chỉnh loại nào vẫn cần nguồn này hoặc giải thích của SSI.

## 2. Kiểm định 8 chỉ báo sau khi bỏ fallback

Giữ nguyên universe, 28.236 mã–phiên, 32 phiên và công thức chỉ báo; chỉ thay nguồn điền tỷ lệ thiếu. Mỗi bộ tạo 128 dòng chỉ báo (HOSE/HNX/UPCOM/ALL). Có ba kịch bản:

1. `current_reference_fallback`: đúng logic hiện hành, ưu tiên tỷ lệ SSI, bù thiếu bằng priceChange/refPrice nếu đủ dữ liệu.
2. `legacy_previous_close_fallback`: tái dựng logic cũ trước lần sửa kiểm định tham chiếu, bù thiếu bằng close/close quan sát trước đó. Đây là phép tái dựng từ cùng dữ liệu đầu vào, không phải bản CSV lịch sử được lưu từ lần chạy cũ.
3. `no_fallback`: chỉ dùng priceChangePercentage hữu hạn. Thiếu tỷ lệ giữ UNKNOWN, loại khỏi tập biến động hợp lệ và báo cáo coverage.

### So với fallback tham chiếu hiện hành

Cả 8 chỉ báo giống nhau trên toàn bộ 128 dòng: hiện không có bản ghi nào được khôi phục bằng priceChange/refPrice. Cả hai kịch bản có 28.165 tỷ lệ SSI hợp lệ và 71 tỷ lệ thiếu. Không thể từ kết quả này kết luận fallback sẽ luôn không ảnh hưởng khi dữ liệu đầu vào thay đổi.

### So với fallback giá đóng cửa trước đây

Logic cũ bù 32 bản ghi (HNX 3, UPCOM 29), tất cả có tỷ lệ bù bằng 0 và bị xếp FLAT. Khi bỏ fallback, số thiếu tăng từ 39 lên 71. HOSE không thay đổi chỉ báo. Kết quả toàn thị trường ALL:

| Chỉ báo | Số phiên đổi / 32 | Độ thay đổi tuyệt đối lớn nhất |
| --- | ---: | ---: |
| Net Breadth | 13 | 0,047360 điểm phần trăm |
| Median Return | 1 | 0,005000 điểm phần trăm |
| Equal-Weighted Return | 13 | 0,001711 điểm phần trăm |
| A/D Ratio | 0 | 0 |
| Average Absolute Return | 13 | 0,010902 điểm phần trăm |
| Up/Down Trading Value ratio | 0 | 0 |
| Net Breadth MA5 | 15 | 0,020583 điểm phần trăm |
| Cumulative A/D Line | 0 | 0 mã tích lũy |

Net Breadth dùng `(n_up - n_down) / n_valid * 100`, nên loại các bản ghi từng bị bù thành FLAT làm thay đổi mẫu số dù tử số giữ nguyên. A/D Ratio và A/D Line không đổi vì số mã UP/DOWN không đổi. Giá trị giao dịch nhóm tăng/giảm không đổi; giá trị nhóm FLAT và phần chưa phân loại phải được đọc cùng báo cáo coverage.

Chi tiết đáng chú ý:

- Net Breadth UPCOM đổi 12 phiên, lớn nhất 0,113852 điểm phần trăm; HNX đổi 3 phiên, lớn nhất 0,056889 điểm phần trăm.
- Median ALL ngày 21/10/2026 đổi từ 0,320% sang 0,325% (trung vị của số lượng quan sát chẵn có thể có ba chữ số thập phân).
- A/D Line cuối kỳ không đổi: ALL −870; HOSE −851; HNX −302; UPCOM +283.

Các kiểm tra cấu trúc đều đạt: UP + DOWN + FLAT = n_valid; n_valid ≤ n_total; Net Breadth và tỷ trọng thanh khoản nằm trong biên hợp lệ; gia số A/D Line bằng n_up − n_down. Đối chiếu bộ current tái tính với CSV production cho kết quả tương đương. Các chênh lệch chỉ báo dùng tolerance số học 1e-10, khác với ngưỡng kiểm định dữ liệu giá 0,1 điểm phần trăm.

## Tái lập và file đầu ra

```powershell
# Tải các phản hồi còn thiếu; giữ snapshot đã tải cùng timestamp gốc.
.venv\Scripts\python.exe -X utf8 scripts/audit_close_and_fallback.py --fetch
# Tính lại và đối chiếu từ snapshot đã lưu, không cần mạng.
.venv\Scripts\python.exe -X utf8 scripts/audit_close_and_fallback.py
```

Trong `data/processed/close_fallback_audit/`:

- `close_source_audit.csv`: bằng chứng truy vết sáu mẫu, giá từ từng nguồn và các cờ đối chiếu.
- `indicators_current_reference_fallback.csv`, `indicators_legacy_previous_close_fallback.csv`, `indicators_no_fallback.csv`: đủ 8 chỉ báo và các trường hỗ trợ cho từng kịch bản.
- `indicator_comparison_detail.csv`, `indicator_comparison_summary.csv`: trước/sau, delta và số phiên đổi theo chỉ báo, sàn, kịch bản.
- `indicator_counts_liquidity_comparison.csv`: thay đổi số mã, coverage và từng nhóm giá trị giao dịch.
- `legacy_fallback_records.csv`: 32 bản ghi được bù theo logic cũ.
- `coverage_comparison.csv`, `stock_no_fallback.csv`: coverage và panel thử nghiệm không bù thiếu.

Các kết quả trên là bằng chứng để lựa chọn phương pháp; chưa thay thế cấu hình tính toán đang dùng.
