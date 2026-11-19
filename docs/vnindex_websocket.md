# VN-Index WebSocket collector — chuẩn bị phiên 17/11/2026

## Kiểm tra repository trước triển khai

Đã kiểm tra repository và tài liệu yêu cầu trước khi tạo/sửa file: `src/ssi_api.py`, các collector REST, `src/market_indicators.py` (hiện là 9 chỉ báo gồm Dispersion), bộ phân loại Tầng 2, `.env.example`, dependencies, tests, configs và `app.py`. REST và các script tính chỉ báo đang có được giữ nguyên. `app.py` hiện trống, nên tích hợp dashboard ở bước này là adapter đọc dữ liệu độc lập, không tuyên bố đã có dashboard giao diện.

Module mới nằm trong `src/intraday/`; entry point là `scripts/collect_vnindex_websocket.py`. Dependencies WebSocket tách trong `requirements-websocket.txt`. Không đổi thông tin thật trong `.env`.

## Ba mốc nghiệm thu và bằng chứng hiện tại

1. **Kết nối + đăng ký + lưu dữ liệu VNINDEX thật (ưu tiên AC-01–05):** đã xác thực bằng cấu hình hiện tại, kết nối thật, nhận ACK đăng ký và heartbeat thật. Probe ngoài phiên tối 16/11 chưa nhận được tick giá, nên AC-03–05 vẫn PENDING đối với dữ liệu chỉ số. Không thay bằng REST, snapshot giả hoặc fixture kiểm thử.
2. **Reconnect, logging, validation, recovery:** mã đã triển khai và có kiểm thử cô lập, bao gồm mất kết nối, đăng ký lại, khởi động lại, raw đã ghi nhưng CSV chưa ghi, đuôi file bị cắt, lỗi ổ đĩa, chống tiến trình trùng. Kiểm thử dùng thư mục tạm riêng, không ghi dữ liệu giả vào bộ dữ liệu thực tế. Khả năng chịu lỗi dài giờ cần tiếp tục kiểm tra trong phiên thật.
3. **Lịch chạy và dashboard:** có launcher Windows, script xem trước/đăng ký Task Scheduler và adapter read-only. Trạng thái đăng ký thực tế của máy được lưu trong báo cáo bàn giao riêng; có script không đồng nghĩa task đã được cài. Nghiệm thu tự khởi chạy, dừng 15:05 và dashboard giao diện cần bằng chứng vận hành tương ứng.

**Không cần đủ 5 phiên để chứng minh chức năng:** một luồng WebSocket thực sự nhận và lưu dữ liệu chỉ số là bằng chứng chức năng cơ bản. 5 phiên là khuyến nghị tích lũy bằng chứng theo thời gian; số file hoặc heartbeat không được tính thành số phiên dữ liệu chỉ số thành công.

## Giao thức đã xác minh

- Theo [SSI SDK Configuration](https://developers.ssi.com.vn/en/docs/sdk/python/configuration), endpoint đầy đủ là `wss://stream.ssi.com.vn/ws/v3`. Trang tổng quan chỉ ghi host; thử host không có path trả HTTP 404. SDK chính thức 3.3.2 đã được đọc để xác nhận path và `Authorization: Bearer ...` trong header.
- Token lấy từ `/api/v3/auth/token` bằng SSI_API_KEY / SSI_API_SECRET sẵn có, không cần thêm thông tin giao dịch. Không in token/headers/full URL vào log. Mỗi lần reconnect xác thực lại; khi SSI từ chối token sẽ ghi AUTH_FAILED và backoff.
- [Topic SSI chính thức](https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData): `trade.index.VNINDEX`. Không đăng ký `trade.vnindex` vì đó là rổ thành phần. Chỉ có một topic được yêu cầu.
- Heartbeat: trả lời `PING` bằng `PONG` cùng trường time theo [tài liệu SSI](https://developers.ssi.com.vn/en/docs/api-reference/getHeartbeatStructure). Client còn gửi `PING_PONG` như SDK 3.3.2 và ACK thực tế đã xác minh. Timeout dựa trên phản hồi máy chủ, không dựa trên việc có tick giá; nghỉ trưa không tự gây reconnect.
- Portal tick dùng p cho giá trị chỉ số, v cho volume. SDK còn mô tả IndexData dạng v=index value và có b/c/cr. Parser phân biệt hai schema, không lấy volume làm điểm chỉ số. Alias VNIND chỉ được nhận dưới topic VNINDEX khi b=HOSE, theo mẫu SSI; mọi chỉ số khác bị loại.
- Không có sequence/id sự kiện đáng tin cậy được tài liệu hóa cho topic này: giữ mọi cập nhật lặp giá hoặc lặp giây, không dedup theo giá. `raw_id` là định danh ghi nhận nội bộ để đối chiếu và phục hồi, không phải sequence SSI. Dedup chỉ có thể thêm khi SSI cung cấp contract identity rõ ràng.

## Chạy nhanh cho phiên đầu

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-websocket.txt
.venv\Scripts\python.exe -X utf8 scripts/collect_vnindex_websocket.py --check-config

# Bài thử mạng thật, tối đa khoảng 30 giây, kể cả ngoài giờ. Không giả dữ liệu.
.venv\Scripts\python.exe -X utf8 scripts/collect_vnindex_websocket.py --probe --seconds 30

# Chạy phiên chính thức: chờ tới 08:55 nếu mở sớm trong ngày, dừng 15:05.
.venv\Scripts\python.exe -X utf8 scripts/collect_vnindex_websocket.py

# Theo dõi nghiệm thu sau khi thị trường bắt đầu phát dữ liệu.
.venv\Scripts\python.exe -X utf8 scripts/inspect_vnindex_session.py --date 2026-11-17
```

Ctrl+C/Ctrl+Break đặt cờ dừng; socket kiểm tra mỗi giây, đóng sau khi thông điệp đang xử lý được ghi. Không dùng Task Manager End Task làm cách dừng chính. Thiếu credential báo lỗi trước khi chạy. Bình thường khởi chạy ngoài ngày/khung cho phép sẽ thoát, không tự kết nối; chỉ `--probe` hữu hạn mới bỏ qua lịch để kiểm tra chủ động.

Với tiến trình chạy ẩn theo task, yêu cầu dừng an toàn bằng `.venv\Scripts\python.exe -X utf8 scripts/stop_vnindex_collector.py`. Yêu cầu dừng có timestamp, chỉ tác động đến lần chạy đã bắt đầu trước yêu cầu đó; không chặn các phiên khởi chạy mới sau này. Khi đang retry/chờ trước giờ mở, thời gian nhận yêu cầu có thể tới 60/30 giây; đang nhận socket kiểm tra mỗi giây.

## File và bảo toàn dữ liệu

```
data/intraday/raw/vnindex_YYYY-MM-DD.jsonl
data/intraday/processed/vnindex_YYYY-MM-DD.csv
data/intraday/reports/session_YYYY-MM-DD.json
data/intraday/reports/validation_YYYY-MM-DD.jsonl
data/intraday/reports/runs/YYYY-MM-DD_<run_id>.json
logs/websocket_YYYY-MM-DD.log
```

Raw envelope giữ nguyên text nhận từ socket, receive time UTC+7 và raw_id. Raw được flush+fsync **trước** parsing; CSV được flush+fsync mỗi bản ghi. Event time nếu SSI không gửi thì để thiếu, không thay bằng receive time. Parser kiểm tra mã, giá dương hữu hạn, timestamp, kiểu trường optional; message lỗi vẫn có raw và lý do, không làm mất toàn bộ luồng.

Ngày file dựa trên ngày **nhận** theo Asia/Ho_Chi_Minh; event_time giữ nguyên ngày sự kiện. Báo cáo đếm riêng trường hợp event date khác receive date để tránh đánh đồng snapshot cũ với dữ liệu phiên hiện tại. Không có replay/backfill WebSocket giả.

Khi khởi động lại: lấy raw journal đã commit làm nguồn để phục hồi CSV. CSV là view có thể dựng lại, raw hợp lệ không bị ghi đè. Đuôi raw chưa hoàn chỉnh được bảo tồn trong `.partial-<id>` rồi tách khỏi journal; lỗi giữa journal làm dừng an toàn. Những message chưa commit xuống ổ đĩa trước mất điện không được bảo đảm khôi phục. Lỗi ghi raw/CSV/checkpoint làm collector dừng, thay vì tiếp tục nhận mà âm thầm bỏ dữ liệu.

OS file lock chống hai collector ghi trùng, tự nhả sau crash. Mỗi lần chạy có run_id/checkpoint; lần chạy không dừng sạch được giữ trong báo cáo cùng khoảng gián đoạn có thể xác định. Không cam kết phục hồi dữ liệu máy chủ đã phát trong thời gian mất kết nối.

## Lịch giao dịch và tự động hóa

`configs/vnindex_websocket.json` chứa đường dẫn, giờ, heartbeat, retry và reporting. Backoff 5/10/20/40/60 giây có jitter, không tạo kết nối đồng thời. Thời gian nhận tick không dùng để phát hiện kết nối chết.

`configs/hose_collection_calendar.json` là lịch có phạm vi giới hạn 16–30/11/2026, theo lịch HOSE đã kiểm tra và [thông báo nghỉ bổ sung 24/11 của thị trường](https://hnx.vn/vi-vn/chi-tiet-lich-nghi-gd-60023839.html?_page=1). Ngày 17/11 được cho phép; cuối tuần và 24/11 bị loại. Sau phạm vi cấu hình collector **không tự suy đoán ngày giao dịch**, phải cập nhật lịch khi có thông báo mới/đóng cửa bất thường.

```powershell
# Chỉ tạo XML xem trước, chưa cài task.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/register_vnindex_task.ps1

# Cài task sau khi kiểm tra cấu hình và xem bản preview.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/register_vnindex_task.ps1 -Install

Get-ScheduledTaskInfo -TaskName MarketPulse-VNINDEX-WebSocket
```

Task chạy ở user hiện tại, quyền thường, chỉ khi đã đăng nhập; trigger mỗi ngày 08:55 và khi đăng nhập để xử lý mở máy muộn. Collector tự kiểm tra lịch và tự dừng 15:05; task không ép dừng làm phương thức chính. `IgnoreNew` và OS lock tránh chạy trùng; task restart sau lỗi tối đa 10 lần, mỗi phút. `StartWhenAvailable` xử lý bỏ lỡ trigger. Cửa sổ chạy ẩn, không cần VS Code. Lịch task dùng timezone Windows; máy hiện là SE Asia Standard Time (UTC+7), collector luôn dùng Asia/Ho_Chi_Minh. Cần cập nhật trigger nếu đổi timezone máy.

Launcher task dùng `--scheduled`: nếu đăng nhập trước 08:53, lần chạy logon thoát ngay để dành cho trigger 08:55. Trong hai phút sát giờ có thể chờ ngắn, tránh bỏ lỡ do hai trigger trùng nhau. Cách này không để một lần đăng nhập quá sớm chiếm task cả buổi và chạm giới hạn an toàn 8 giờ giữa phiên. Khi phát hiện máy ngủ/kết nối im lặng quá heartbeat timeout, khoảng đó được ghi nhận và không cộng toàn bộ thời gian ngủ vào coverage.

Laptop phải bật, đăng nhập, có mạng và không Sleep trong phiên. Tắt màn hình vẫn chạy; Sleep/tắt máy không thể thu thập, các khoảng đó không được bù thành tick WebSocket. Lịch không đánh thức một máy đang tắt hoặc thu thập khi user chưa đăng nhập. Script không thay đổi power plan toàn máy.

## Báo cáo và nghiệm thu

`session_*.json` tách số raw (bao gồm control), số index records, lỗi, reconnect, các khoảng gián đoạn, lần chạy không sạch, giá đầu/cuối và AC-01–05. Báo cáo được cập nhật định kỳ và khi dừng. AC-03 chỉ đạt khi có record giá VNINDEX được chuẩn hóa và ghi từ raw WebSocket, không phải vì nhận ACK/heartbeat hoặc file tồn tại.

Coverage được định nghĩa là hợp các khoảng subscription đã xác nhận giao với 09:00–11:30 và 13:00–15:00; mẫu số 270 phút theo khung cấu hình. Đây là **ước lượng thời gian sẵn sàng nhận**, không phải tỷ lệ đầy đủ tick; có độ trễ phát hiện mất kết nối tối đa heartbeat timeout. Lần chạy đột ngột dừng chỉ được tính đến checkpoint cuối. Trạng thái TRANSPORT_COVERAGE_ONLY vẫn không khẳng định đã nhận đủ mọi sự kiện. Phiên thiếu giá giữ NO_INDEX_DATA, không đếm là phiên thành công.

`src/intraday/dashboard.py::intraday_snapshot` cung cấp series, giá mới nhất, event/receive time, độ trễ cập nhật và báo cáo cho dashboard tương lai. Nó không kết nối SSI, không thay đổi CSV, không gọi chỉ báo breadth theo ngày là realtime. Hiện chưa có giao diện dashboard để tích hợp trực tiếp.

## Kiểm thử và tái lập

```powershell
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```

Fixtures chỉ nằm trong thư mục tạm của unit tests. Dữ liệu production trong data/intraday chỉ được ghi từ socket thật. Phiên bản dependency WebSocket được khóa ở requirements-websocket.txt; tham chiếu giao thức SDK SSI 3.3.2. Pipeline REST và công thức chỉ báo được kiểm tra bằng các test cũ, không chạy thu thập REST để tạo bằng chứng WebSocket.
