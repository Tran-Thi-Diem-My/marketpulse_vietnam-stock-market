# Collector thử nghiệm 5 cổ phiếu SSI — chạy toàn phiên

## Trạng thái sẵn sàng ngày 18/11/2026

Đã cài tác vụ Windows `MarketPulse-StockPilot-WebSocket`, tách khỏi `MarketPulse-VNINDEX-WebSocket`. Cả hai đang Ready, lịch tiếp theo **19/11/2026 08:55 UTC+7**. Tác vụ cổ phiếu được chạy thử thật qua Task Scheduler lúc 21:58, mã thoát 0 và `SKIPPED_OUTSIDE_SESSION`, đúng quy tắc ngoài giờ.

Đã xác minh đường dẫn `.venv\Scripts\python.exe`, working directory repository và múi giờ Windows `SE Asia Standard Time` UTC+7. Không yêu cầu nhập lại khóa SSI.

**Đây là sẵn sàng vận hành pilot, chưa nghiệm thu dữ liệu giá hoặc Net Breadth realtime.** Thử ngoài phiên đã xác nhận 15 topic và heartbeat, chưa có trade/market/quote cổ phiếu. Phải kiểm chứng trong phiên 19/11 trước khi chốt mapping, đơn vị giá hoặc mở rộng.

## Phạm vi và lịch

Chỉ FPT, HPG, SSI, TCB, VNM trên HOSE, mỗi mã ba topic trade tick, market, quote tick: tổng 15. Không wildcard, không tự mở rộng. ACK chung không đủ: phải có đúng 15 tên trong `LIST_SUBSCRIPTION`.

- Bắt đầu 08:55, duy trì qua nghỉ trưa, dừng lúc 15:05. Thời điểm đóng có thể trễ trong giới hạn timeout của request mạng đang chờ; không bắt đầu kết nối mới sau deadline.
- Hai trigger: hằng ngày 08:55 và khi người dùng đăng nhập. Đăng nhập sớm hơn giờ chạy quá hai phút thì nhường cho trigger 08:55. Đăng nhập giữa phiên sẽ bắt đầu thu từ lúc đó; không giả lập phần đã bỏ lỡ.
- Chỉ chạy ngày có trong `configs/hose_collection_calendar.json`. Lịch tin cậy hiện được giới hạn đến 30/11/2026; ngày ngoài lịch bị bỏ qua. Cần cập nhật lịch từ nguồn sàn trước các phiên sau phạm vi này.
- Máy phải đăng nhập, có mạng, không sleep/hibernate. Không cần mở IDE hoặc dashboard. Tắt màn hình không tự dừng tiến trình.

## Kiến trúc và sự độc lập

`scripts/run_stock_pilot.ps1 → .venv Python → scripts/run_stock_pilot.py → StockPilotCollector → StockPilotStore`.

Các file mới: `src/intraday/stock_pilot_collector.py`, `stock_pilot_storage.py`, `configs/stock_pilot_websocket.json`, ba script chạy/cài lịch và `tests/test_stock_pilot_collector.py`. Dùng lại xác thực của `Collector.token`, helper lịch/timezone, `CollectorLock`, `atomic_json`, parser timestamp và gộp khoảng thời gian; không sửa các module VN-Index.

Task riêng, tiến trình riêng, lock `data/intraday/stock_pilot/collector.lock`, thư mục riêng, HTTP session và trạng thái riêng. Không ghi vào raw/processed/log của VN-Index. Exponential backoff cấu hình 5–10–20–40–60 giây, jitter bị chặn bởi mức tối đa. Mỗi kết nối mới xin token mới, subscribe lại rồi kiểm tra danh sách chính xác. Heartbeat định kỳ 20 giây, timeout 70 giây; báo cáo không dùng heartbeat làm bằng chứng đã nhận giá và không gắn LIVE.

REST lấy danh mục HOSE để kiểm tra 5 mã Stock và Master Data đúng ngày để lấy tham chiếu. Không gọi hàm ghi đè universe EOD. Tham chiếu thiếu/lỗi được thử lại sau ít nhất 300 giây, không thay bằng close trước đó. Tham chiếu cùng ngày đủ 5 mã được dùng lại khi reconnect/restart. Các bản tham chiếu đã lấy được lưu vào `references_history/`.

## Lưu trữ và báo cáo

Mỗi phiên: `data/intraday/stock_pilot/YYYY-MM-DD/`:

| File | Nội dung |
| --- | --- |
| `websocket_raw.jsonl` | Frame gửi/nhận, ID run/kết nối/raw và received timestamp UTC+7; che thông tin nhạy cảm |
| `connection_events.jsonl` | Kết nối, heartbeat, ACK, xác nhận topic, mất mạng và backoff |
| `subscriptions.json` | 15 topic yêu cầu, topic xác nhận ở kết nối hiện tại và số tối đa từng xác nhận |
| `references.json`, `references_history/` | Tham chiếu REST đúng ngày; không phải snapshot giá giao dịch |
| `universe.json` | Nhóm 5 mã và bằng chứng danh mục Stock SSI khi lấy được |
| `latest_observed_payloads.json` | Payload cuối đã nhận theo nhóm/mã, raw ID và thời gian nhận |
| `runs/<run_id>.json` | Trạng thái từng lần chạy và khoảng kết nối, dùng tổng hợp sau restart |
| `report.json` | Tổng hợp phiên, coverage, schema keys, lỗi và audit giá |

Raw/event journal ghi nối tiếp, flush và fsync từng record. Checkpoint JSON mỗi 15 giây bằng ghi tạm rồi thay file. Restart đọc lại journal để dựng số đếm/schema/latest; không cần load toàn bộ raw vào RAM. Đuôi ghi dở được sao lưu `.partial-*` trước khi sửa; hỏng ở giữa journal sẽ dừng an toàn. Giữ các trade lặp vì chưa xác minh được định danh sự kiện đáng tin cậy.

Đã chuẩn bị thư mục `2026-11-19` với raw/event trống và báo cáo `PREPARED_NOT_STARTED`. Tham chiếu/snapshot chưa có được giữ trống, không điền số mẫu.

`price_message_coverage_pct` là tỷ lệ trong 5 mã có raw trade p dương và timestamp nguồn hợp lệ cùng ngày. Đây **không phải** tỷ lệ snapshot đồng bộ hoặc đơn vị giá đã xác minh. `verified_price_unit_count` và `verified_price_state_count` vẫn bằng 0; trạng thái giá UNKNOWN, Net Breadth null trong pilot. Số topic đang xác nhận trở về 0 sau khi disconnect/stop; số tối đa từng xác nhận vẫn giữ 15 để kiểm chứng quá khứ.

Report giữ raw trade p, raw market ref, REST ref và kiểm tra có bằng nhau/nằm trong biên REST hay không; không nhân/chia 1.000, không lấy bid/ask làm last price. Schema keys và payload thực là bằng chứng để review mapping sau phiên. Chưa tự xử lý ngữ nghĩa sửa/hủy giao dịch hoặc phân loại Market Regime.

## Theo dõi ngày 19/11

Từ root repository trong PowerShell:

```powershell
Get-ScheduledTask -TaskName 'MarketPulse-*' | Select-Object TaskName, State
Get-Content -Raw -Encoding UTF8 data\intraday\stock_pilot\2026-11-19\report.json | ConvertFrom-Json | Select-Object state, checkpoint_at, last_server_at, last_price_received_at, maximum_observed_confirmed_topic_count, message_counts, rest_reference_count, price_message_coverage_pct
```

Sau 08:55 task cổ phiếu thường ở Running. Khi exact list được xác nhận, `state` là SUBSCRIBED nhưng giá có thể chưa phát sinh. Theo dõi `checkpoint_at` tiếp tục đổi và `message_counts.trade` tăng sau khi có giao dịch. Nếu report SUBSCRIBED nhưng checkpoint cũ quá vài chu kỳ, không xem file cũ là kết nối đang sống; kiểm tra task và journal sự kiện.

Chạy thủ công trong phiên (không tạo bản thứ hai nếu task đang chạy):

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_pilot.py
```

Thử có thời hạn, lưu riêng dưới `stock_pilot/probes/<run_id>/`:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_pilot.py --probe --seconds 35
```

Chuẩn bị thư mục hoặc kiểm tra cấu hình không gọi SSI:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_pilot.py --check-config
.venv\Scripts\python.exe -X utf8 scripts/run_stock_pilot.py --prepare-date 2026-11-19
```

Cài lại tác vụ khi chủ động đổi đường dẫn repository:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/register_stock_pilot_task.ps1 -Install
```

Muốn dừng nhẹ tác vụ đang thu, ghi `data/intraday/stock_pilot/stop_request.json` với `requested_at` là ISO timestamp UTC+7 hiện tại. Yêu cầu cũ trước lúc bắt đầu run mới sẽ bị bỏ qua. Ctrl+C khi chạy thủ công cũng kết thúc và checkpoint. Không dùng stop request của VN-Index.

## Xác minh đã thực hiện

- **165 kiểm thử Python PASS**, bao gồm 14 test collector cổ phiếu mới và hồi quy VN-Index/EOD.
- Probe collector mới: `stock_pilot/probes/ddc86bf8aefe45e595bffeb422b9177f/2026-11-18/`, 15 topic xác nhận, 5 tham chiếu REST, heartbeat, report đóng sạch; chưa nhận giá ngoài phiên.
- Thử hai kết nối thật đồng thời 35 giây: `stock_pilot/compatibility/20261118T220031/result.json`. Index connected/subscribed, stock xác nhận 15 topic, cả hai exit 0, reconnect 0. Collector VN-Index trong phép thử dùng thư mục cô lập, không dùng lịch sử chính.
- XML tác vụ VN-Index trước/sau giống hệt. SHA-256 của 9 file VN-Index/lịch không đổi; 88 file tài chính/cấu hình theo baseline cũng không đổi.
- Task mới đã chạy thực bằng Task Scheduler, exit 0. Bằng chứng: `report/stock_pilot_task_verified_20261118.json`; preflight Python/thư mục: `data/intraday/stock_pilot/readiness.json`.

Các bằng chứng trên chỉ xác nhận sẵn sàng thu pilot. Việc chạy trọn phiên 19/11, nhận giá thực, xác minh đơn vị và Net Breadth còn chờ dữ liệu trong phiên.
