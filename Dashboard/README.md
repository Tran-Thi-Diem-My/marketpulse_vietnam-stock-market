# VietPulse Dashboard — React và dữ liệu dự án

Giao diện giữ thiết kế hiện có, kết nối qua Express với CSV trong repository. Mặc định không cần API key, Gemini hoặc gọi lại SSI. Python trong `.venv` chỉ đọc file, không thay đổi pipeline thu thập.

Thanh trạng thái EOD đọc `/api/market/sync-status` mỗi 15 giây, phân biệt ngày kỳ vọng, ngày nhận được và ngày đã xác nhận; báo riêng coverage của HOSE/HNX/UPCOM. Dữ liệu PARTIAL được giữ ở vùng candidate và không thay thế biểu đồ đang dùng. Chỉ bản đủ điều kiện mới đổi con trỏ `data/eod_sync/active.json`. Xem [hướng dẫn đồng bộ](../docs/daily_ohlcv_sync.md) và [nghiệm thu thực tế](../docs/daily_ohlcv_acceptance_2026-11-19.md).

## Chạy trên Windows

Từ root repository:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_dashboard.ps1
```

Hoặc:

```powershell
cd Dashboard
npm.cmd ci
npm.cmd run dev
```

Mở **http://127.0.0.1:3000**. Dùng `npm.cmd` để tránh lỗi chính sách `npm.ps1` của PowerShell. Cần Node.js 24 và `.venv` của dự án. Launcher nhận `-Production` để build và phục vụ bản production. Đây là giao diện cục bộ, chưa xuất bản lên Internet.

## Khi khởi chạy bị trùng cổng

Chỉ mở một server cho mỗi cổng. Giữ cửa sổ terminal chạy server; khi muốn chạy lại, nhấn **Ctrl+C** trong chính cửa sổ đó trước. Nếu dashboard đã hoạt động tại cổng 3000, có thể mở URL hiện có thay vì chạy thêm một bản.

Để chạy ở cổng khác, dùng lệnh này trong thư mục Dashboard (dùng được ở CMD và PowerShell):

```powershell
npm.cmd run dev -- --port 3001
```

Mở `http://127.0.0.1:3001`. Server báo rõ xung đột và thoát khi cổng bận, không tự dừng chương trình đang chiếm cổng. Cấu hình Vite đã dùng `import.meta.dirname`, không cần ẩn cảnh báo bằng biến môi trường.

Kiểm tra npm ngày 18/11/2026 ghi nhận 5 cảnh báo high cùng một chuỗi phụ thuộc qua `picomatch@4.0.7`. [Advisory GHSA-fc5q-39xc-vjpf](https://github.com/advisories/GHSA-fc5q-39xc-vjpf) chưa công bố bản vá; registry hiện cũng trả 4.0.7 là bản mới nhất. Đây là vấn đề riêng với lỗi trùng cổng, chưa được khắc phục. Không dùng `npm audit fix --force` để ép downgrade Vite/plugin; cần theo dõi bản vá tương thích và chạy kiểm thử trước khi nâng cấp.

## Dữ liệu được nối

- **EOD:** 250 phiên từ `market_eod_dashboard.csv`, `market_stock_daily.csv`, `securities_summary_full.csv`, danh mục mã và `money_flow`. Chọn HOSE/HNX/UPCOM/ALL và phiên giao dịch. Các chỉ báo và biểu đồ đọc lịch sử tương ứng.
- **Intraday:** chỉ từ `data/intraday/processed/vnindex_<ngày>.csv`, đọc mới mỗi 15 giây. Không gắn độ rộng EOD hoặc Market Regime realtime. Trục thời gian nhận, UTC+7; ngắt đường tại khoảng cách quan sát quá 5 phút. Lấy mẫu khoảng 2.000 điểm cho biểu đồ, giữ nguyên file và số bản ghi thật.
- **Ngành:** ICB cũ SSI 10 ngành. EW Return theo ngành là trung bình tỷ lệ hợp lệ, không phải chỉ số ngành theo vốn hóa.
- **Khối ngoại:** tổng đầy đủ chỉ hiển thị khi đủ dữ liệu; phần quan sát được và coverage ghi riêng. Không đổi thiếu thành 0.
- **Giá cổ phiếu:** `Close SSI` đúng giá đã lưu, có nhãn cơ sở giá chưa xác minh. Không dùng close/previous_close để bù lợi suất.
- **Regime:** kết quả Python đã kiểm định: Broad Rally, Narrow Rally, Broad Selloff, Choppy, Quiet và UNCLASSIFIED. Lý do chưa phân loại có trong tooltip/nhận định; không tự chuyển sang Sideways.
- **Phương pháp & Mô hình:** năm tab tổng quan, dữ liệu/xử lý, bộ 9 chỉ báo, quy tắc trạng thái và kiến trúc ba tầng. Giữ bố cục giao diện bổ sung của người dùng, nhưng công thức và quy tắc đã đối chiếu với pipeline. Phần bằng chứng đọc chỉ báo, ngưỡng, coverage và lý do của đúng phiên đang chọn; cấu hình lấy từ snapshot phương pháp đã dùng để tạo kết quả EOD, không tự gán mặc định khi thiếu nguồn.
- **Heatmap:** tối đa 18 mã xếp theo giá trị khớp lệnh. Màu là tỷ lệ SSI, xám là thiếu tỷ lệ. Có bộ lọc VN30 từ danh sách quan sát tại Vietstock ngày 18/11/2026, kèm nguồn/ngày và số mã có dữ liệu. Đây không phải thành phần VN30 lịch sử; chưa có vốn hóa. Xem [danh sách tham chiếu VN30](../docs/vn30_reference.md).
- **Tin tức:** RSS CafeF và Vietstock, lưu SQLite độc lập với SSI. Có ngày tin UTC+7, bộ lọc nguồn/chủ đề/mã và liên kết bài gốc. Xem [module tin tức](../docs/market_news.md) để biết lịch thu thập và giới hạn điểm xếp hạng.

Ảnh tin lấy từ RSS/Open Graph của đúng bài và kiểm tra ở backend bằng Pillow (`requirements-news.txt`). Server chạy tác vụ ảnh sau bước lưu RSS; không crawl khi mở trang. Card có ảnh 16:9, skeleton/lazy loading và SVG mặc định khi ảnh không hợp lệ hoặc không tải được. Nhấn ảnh/tiêu đề mở bài gốc, nút “Xem trích đoạn” mở preview. Nguồn ảnh hiển thị trên media; không lưu tệp ảnh của bên thứ ba.

ALL chưa có benchmark nên hai biểu đồ so sánh chỉ số để trống có giải thích. HOSE đi với VN-Index, HNX với HNX-Index và UPCOM với UPCOM-Index. Thẻ thanh khoản tổng theo phạm vi chọn; ba dòng sàn ghi rõ từng sàn. Giá trị/khối lượng chỉ tính khớp lệnh, không bao gồm thỏa thuận; đơn vị tiền theo quy ước VND của SSI.

## Kết nối và kiểm tra

`server.ts → localData.ts → scripts/export_react_dashboard.py → src/react_dashboard_data.py → CSV`.

Không xuất `.env`, key SSI hoặc raw message ra client. Cache kiểm tra thời gian sửa file và gộp request trùng đang xử lý. Khi pipeline EOD cập nhật CSV, lần đọc tiếp theo tự nạp lại. Collector WebSocket chạy độc lập.

```text
GET /api/market/health
GET /api/market/overview?board=HOSE&date=2026-11-17
GET /api/market/intraday?date=2026-11-18
```

Giữ tính năng snapshot thủ công: chỉ ở bộ nhớ, có nhãn nguồn riêng; xóa sẽ quay lại dữ liệu repository/API. `VIETPULSE_MARKET_API_URL` là tùy chọn và ưu tiên hơn repository khi được đặt; để trống nếu dùng dữ liệu dự án. `VIETPULSE_PYTHON` có thể chỉ định Python khác; mặc định lấy `.venv` của repository. Không dùng `vite preview` làm backend vì không có API Express.

```powershell
npm.cmd run lint
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
```

E2E dùng Edge headless trên Windows, kiểm tra dữ liệu thật, bộ lọc, EOD/Intraday, cổ phiếu, ngành và màn hình di động. Từ root chạy `.venv\Scripts\python.exe -m unittest discover -s tests -q` để kiểm tra Python. Dữ liệu giả chỉ nằm trong fixtures kiểm thử, không xuất làm số liệu thị trường.

Kiểm thử trình duyệt dùng cổng riêng **3100**, tự dừng khi chạy xong và không dùng chung server của người dùng ở 3000. Có thể đổi qua `VIETPULSE_TEST_PORT`.

## Cấu trúc sau khi hợp nhất giao diện

Chỉ giữ **`Dashboard/`** làm thư mục giao diện chính. Trang bổ sung nằm ở `src/components/views/MethodologyView.tsx`; nội dung công thức/quy tắc nằm ở `src/lib/methodologyContent.ts`, phần bằng chứng phiên ở `src/components/MethodologySessionEvidence.tsx`.

Bản xuất giao diện trùng `dashboard_added _function/`, metadata AI Studio và ảnh thiết kế không được mã nguồn tham chiếu được dọn sau kiểm thử. Bản sao lưu nguyên gốc có kiểm tra SHA-256 tại `report/dashboard_merge_backup_20261118_162142.zip` và manifest JSON cùng tên. Giữ `node_modules` để chạy ngay, `package-lock.json` để tái lập dependencies và `dist` cho bản production. `test-results/` là đầu ra kiểm thử có thể tạo lại, không phải thành phần runtime.

Sau khi cập nhật mã server hoặc Python adapter, dừng server cũ bằng Ctrl+C rồi chạy lại `npm.cmd run dev` để nạp giao diện và dữ liệu mới.
# Biểu đồ kỹ thuật từng mã

Mục **Biểu đồ kỹ thuật** đọc OHLCV đã thu, có nến ngày/tuần, volume, SMA20/50/200, Bollinger, RSI14, MACD, ATR14, zoom/pan và CSV. Có thể mở trực tiếp từ bảng chi tiết cổ phiếu. Xem [nguồn dữ liệu, công thức và cách dùng](../docs/stock_technical_charts.md). Khi bổ sung API mới, restart server đang chạy một lần.

