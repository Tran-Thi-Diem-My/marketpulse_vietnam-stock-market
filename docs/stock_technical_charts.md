# Biểu đồ kỹ thuật từng cổ phiếu trong Dashboard

Mở **Biểu đồ kỹ thuật** ở thanh bên. Hoặc chọn một cổ phiếu trong bảng giá/bản đồ nhiệt rồi bấm **Mở biểu đồ kỹ thuật** trong bảng chi tiết. Trang mặc định FPT trên HOSE; danh sách chọn mã lấy từ lịch sử OHLCV đã lưu, có phân biệt sàn.

Tính năng chạy trong Dashboard cục bộ hiện tại. Không gọi SSI để lấy thêm dữ liệu, không kết nối WebSocket, không sửa Net Breadth EOD, Market Regime, collector hay dữ liệu gốc. Nếu server đang chạy từ trước khi thêm API này, khởi động lại server một lần. Sau đó thao tác chọn mã/khung thời gian không cần restart.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_dashboard.ps1
```

## Dữ liệu hiện có

Nguồn duy nhất cho nến và chỉ báo: `data/processed/market_ohlcv_full.csv`. Khi triển khai ngày 19/11/2026, file có 229.914 dòng, 1.461 mã phân biệt và tối đa 250 phiên, từ 14/11/2025 đến 17/11/2026. Một mã có thể có lịch sử ở nhiều sàn, nên catalog dùng khóa sàn+mã; không ghép giá qua sàn.

OHLCV giữ nguyên đơn vị VND của nguồn, không chia 1.000. Dự án đã ghi nhận khác biệt giữa close ngày SSI và giá intraday ở một số mẫu; quy tắc điều chỉnh quyền của chuỗi ngày chưa được xác minh. Vì vậy giao diện ghi rõ cơ sở giá này, không trộn `refPrice`, previous close suy diễn, Summary hoặc giá WebSocket 19/11 vào nến ngày. Xem [kiểm tra cơ sở giá](close_fallback_audit.md).

**Đến phiên** giới hạn toàn bộ đầu vào trước khi tính chỉ báo. Để trống để dùng lịch sử đã lưu mới nhất. Chọn mốc sau 17/11 không tạo ra giá cho các ngày chưa thu; tiêu đề vẫn báo ngày dữ liệu cuối thực có. Không tự cập nhật dữ liệu giá từ Internet.

## Nội dung biểu đồ

- Nến OHLC ngày hoặc tuần, màu theo close so với open.
- Khối lượng và trung bình khối lượng 20 nến.
- SMA20, SMA50, SMA200, bật/tắt độc lập.
- Bollinger Bands: SMA20 ± 2 độ lệch chuẩn tổng thể của 20 close.
- RSI14 dùng làm mượt Wilder; khi cả tăng/giảm trung bình bằng 0, quy ước trung tính RSI=50.
- MACD: EMA12−EMA26, Signal EMA9 của MACD, histogram=MACD−Signal.
- ATR14 Wilder hiển thị trong bảng giá trị theo con trỏ.

EMA khởi tạo bằng SMA của đủ số quan sát; MACD bắt đầu sau 26 nến, Signal/histogram sau 34 nến. RSI cần 14 thay đổi close, nên bắt đầu ở nến thứ 15; ATR dùng true range đầu tiên high−low và đủ 14 nến để khởi tạo. Giá trị thiếu/warm-up giữ null, không điền số 0.

Chỉ báo tính trên toàn bộ lịch sử có trước mốc đã chọn rồi mới cắt cửa sổ hiển thị. Chuyển từ 6 tháng sang 1 tháng hoặc zoom không làm tính lại MA từ chỉ 1 tháng. Đây là công thức được mô tả rõ của dự án; không cam kết giống mọi nhà cung cấp ở giai đoạn khởi tạo hoặc khi nguồn giá khác cơ sở.

Nguồn tham khảo công thức: [RSI — TradingView](https://www.tradingview.com/support/solutions/43000502338-relative-strength-index-rsi/), [MACD — TradingView](https://www.tradingview.com/support/solutions/43000502344-moving-average-convergence-divergence-macd-indicator/).

## Chất lượng dữ liệu và nến tuần

Giá phải hữu hạn, dương, volume không âm và `low <= min(open,close) <= max(open,close) <= high`. Bản ghi trùng cùng OHLCV chỉ dùng một lần; trùng xung đột bị giữ thành khoảng trống, không chọn ngẫu nhiên một giá.

Giữa ngày đầu và cuối quan sát của từng mã, một phiên thị trường có trong lịch sử cùng sàn nhưng thiếu dữ liệu mã được giữ thành nến null. Không dựng giá trước khi mã xuất hiện hoặc sau dữ liệu cuối. Nến lỗi/phiên thiếu ngắt đường và reset warm-up, không nối chỉ báo qua khoảng trống. Số nến lỗi, phiên thiếu và bản ghi trùng hiển thị trong mục nguồn dữ liệu.

Nến tuần gom các quan sát thứ Hai–Chủ nhật: open đầu, high lớn nhất, low nhỏ nhất, close cuối, cộng volume. Không dùng ngày sau mốc **Đến phiên**. Tuần ở biên lịch sử chưa đủ được đánh dấu; nến tuần cuối có thể thay đổi khi thêm phiên mới. Tuần có phiên thiếu/lỗi không dựng OHLCV hợp lệ giả.

## Thao tác

Chọn khoảng 1/3/6 tháng hoặc toàn bộ; dùng +/− để zoom, kéo để pan, thanh trượt để dịch cửa sổ. Ctrl hoặc Command + cuộn zoom theo vị trí con trỏ. Phím trái/phải trên biểu đồ xem từng nến. Con trỏ được đồng bộ giữa giá, volume, RSI và MACD.

CSV xuất đúng cửa sổ đang hiển thị, gồm OHLCV và chỉ báo đã tính bằng lịch sử đầy đủ. Giá trị chưa có giữ ô trống. Để xuất toàn bộ, chọn **Toàn bộ** trước khi bấm CSV.

## API và triển khai

- `/api/market/technical/catalog?date=YYYY-MM-DD`: mã/sàn/tên, phạm vi ngày và số phiên đã thu.
- `/api/market/technical/history?board=HOSE&symbol=FPT&timeframe=1d&date=YYYY-MM-DD`: nến, chỉ báo và metadata. Hỗ trợ `1d`/`1w`; date không bắt buộc.
- `src/stock_technical.py`: đọc dữ liệu, kiểm tra chất lượng, gom tuần và chỉ báo nhân quả.
- `scripts/export_stock_technical.py`: bridge JSON chỉ đọc, không xác thực hoặc gọi API tài chính.
- `Dashboard/technicalData.ts`: xác minh đầu vào, gọi Python bằng execFile và cache theo thay đổi file nguồn.
- `StockTechnicalView.tsx`, `StockTechnicalChart.tsx`: giao diện, SVG tương tác, tooltip và CSV; không thêm thư viện biểu đồ hoặc kết nối bên ngoài.

## Kiểm chứng

8 kiểm thử Python cho số học, seed, warm-up, prefix không thay đổi bởi tương lai, phiên thiếu, nến lỗi/trùng và gom tuần. 21 kiểm thử Dashboard gồm validation API, đường chỉ báo không nối qua null và CSV. 2 kịch bản Edge/Playwright trên dữ liệu thật cho FPT/HPG/TCB, API lịch sử, đổi ngày/tuần, cutoff, zoom, tooltip, CSV, màn hình 390px và mở từ bảng chi tiết. Production build và TypeScript đều đạt.

Ảnh kiểm chứng ở `Dashboard/test-results/technical-fpt-desktop.png` và `technical-mobile.png`. Các chỉ báo mô tả đúng chuỗi OHLCV nguồn đã chọn; chưa có dữ liệu hoặc chưa đủ lịch sử thì không tạo tín hiệu giả.
