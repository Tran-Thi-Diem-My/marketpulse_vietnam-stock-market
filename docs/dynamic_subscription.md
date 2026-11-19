# Dynamic Subscription cho nhóm cổ phiếu thử nghiệm

Thêm, bỏ hoặc thay danh sách **1–50 cổ phiếu HOSE** trên WebSocket hiện có, không dừng collector. Chức năng thuộc `StockTrialCollector`, tách khỏi collector VN-Index và Net Breadth EOD/Market Regime. Task 20 mã đã cài tiếp tục dùng script hiện tại; lần khởi động tiếp theo tự có chức năng này. Baseline ngày mới vẫn là 20 mã trong config.

## Lệnh sử dụng trong phiên

Từ root repository, khi collector đã kết nối:

```powershell
# Xem danh sách thực đang có hiệu lực, revision và tình trạng xác nhận
.venv\Scripts\python.exe -X utf8 scripts/change_stock_subscriptions.py --status

# Thêm hai mã
.venv\Scripts\python.exe -X utf8 scripts/change_stock_subscriptions.py --add VJC SAB

# Bỏ một mã
.venv\Scripts\python.exe -X utf8 scripts/change_stock_subscriptions.py --remove PLX

# Thêm/bỏ trong cùng giao dịch
.venv\Scripts\python.exe -X utf8 scripts/change_stock_subscriptions.py --add VJC --remove PLX

# Thay toàn bộ danh sách (ít nhất 1 mã, tối đa 50)
.venv\Scripts\python.exe -X utf8 scripts/change_stock_subscriptions.py --set FPT HPG SSI TCB VNM
```

CLI đợi tối đa 15 giây mặc định; `--wait 30` đợi lâu hơn, `--wait 0` chỉ xếp yêu cầu. Kết quả **APPLIED** mới là đã áp dụng. QUEUED/PREPARING/APPLYING chưa phải thành công. Khi hết thời gian đợi, collector vẫn tiếp tục xử lý; kiểm tra `subscription_results/<request_id>.json` trước khi gửi lại. Lệnh chỉ làm việc với collector đang kết nối, đúng ngày và có heartbeat điều khiển mới trong 15 giây.

Mã được chuẩn hóa uppercase; hỗ trợ danh sách cách nhau bằng dấu cách hoặc dấu phẩy. Không nhận wildcard, mã trùng, danh sách rỗng hoặc quá 50 mã. CLI không mở WebSocket và không đọc/in khóa SSI. Collector kiểm tra mã mới qua REST SSI HOSE Stock trước khi gửi lệnh subscribe.

`--probe-run <UUID>` điều khiển một bounded probe riêng, không gửi yêu cầu cho task chính. Đây là cách đã kiểm chứng SSI thật cho chuỗi 20→21→19→20 mã.

## Quy trình áp dụng và rollback

1. CLI ghi yêu cầu bất biến, có UUID, session_date, thời hạn 120 giây, target symbols và base_revision.
2. Collector nhận yêu cầu, kiểm tra revision rồi xác minh danh mục/tham chiếu ở worker REST. Trong lúc PREPARING, socket tiếp tục nhận trade và heartbeat. REST 401 được thử xác thực lại một lần trong worker, không đóng socket. Việc retry tham chiếu định kỳ sau khi đã nối socket cũng chạy nền.
3. Gửi UNSUBSCRIBE cho các topic bỏ, sau đó SUBSCRIBE cho topic thêm; các topic của mã giữ lại không bị ngắt. Bỏ trước giúp thay thế ở mức 50 mã không tạo ra 51 mã tạm thời.
4. Đợi ACK thành công và **LIST_SUBSCRIPTION khớp chính xác toàn bộ tập topic đích**, kể cả việc topic cũ đã biến mất. ACK chung hoặc danh sách thiếu/thừa đều không đủ.
5. Ghi fsync marker `UNIVERSE_COMMITTED` vào raw journal, rồi đổi universe, N, revision, giá/tham chiếu và state engine. Kết quả trả APPLIED kèm revision/raw_line.
6. Nếu ACK lỗi hoặc quá 30 giây chưa xác nhận, rollback các topic trên cùng socket về tập cũ. Chỉ báo FAILED_ROLLED_BACK khi tập cũ được xác nhận lại. Nếu rollback chưa được xác nhận, trạng thái DESYNCHRONIZED và `subscription_consistent=false`; tiếp tục nhận dữ liệu/heartbeat, thử khôi phục và không nhận giao dịch thay đổi mới.

Chỉ mất kết nối thật hoặc lỗi lưu trữ mới đi theo cơ chế reconnect/dừng an toàn của collector. Một lần đổi danh sách thành công không xin kết nối WebSocket mới. Thiếu tham chiếu của mã mới không được điền bằng previous close; mã đó giữ UNKNOWN và tham chiếu được thử lại nền.

Protocol dựa trên tài liệu SSI: [SUBSCRIBE/UNSUBSCRIBE Market Data](https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData), [LIST_SUBSCRIPTION và kết nối](https://developers.ssi.com.vn/en/docs/api-reference/connectWebSocket).

## Net Breadth khi danh sách đổi

- Mã giữ lại giữ last valid price/state.
- Mã bị bỏ không còn tham gia A/D/U/UNKNOWN hoặc N. Raw lịch sử của mã vẫn giữ nguyên.
- Mã mới, kể cả mã đã bỏ rồi thêm lại, bắt đầu UNKNOWN; không hồi sinh giá cached cũ. Chỉ trade hợp lệ nhận sau đó mới cập nhật giá.
- Luôn kiểm tra A+D+U+UNKNOWN=N và Net Breadth=A−D. Snapshot có `symbols`, `N`, `universe_revision` và provenance; không viết lại snapshot quá khứ.
- Trong APPLYING/ROLLING_BACK, engine vẫn thể hiện universe đã commit trước đó nhưng `subscription_consistent=false` cho biết transport đang chuyển tiếp. Không coi snapshot chuyển tiếp là nhóm topic đã ổn định.

N thay đổi làm chuỗi breadth có điểm đổi thành phần. Khi so sánh hai thời điểm cần đọc universe/revision, không coi đây là một chỉ số thị trường cố định. `breadth_publishable` vẫn false.

## Theo dõi và khôi phục

Dưới `data/intraday/stock_trial_20/`:

| Đường dẫn | Nội dung |
| --- | --- |
| `dynamic_subscription_status.json` | Active symbols/revision, target đang chờ, phase, connection ID, heartbeat và subscription_consistent |
| `subscription_requests/<UUID>.json` | Yêu cầu và thời hạn, không sửa sau khi gửi |
| `subscription_results/<UUID>.json` | PREPARING/APPLYING/APPLIED/REJECTED/ROLLING_BACK/FAILED_ROLLED_BACK/FAILED_CONNECTION_LOST |
| `YYYY-MM-DD/websocket_raw.jsonl` | Lệnh gửi, ACK/LIST nhận, marker trạng thái và commit có fsync |
| `YYYY-MM-DD/membership_initial.json` | Universe đầu phiên để phát lại lịch sử |
| `YYYY-MM-DD/membership_history/` | Index commit/revision, trỏ raw_line/raw_id |
| `YYYY-MM-DD/breadth_latest.json`, `breadth_minutes.json` | Snapshot có N và revision tại thời điểm nhận |

Restart trong cùng phiên dựng lại membership từ raw theo thứ tự, cùng lịch sử tham chiếu. Nếu đã có commit nhưng chưa kịp trả kết quả, kết quả APPLIED được phục hồi từ journal. Nếu crash trước commit, chỉ universe cũ có hiệu lực; yêu cầu chưa hoàn tất còn hạn có thể được xử lý lại sau khi kết nối mới xác nhận universe cũ. Khi mất kết nối có kiểm soát, yêu cầu đang dở trả FAILED_CONNECTION_LOST để người dùng kiểm tra rồi gửi lại.

Hai yêu cầu cùng base_revision không được âm thầm ghi đè nhau: sau khi yêu cầu đầu commit, yêu cầu sau sẽ REJECTED nếu revision đã cũ. Đọc `--status` và gửi lại theo trạng thái mới. Yêu cầu phiên cũ hoặc hết hạn bị từ chối. Thay đổi trong phiên không tự sửa danh mục baseline của ngày sau.

Không dùng fixed-universe `Replay` để phát lại phiên dynamic; chương trình từ chối để tránh dùng danh sách cuối cho cả lịch sử. Recovery của `StockTrialStore` hiểu marker membership; kiểm thử và script kiểm chứng probe thực dùng cơ chế này trên bản sao, không sửa raw nguồn.

## Bằng chứng nghiệm thu

[Báo cáo triển khai](../report/dynamic_subscription_20261119.md) giữ raw/hash, số topic SSI xác nhận và connection ID của ba lần đổi 20→21→19→20, kiểm tra restart và kiểm thử hồi quy. Đây là probe SSI thật **ngoài phiên**; tải trade và độ trễ trong phiên vẫn cần được theo dõi khi thị trường mở. Không suy rộng kết quả thành Net Breadth toàn thị trường.
