# Realtime Net Breadth Engine — nghiệm thu 5 mã

Phạm vi cố định: **FPT, HPG, SSI, TCB, VNM**, HOSE, N = 5. Kết quả là Net Breadth của nhóm pilot, không phải toàn thị trường. API engine xử lý từng sự kiện; giai đoạn này nghiệm thu offline bằng journal SSI thực ngày 19/11/2026, chưa nối engine vào tác vụ thu hoặc dashboard.

## Cấu trúc

- `src/intraday/stock_breadth_protocol.py`: parser và mapping trade/tham chiếu, kiểu Trade, đơn vị và thời gian.
- `src/intraday/stock_breadth_engine.py`: state engine, bộ đếm incremental, recompute, serialize/restore.
- `src/intraday/stock_breadth_replay.py`: replay theo receive time, checkpoint cursor, oracle prefix riêng và so giá cuối với nến lịch sử.
- `scripts/replay_stock_breadth.py`: nghiệm thu, chạy test, kiểm tra hash đầu vào/module được bảo vệ, xuất snapshot và báo cáo.
- `tests/test_stock_breadth_engine.py`, `tests/test_stock_breadth_replay.py`: fixtures tổng hợp trong thư mục tạm; không ghi vào journal production.

Không sửa module Net Breadth EOD, Market Regime, collector cổ phiếu hoặc VN-Index. Chỉ dùng lại timezone và helper ghi JSON atomic hiện có.

## Schema, đơn vị và thời gian

Theo [SSI trade schema](https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData), `p` là giá khớp tính bằng VND, `q` là khối lượng khớp của cập nhật, `v` là tổng khối lượng khớp trong ngày. Đọc `p` bằng Decimal, không dùng float và không nhân/chia 1.000. Quote bid/ask, trade index, nến 1m và market không được dùng làm last price cổ phiếu.

Tham chiếu dùng `refPrice` của [REST Master Data](https://developers.ssi.com.vn/en/docs/api-reference/data-masterData), xác minh từng row đúng mã, HOSE, ngày và `0 < floor <= refPrice <= ceiling`. Không suy từ previous close. Tài liệu REST không nêu riêng hệ số đơn vị tại bảng schema; độ tương thích VND của tham chiếu được xác minh thực nghiệm cho đúng 5 mã/ngày: toàn bộ trade.p nằm trong giới hạn REST không đổi hệ số và giá trade cuối khớp nến lịch sử. Không suy rộng kiểm chứng này sang mã hoặc topic khác.

`trade.t` là event time. Chuỗi không có timezone được hiểu là Asia/Ho_Chi_Minh (UTC+7), giữ cả mili giây; chuỗi có timezone được đổi sang UTC+7. `received_at` là knowledge time, bắt buộc có timezone. Parser từ chối timestamp nguồn tương lai so với receive time hoặc sai ngày phiên. File thật có độ trễ nhận, nên không dùng event time để đưa trade vào snapshot trước khi máy nhận được.

`references.json.received_at = 09:00:19.734252+07:00` là thời điểm bộ tham chiếu đủ 5 mã có thể dùng. Trước đó engine không sử dụng giá trị tham chiếu từ file tương lai; tham chiếu có hiệu lực khi đồng hồ replay đến thời điểm này. Nếu đã có trade trước tham chiếu, chỉ phân loại từ lúc tham chiếu sẵn sàng.

## Chính sách sự kiện

| Tình huống | Xử lý |
| --- | --- |
| Chưa nhận trade hợp lệ hoặc thiếu tham chiếu đúng phiên | UNKNOWN; không tự điền giá |
| Giá, timestamp hoặc khối lượng không hợp lệ | Quarantine reason và raw line; giữ last valid observation |
| Trade ngoài biên REST đã biết | Không thay last valid price, ghi INVALID_PRICE_LIMITS |
| Cùng raw_id và cùng nội dung chuẩn hóa | DUPLICATE_LOCAL, idempotent kể cả sau restore |
| Cùng raw_id nhưng nội dung thay đổi | RAW_ID_CONFLICT; UNKNOWN, cần đối soát |
| Cùng giá/timestamp nhưng v tăng | Giữ và xử lý như cập nhật mới |
| Khác raw_id nhưng cùng t,p,q,v với cập nhật hiện tại | REDUNDANT_SOURCE_UPDATE; vẫn lưu ID và đếm; không khẳng định đây là duplicate nguồn |
| Timestamp nguồn cũ hơn last accepted | LATE_IGNORED; không làm lùi giá hiện tại |
| Cùng timestamp nhưng v thấp hơn | LATE_IGNORED theo quy tắc pilot |
| Cùng v nhưng giá hoặc thời gian/khối lượng mâu thuẫn | AMBIGUOUS_SAME_VOLUME; khóa UNKNOWN |
| Timestamp mới nhưng v giảm | UNSUPPORTED_VOLUME_RESET; khóa UNKNOWN |
| v tăng nhưng delta(v) khác q | APPLIED_WITH_VOLUME_GAP; ghi cảnh báo, dùng last price vừa quan sát |

`v` chỉ là thứ tự phụ theo quy tắc pilot, **không phải sequence ID chính thức**. Không dedup toàn cục bằng giá hoặc timestamp. Journal gốc giữ nguyên mọi frame. Không tự diễn giải sửa/hủy giao dịch; UNKNOWN do ambiguity/reset giữ đến phiên mới hoặc đối soát thủ công. Không tự sửa journal để giải quyết anomaly.

Không áp timeout im lặng tùy ý: giữ trạng thái từ last valid observation, xuất `age_seconds`, `source_at`, `received_at`. Điều này tránh coi nghỉ trưa là mất giá, nhưng cũng không khẳng định một snapshot cũ là kết nối LIVE. Tuổi dữ liệu và trạng thái kết nối là các thông tin riêng.

## State và bộ đếm

Khi có cả last valid trade và tham chiếu hợp lệ:

- `price > refPrice`: ADVANCING (A).
- `price < refPrice`: DECLINING (D).
- `price == refPrice`: UNCHANGED (U).
- Thiếu dữ liệu hoặc ambiguity chưa giải quyết: UNKNOWN.

Mỗi thay đổi trạng thái giảm bộ đếm cũ và tăng bộ đếm mới. Net Breadth = A − D, đơn vị số mã. Kiểm tra `A + D + U + UNKNOWN = 5`, không có bộ đếm âm, bộ đếm bằng recompute từ state và bằng phân loại lại từ price/reference. Replay còn có oracle prefix riêng chọn trade tốt nhất theo `(source_at, v)` để so với engine ở từng trade và snapshot; không chỉ kiểm tra ở cuối phiên.

## Replay và restart

Replay đọc journal theo thứ tự dòng/receive time, không sort theo timestamp nguồn. Với boundary t, snapshot chứa các trade nhận `<= t`. Frame tiếp theo chưa được áp dụng khi xuất snapshot trước nó. Các trade đến sau boundary không viết lại snapshot quá khứ. Biên phút 08:56–15:05 tạo 370 snapshot; trạng thái đã biết được giữ qua thời gian im lặng. Snapshot khởi đầu có UNKNOWN = 5.

Mỗi stock trong JSONL có `raw_id`, `raw_line` 1-based, source/receive time, giá và tham chiếu. `processed_raw_line` cho biết prefix journal đã được xử lý. Bước provenance đọc lại raw để kiểm tra từng giá trong toàn bộ snapshot có đúng dòng nguồn và không vượt thời điểm snapshot.

Checkpoint gồm phiên/version, hash cả bốn đầu vào, byte offset/line cursor, state/counters, local dedup IDs, oracle, snapshot đã tạo và next minute. Ghi JSON atomic. Resume từ chối nguồn thay đổi, cursor lệch dòng, version khác, counters sai hoặc reference activation mâu thuẫn. Đầu vào đóng băng: không dùng checkpoint này để theo đuôi journal đang tiếp tục ghi. File đuôi dở/hỏng làm replay dừng; không sửa/truncate dữ liệu nguồn.

Runner lưu checkpoint giữa journal thực, hoàn thành lần chạy liên tục, sau đó restore checkpoint và đọc lại suffix. So sánh toàn bộ snapshot, final state, counters, dedup state và thống kê; không chỉ so scalar A−D.

## Chạy nghiệm thu

Từ repository:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/replay_stock_breadth.py --date 2026-11-19
```

Không gọi SSI hoặc WebSocket. Đầu vào bắt buộc ở `data/intraday/stock_pilot/2026-11-19/`: `websocket_raw.jsonl`, `references.json`, `report.json`, `subscriptions.json`. Nến lịch sử đã thu thật dùng để đối soát cuối phiên nằm ở `data/intraday/stock_pilot/audits/2026-11-19/rest/`. Thiếu nguồn lịch sử thì tiêu chí đối soát chưa PASS.

Kết quả riêng: `data/intraday/stock_pilot/breadth_acceptance/2026-11-19/`:

| File | Bằng chứng |
| --- | --- |
| `acceptance.md`, `acceptance.json` | Tám tiêu chí và trạng thái PASS/PARTIAL/FAIL |
| `schema_validation.json` | Mapping, mẫu trade đầu/cuối, raw line, kiểm tra đơn vị và timestamp |
| `minute_snapshots.jsonl`, `.csv` | Chuỗi snapshot phút, JSONL giữ state từng mã và provenance |
| `final_snapshot.json` | Trạng thái cuối và A−D |
| `final_price_comparison.json` | Last raw trade vs REST 1m close, trạng thái theo tham chiếu và tổng volume |
| `event_audit.json` | Số parsed/rejected/applied, anomaly, transitions, recompute checks |
| `restart_checkpoint.json`, `restart_evidence.json` | Checkpoint giữa dữ liệu thật và kiểm tra chạy tiếp |
| `provenance.json` | Truy từng giá snapshot về raw |
| `tests.json`, `tests.txt` | Test IDs và kết quả kiểm thử mới/hồi quy |
| `manifest.json` | SHA-256 đầu vào, artifacts, implementation và module được bảo vệ trước/sau |

`--skip-tests` chỉ để phát triển; báo cáo không được PASS và không đề xuất mở rộng. Runner bình thường chạy kiểm thử mới cùng hồi quy collector cổ phiếu, audit, VN-Index và Market Regime/EOD hiện có.

## Giới hạn bằng chứng

Hai close nến phút REST trước đây khác giá dựng từ trade: FPT 13:57 và VNM 13:27. Khối lượng phút vẫn khớp; cả hai giá của từng trường hợp đều nằm cùng phía tham chiếu nên không làm đổi phân loại breadth tại các trường hợp đó. Không sửa raw hay thay giá bằng nến REST. Giá cuối phiên của cả 5 mã được đối soát riêng.

Không có source event identity/sequence/replay đáng tin cậy đã xác minh, nên không tuyên bố đủ từng bản tin nguồn. Thiếu frame market không chặn cách tính bằng REST refPrice đúng ngày, nhưng vẫn là giới hạn chưa giải thích. Đối soát cùng nguồn SSI không loại trừ lỗi thượng nguồn.

Chỉ khi tám tiêu chí đều PASS mới đề xuất thử nghiệm có kiểm soát 20–50 mã. Kết quả này không tự mở subscription, sửa task, hoặc công bố breadth toàn thị trường.
