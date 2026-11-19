# Bàn giao collector trước phiên 17/11/2026

Ngày kiểm tra: 16/11/2026, múi giờ Việt Nam.

## Trạng thái thực tế

- Đã kiểm tra cấu trúc repository trước khi tạo/sửa file; pipeline REST và mã tính toán chỉ báo không bị thay đổi bởi module WebSocket.
- AC-01: **đạt** trong kết nối SSI thật bằng cấu hình hiện có.
- AC-02: **đạt**: server trả `SUBSCRIBE / DATA / status=ok` cho yêu cầu chỉ có `trade.index.VNINDEX`.
- AC-03–05: **chờ tick giá thực tế**. Các probe ngoài phiên chỉ có ACK/heartbeat; chưa có record giá để chứng minh raw/processed/timestamp của dữ liệu chỉ số. Các khả năng này đã được kiểm thử bằng fixtures riêng, không được tính thành dữ liệu production hay nghiệm thu dữ liệu thật.
- Đã thử ngắt kết nối thật có kiểm soát: 1 lần reconnect, 2 lần subscription được xác nhận. Socket cuối probe đã đóng sạch.
- **52 unit tests đạt**, gồm 33 test có trước và 19 test WebSocket; validation Tầng 1/Tầng 2 hiện hành vẫn đạt, 71 mã–phiên thiếu giữ nguyên.

## Lịch đã đăng ký

Tên task: `MarketPulse-VNINDEX-WebSocket`.

- Trạng thái kiểm tra: **Ready**.
- Lần chạy tiếp theo: **17/11/2026 08:55:00 UTC+7**.
- Có trigger khi đăng nhập để bắt đầu muộn nếu cần; có giới hạn một tiến trình và retry khi tiến trình lỗi.
- Collector tự dừng lúc 15:05; không ép kill làm cơ chế dừng chính.
- Calendar cho phép 17/11, bỏ cuối tuần và 24/11; hiện được giới hạn tới 30/11/2026.

Bằng chứng máy tại `data/intraday/reports/task_registration.json`. Cần bật laptop, đăng nhập Windows và giữ máy không Sleep, có Internet trong phiên. Không cần mở VS Code. Task đã đăng ký không đồng nghĩa đã nghiệm thu tự chạy cả phiên; cần xem bằng chứng ngày 17/11 sau khi vận hành.

## Kiểm tra trong phiên đầu

```powershell
.venv\Scripts\python.exe -X utf8 scripts/inspect_vnindex_session.py --date 2026-11-17
```

Xem `data/intraday/raw/vnindex_2026-11-17.jsonl`, `processed/vnindex_2026-11-17.csv`, `reports/session_2026-11-17.json` và `logs/websocket_2026-11-17.log`. AC-03 chỉ đạt khi valid_records > 0 từ dữ liệu chỉ số thật; header CSV/heartbeat không đủ bằng chứng. Báo cáo có thể chậm tới report_interval_seconds khi luồng đang chạy.

Dừng an toàn tiến trình ẩn bằng:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/stop_vnindex_collector.py
```

## Mốc dashboard và bằng chứng nhiều phiên

Đã có adapter read-only `src/intraday/dashboard.py` để lấy series, giá cuối, event/receive time và trạng thái phiên. Repository hiện chưa có dashboard giao diện (`app.py` trống); chưa tuyên bố đã nghiệm thu giao diện hoặc biểu đồ realtime. Việc này không chặn collector ngày 17/11.

Mục tiêu 5 phiên là khuyến nghị về bằng chứng thời gian. Một luồng WebSocket đã nhận và lưu dữ liệu chỉ số thật đủ để chứng minh chức năng lưu trữ cơ bản; không cần đợi tới phiên thứ 5. Dữ liệu giả trong test, dữ liệu REST và các ngày chỉ có file rỗng/ACK không được tính là phiên thu thập chỉ số thành công.

Xem [hướng dẫn đầy đủ và giới hạn vận hành](vnindex_websocket.md).
