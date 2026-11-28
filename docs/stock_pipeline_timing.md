# Hàng đợi nhận dữ liệu và đo thời gian — 23/11/2026

Đường chạy mới là opt-in qua `scripts/run_stock_trial.py --queued-ingress`. Task/cấu hình 20 mã hiện tại chưa được chuyển tự động. Module VN-Index, EOD, công thức engine và dữ liệu đối chứng không thay đổi.

## Luồng xử lý

Socket reader → hàng đợi giới hạn → consumer ghi raw + flush + fsync → parser/engine → checkpoint.

`QueuedTransport` chỉ gọi socket.recv(), lấy thời gian và đưa text vào queue. JSON decode, ghi đĩa và engine ở consumer. Chưa thực hiện group commit: **mọi raw record vẫn fsync trước khi engine nhận sự kiện**. Vì vậy queue tách thao tác nhận socket khỏi công việc đồng bộ, không tự làm tăng tốc độ ghi bền của ổ đĩa.

Giới hạn mặc định: 4.096 frame và 16 MiB UTF-8 trong queue. Có tối đa một frame đang giữ ở producer và buffer nội bộ socket ngoài giới hạn queue; giới hạn byte không phải giới hạn toàn bộ RSS của Python. Khi đầy, producer chờ/backpressure; không bỏ frame âm thầm. Một frame vượt cả giới hạn byte tạo lỗi và ghi `oversize_uncommitted`, bắt buộc đánh giá khoảng thiếu.

Khi dừng, ngừng đọc socket rồi xả các frame đã lấy được, kể cả frame producer đang chờ đưa vào queue. Sau đó đóng file/kết nối. Số `received`, `delivered`, `durable_received_this_connection` và `received_but_not_durable` được lưu để đối chiếu. Những byte chưa đọc khỏi socket không được khẳng định đã thu.

Nếu ghi/flush/fsync thất bại, watermark không tăng và engine không nhận record đó. Phiên phải lỗi; phần volatile còn lại được đếm là chưa durable, không coi là thành công. RAM queue **không chống mất điện hoặc kill tiến trình**. Marker RUNNING còn lại lúc restart tạo `pipeline_unclean_*.json`, yêu cầu đối soát/replay nguồn khoảng thiếu. Không tuyên bố không mất sự kiện nguồn khi chưa có cơ chế bù và bằng chứng độc lập.

## Đồng hồ và các mốc thời gian

Windows Time đã được khởi động qua quyền Administrator, dùng nguồn cấu hình sẵn `time.windows.com,0x9`. Event 37 xác nhận nhận dữ liệu NTP hợp lệ, Event 35 xác nhận bắt đầu đồng bộ và local stratum 5. `clock_verification.json` lưu bằng chứng cùng ba mẫu HTTP Date sau đồng bộ; HTTP Date chỉ có độ chính xác một giây và không chứng nhận độ chính xác NTP dưới giây.

Snapshot `/query /status` ngay sau lần resync đầu có Leap Indicator 3 trong lúc chuyển trạng thái. Không dùng snapshot đó để kết luận cuối. Lần yêu cầu UAC kiểm tra lại trực tiếp bị người dùng hủy; kiểm chứng cuối dùng Event35/37 và mẫu HTTP sau đồng bộ, không báo đã thu được bản `/query /status` mới. Không đổi lịch sử timestamp để bù bằng offset hiện tại; không thay nguồn NTP hoặc StartupType Manual.

`received_at` của journal giữ nghĩa thời gian xử lý theo thứ tự consumer để replay, membership commit, tham chiếu và snapshot không hồi quy đồng hồ. Thời điểm socket trả frame thật nằm trong `transport_timing.recv_after`. Hai mốc có thể khác nhau khi queue tồn đọng; không dùng `received_at-source_at` làm riêng độ trễ mạng.

| Trường / file | Ý nghĩa |
|---|---|
| `transport_timing.recv_before`, `recv_after` | Wall-clock trước/sau lời gọi socket.recv của reader |
| `recv_before_ns`, `recv_after_ns` | Monotonic ns; thời gian chờ recv không phải độ trễ mạng riêng |
| `decode_before_ns`, `decode_after_ns`, `decode_ns` | JSON decode ở consumer |
| `queue_wait_ns` | Từ lúc recv trả frame đến lúc consumer bắt đầu decode |
| `pipeline_timings.jsonl`: serialize/write/flush/fsync | Mốc monotonic và thời lượng từng bước, gắn raw_id/raw_line |
| `engine_stage_ns`, `observe_ns` | Parser/engine và toàn bộ observe, bao gồm kiểm tra/emit snapshot nếu có |
| `CHECKPOINT.before_ns`, `after_ns` | Thời gian toàn bộ checkpoint |
| `pipeline_health.json` | Tại checkpoint: queue, phần chưa durable, watermark, dropped timing rows |
| `pipeline_ingress.json` | Kết quả xả queue từng kết nối |
| `pipeline_metrics_status.json` | Lỗi/dropped row của telemetry |

Telemetry có queue 4.096 row riêng, là best-effort. Khi quá tải chỉ được bỏ row telemetry và tăng dropped counter; raw không dùng đường ghi best-effort này. Telemetry tail có thể mất khi crash. Không dùng sự thiếu row telemetry để tự suy ra mất raw, hoặc bỏ qua lỗi telemetry khi đánh giá độ trễ.

## Kết quả kiểm tra và giới hạn

Bằng chứng ở `report/stock_pipeline_hardening_20261123/`:

- SSI ngày 23/11: 50/50 identity/reference hợp lệ, gồm 30/30 mã bổ sung; đây là điều kiện độc lập, không tự mở gate.
- Replay toàn bộ 330.695 dòng raw thực: 103.153 trade, khớp 370 snapshot phút và snapshot cuối; hash raw bản sao không đổi.
- Benchmark 1.500 payload thực, pacing mô phỏng 500/2.000 frame mỗi giây và burst: đủ số record durable, hash toàn bộ payload theo thứ tự và trạng thái stock khớp baseline. Không phải chứng nhận tải live 50 mã.
- Mẫu 500 fps: p95 chờ queue khoảng 1,26 ms; mẫu 2.000 fps: khoảng 67,05 ms, xử lý khoảng 1.031 fps và xuất hiện backpressure. Baseline đồng bộ khoảng 1.119 fps. Số liệu phụ thuộc tải/ổ đĩa và không chứng minh thay đổi đã giảm đỉnh trễ 125 giây trong phiên thật.

Tải vượt khả năng consumer cần cảnh báo/backpressure hoặc tối ưu tiếp; không mở rộng queue vô hạn để che backlog và không bỏ fsync để lấy điểm benchmark. Cần đo live có giám sát, CPU/disk/queue/clock và đối chiếu nguồn trước khi nghiệm thu 50 mã.

## Lệnh vận hành

Kiểm tra cấu hình opt-in, không mở socket:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_trial.py --check-config --queued-ingress
```

Chỉ khi đến phiên hợp lệ và chắc chắn không có collector 20 mã khác đang giữ lock:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_trial.py --queued-ingress
```

Lịch task cũ không tự thêm flag; chưa mở WebSocket thử nghiệm trong đợt triển khai này. Không chạy lệnh trên để mở collector thứ hai vào thư mục đối chứng. Dùng `--probe` cho phép đường dữ liệu UUID tách riêng, nhưng probe ngoài phiên không chứng nhận dữ liệu trong phiên.

Chạy script đồng bộ nếu cần kiểm tra lại, bằng PowerShell Administrator:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/sync_windows_time.ps1
```

Script lưu lệnh resync/status/source và chỉ nhận kết quả query hợp lệ khi Leap Indicator khác 3, Last Sync Error bằng 0 và có nguồn ngoài Local CMOS. Nếu quyền hoặc nguồn NTP không đủ thì để PARTIAL/ERROR, không tự mở rộng quyền hay thay nguồn.
