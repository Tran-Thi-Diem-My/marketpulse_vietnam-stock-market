# Thử nghiệm Net Breadth realtime — 20 cổ phiếu HOSE

Mở rộng từ nghiệm thu 5 mã ngày 19/11/2026, chỉ sau khi kiểm tra đủ tám tiêu chí PASS và hash dữ liệu/bằng chứng không đổi. Giai đoạn này triển khai **20 mã**, chưa triển khai 50 mã và không đại diện breadth toàn thị trường.

## Nhóm thử nghiệm và cấu hình

FPT, HPG, SSI, TCB, VNM, ACB, BID, CTG, MBB, VPB, VCB, VHM, VIC, MWG, MSN, HDB, STB, VRE, GAS, PLX.

Danh mục được xác minh trực tiếp qua SSI securitiesByBoard HOSE ngày 19/11: đúng 20 row Stock, không wildcard. Giữ nguyên 5 mã cũ, thêm 15 mã cho thử nghiệm kỹ thuật; không phải rổ chỉ số chính thức. Bằng chứng danh mục: `configs/stock_breadth_trial_universe.json`; cấu hình chạy: `configs/stock_breadth_trial.json`.

Mỗi mã ba topic trade tick, quote tick, market: **60 topic**. ACK không đủ; phải xác nhận đủ 60 tên topic thực trong LIST_SUBSCRIPTION. Collector lấy lại danh mục và tham chiếu đúng ngày phiên khi bắt đầu ngày mới. Không lấy tham chiếu 19/11 dùng cho 20/11.

## Engine và lưu trữ

Parser/state engine dùng chung, universe truyền tường minh, mặc định 5 mã được giữ tương thích. Core có kiểm thử 20 và 50 mã, nhưng config triển khai khóa đúng nhóm 20 mã đã xác minh. Loader cũ của pilot 5 mã vẫn từ chối tự mở rộng scope. Không thay module EOD, Market Regime, VN-Index.

`StockTrialCollector` dùng lại vận hành collector, nhưng có `StockTrialStore` nối trực tiếp vào incremental engine cho từng trade nhận được. Tính A−D, kiểm tra A+D+U+UNKNOWN=N và recompute từng cập nhật. Từ chối quote làm last price, không nhân/chia giá. Các quy tắc trùng/muộn/ambiguity của giai đoạn 5 mã được giữ.

Tham chiếu có hiệu lực đúng received_at của từng lần REST trả về. Thiếu giá hoặc tham chiếu thì UNKNOWN. Nếu tham chiếu đến sau trade, chỉ phân loại từ thời điểm biết tham chiếu. Không sửa snapshot đã xuất trong quá khứ. Trong thời gian im lặng giữ last valid observation và tuổi dữ liệu, không khẳng định kết nối LIVE chỉ bằng heartbeat.

Mọi dữ liệu mới ở `data/intraday/stock_trial_20/`, có lock và stop_request riêng. Không ghi vào `stock_pilot/2026-11-19/` hoặc thư mục nghiệm thu 5 mã.

Trong mỗi thư mục phiên YYYY-MM-DD:

| File | Nội dung |
| --- | --- |
| `websocket_raw.jsonl`, `connection_events.jsonl` | Frame và sự kiện kết nối thực, che khóa/token |
| `references.json`, `references_history/` | Tham chiếu đúng ngày và thời điểm đã nhận |
| `universe.json`, `subscriptions.json` | Universe và topic được xác nhận |
| `report.json` | Kết nối, coverage 20 mã, đếm A/D/U/UNKNOWN và lỗi engine |
| `breadth_latest.json` | Snapshot gần nhất, N=20, giá/state/provenance từng mã |
| `breadth_minutes.json` | Snapshot phút theo receive time, có raw_id và raw_line |

Restart dựng lại engine và phút từ journal, lịch sử tham chiếu và thời điểm bắt đầu run đã lưu; giữ cả khoảng im lặng trước raw đầu tiên. Không cần tin vào snapshot derived cũ. Không dùng checkpoint đóng băng của replay 5 mã làm checkpoint live 20 mã.

`breadth_publishable=false`, scope `PILOT_20_STOCKS_ONLY`, nghiệm thu trọn phiên `PENDING_REAL_TRIAL_SESSION` cho đến khi có đủ dữ liệu và đối soát riêng. Trạng thái giá trong report.price_audit được cập nhật từ engine, kèm engine_last_valid_price_vnd để phân biệt raw mới nhất bị từ chối với giá hợp lệ đang dùng.

## Lịch chạy

Task mới: `MarketPulse-StockBreadth20-WebSocket`. Lịch 08:55–15:05 UTC+7, giữ kết nối qua nghỉ trưa; có trigger đăng nhập và không tạo bản thứ hai nếu task đã chạy. Lịch tiếp theo đã xác minh: **20/11/2026 08:55 UTC+7**.

Task 5 mã `MarketPulse-StockPilot-WebSocket` được Disable sau khi task 20 mã đã chạy thử thành công. Không xóa task hoặc dữ liệu cũ. Task VN-Index giữ nguyên, có XML/hash trước và sau để kiểm tra. Máy cần đăng nhập, có mạng và không sleep trong phiên. Calendar hiện chỉ cho phép các ngày đã cấu hình đến 30/11/2026; ngày ngoài lịch bị bỏ qua.

## Kiểm tra vận hành

```powershell
Get-ScheduledTask -TaskName 'MarketPulse-*' | Select-Object TaskName, State
Get-Content -Raw -Encoding UTF8 data\intraday\stock_trial_20\2026-11-20\report.json |
  ConvertFrom-Json | Select-Object state, checkpoint_at, maximum_observed_confirmed_topic_count,
  message_counts, rest_reference_count, price_message_coverage_pct, breadth_counts, breadth_engine_anomalies
```

Trong phiên cần thấy checkpoint tiến lên, 60 topic từng xác nhận, tham chiếu đến đủ 20 mã, số trade tăng, UNKNOWN giảm khi có trade hợp lệ; A+D+U+UNKNOWN luôn bằng 20. Không coi ACK/heartbeat hoặc chỉ file tồn tại là bằng chứng nhận đủ giá. Chưa có trade thì A=D=U=0, UNKNOWN=20; giá trị A−D=0 lúc đó không chứng minh thị trường đứng giá.

Lệnh thủ công, chỉ khi task không chạy:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_trial.py
```

Thử có thời hạn và tách dữ liệu dưới probes/:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_trial.py --probe --seconds 35
```

Chuẩn bị ngày khác trong calendar mà không gọi SSI:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stock_trial.py --prepare-date 2026-11-20
```

Muốn dừng nhẹ, ghi `data/intraday/stock_trial_20/stop_request.json` với requested_at ISO UTC+7 mới hơn run bắt đầu. Không dùng stop_request của VN-Index hoặc pilot 5 mã.

Nếu cần quay lại lịch 5 mã sau khi dừng collector 20 mã, Disable task `MarketPulse-StockBreadth20-WebSocket`, Enable task `MarketPulse-StockPilot-WebSocket`. Không cần thay dữ liệu đã thu.

## Mức bằng chứng hiện có

- Danh mục SSI: 20/20 Stock HOSE.
- Probe SSI thật ngoài phiên: 60/60 topic, 20/20 tham chiếu, không lỗi, chưa có trade; UNKNOWN=20 là kết quả đúng.
- Task Scheduler: đã thực thi thật ngoài phiên, exit 0 và SKIPPED_OUTSIDE_SESSION.
- Phiên 20/11 đã chuẩn bị raw rỗng, PREPARED_NOT_STARTED; chưa nghiệm thu dữ liệu 20 mã trong phiên.
- Kiểm thử engine 20/50 mã, live/restart/causality, config gate, exact topics và hồi quy các luồng cũ.
- Replay lại checkpoint thật 5 mã sau khi tổng quát hóa core: toàn bộ 370 snapshot và kết quả cuối giống bằng chứng nghiệm thu cũ.

Chỉ cân nhắc nâng từ 20 lên 50 sau khi thu và nghiệm thu phiên thật của nhóm 20, kiểm tra độ trễ, coverage, reconnect, sai khác giá/khối lượng và nguồn lực máy. Không suy diễn kết quả probe ngoài phiên thành nghiệm thu trọn phiên.
