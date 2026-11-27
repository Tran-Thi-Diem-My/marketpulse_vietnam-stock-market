# Đồng bộ OHLCV cuối ngày

Đồng bộ SSI chạy độc lập Dashboard và WebSocket. Đây là EOD, không phải dữ liệu realtime và không phải kết quả từ nhóm thử nghiệm 5/20 mã.

## Cấu trúc và phạm vi

- `src/eod_sync/core.py`: lịch phiên có phạm vi (`validate_calendar`, `calendar_day_status`, `expected_sessions_in_range`, `latest_expected`), tách biệt thời điểm kích hoạt scheduler và cutoff phiên (`resolve_eod_timing`), sổ cái trạng thái từng phiên/sàn (`build_session_ledger`), kế hoạch auto-backfill (`build_update_plan`), chuẩn hóa đường dẫn POSIX / tương thích manifest Windows legacy (`posix_relpath`, `resolve_manifest_path`, `normalize_manifest_dict`), khóa OS, chuẩn hóa, validation và upsert.
- `src/eod_sync/client.py`: SSI chính thức, giới hạn tốc độ, checkpoint, retry có giới hạn và log HTTP không chứa token.
- `src/eod_sync/collect.py`: catalog loại chứng khoán, MasterData theo ngày, thu OHLC và Summary từng mã.
- `src/eod_sync/pipeline.py`: kiểm tra dữ liệu, tính lại toàn bộ lịch sử bằng hàm có sẵn, tự động tạo phân loại khả dụng (`stock_day_resolution.csv`), Coverage Sidecar (`coverage_sidecar.csv`), Scoped Quality Gate (`scoped_readiness.csv`), Quarantine Registry (`quarantine_registry.json`), Indicator Dependency Map (`indicator_dependency_map.json`), lưu candidate, cập nhật `data/eod_sync/session_ledger.json` (schema v2 hỗ trợ hai kênh `historical_verified` và `provisional` kèm chính sách bounded retry) và công bố phiên bản với manifest chuẩn POSIX.
- `src/eod_sync/scoped_quality.py`: Availability Classification (7 trạng thái), Coverage Sidecar, Indicator Dependency Map, Quarantine Registry và Scoped Quality Gate (`VERIFIED`, `PROVISIONAL`, `BLOCKED`) theo chính sách `EOD_QUALITY_1C_V1`.
- `src/eod_sync/bounded_fallback.py`: truy vấn bổ sung theo giả thuyết hữu hạn với negative checkpoint bền vững và điều kiện retry theo cooldown/bằng chứng mới/force.
- `src/eod_active.py`: đọc một phiên bản đã công bố (hỗ trợ cả đường dẫn POSIX mới lẫn manifest Windows legacy dùng `\\`) hoặc dữ liệu gốc khi chưa có phiên bản đủ điều kiện.
- `scripts/sync_daily_ohlcv.py`: CLI chạy tay, scheduler (hỗ trợ chạy bù lúc 07:30 hoặc bất kỳ thời điểm nào cho các phiên đã đóng), auto-backfill lỗ giữa chuỗi và replay.
- `configs/daily_ohlcv_sync.json`: tốc độ, cutoff phiên `15:05`, mốc sẵn sàng EOD `16:30`, múi giờ `Asia/Ho_Chi_Minh` và chính sách nghiệm thu.
- `configs/hose_collection_calendar.json`: lịch giao dịch có nguồn xác minh bao phủ `2025-11-14` đến `2027-01-03` (gồm 250 phiên lịch sử, lịch tháng 11–12/2026, ngày nghỉ lễ `2026-11-24` theo Nghị quyết 28/2026/QH16 & thông báo HOSE/HNX/VSDC, và Tết Dương lịch `2027-01-01`).

Không sửa `src/market_indicators.py`, `src/market_regime_classifier.py`, cấu hình quy tắc Regime hoặc các bộ thu WebSocket. Tái sử dụng cả **9** chỉ báo hiện có, bao gồm Return Dispersion. MA5 và A/D được tính từ toàn bộ lịch sử; không nối một đoạn cumsum bắt đầu lại từ 0.

## Lệnh vận hành

Tại thư mục gốc, PowerShell:

```powershell
# Tự tìm khoảng thiếu sau phiên đang được công bố
.\.venv\Scripts\python.exe -X utf8 scripts/sync_daily_ohlcv.py

# Thu tăng dần/backfill một khoảng; dữ liệu trùng không được nhân đôi
.\.venv\Scripts\python.exe -X utf8 scripts/sync_daily_ohlcv.py --from-date 2026-11-18 --to-date 2026-11-19

# Cho phép tiếp nhận hiệu chỉnh lịch sử từ nguồn, rồi tính lại mọi phiên phía sau
.\.venv\Scripts\python.exe -X utf8 scripts/sync_daily_ohlcv.py --refresh-from 2026-11-16 --refresh-to 2026-11-19

# Chỉ thu bằng chứng, chưa công bố
.\.venv\Scripts\python.exe -X utf8 scripts/sync_daily_ohlcv.py --from-date 2026-11-18 --to-date 2026-11-19 --collect-only

# Phát lại offline một run đã thu; kiểm tra SHA256 input trước khi xử lý
.\.venv\Scripts\python.exe -X utf8 scripts/sync_daily_ohlcv.py --replay data/eod_sync/runs/2026-11-18_2026-11-19

# Xem trước/cài lịch 16:30 giờ Việt Nam
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/register_daily_ohlcv_task.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/register_daily_ohlcv_task.ps1 -Install
```

Mã thoát: `0` đã cập nhật/không đến giờ/đã có tiến trình giữ khóa; `2` PARTIAL hoặc STALE; ngoại lệ trả mã lỗi. `--collect-only` cố ý trả `2` vì chưa nghiệm thu. Chạy lại run bị gián đoạn dùng checkpoint; lần thử sau một run đã tải xong tạo run mới để kiểm tra lại dữ liệu nguồn đến muộn. Không tái sử dụng mãi phản hồi rỗng của lần trước.

Task `MarketPulse-DailyOHLCV-Sync` chạy hàng ngày lúc 16:30 và khi đăng nhập (có chặn trước 16:30), chạy bù khi Windows trở lại, tối đa 4 lần thử sau cách nhau 30 phút. Khóa OS ngăn đồng thời giữa CLI và task; khóa tự giải phóng khi tiến trình chết. Launcher WScript chạy PowerShell ẩn, tách khỏi console. Task sử dụng tài khoản Windows hiện tại ở chế độ Interactive: **phải đăng nhập Windows**; có thể đóng IDE, Dashboard và trình duyệt. Máy tắt hoặc đã đăng xuất không thể chạy tại 16:30; lần đăng nhập sau sẽ chạy bù sau giờ quy định. Không cấu hình chạy dưới tài khoản khác hoặc lưu mật khẩu Windows.

## Ba mốc ngày và lịch phiên

- `latest_expected_trading_date`: phiên đã kết thúc theo lịch có nguồn và phạm vi xác định; mốc chốt là 15:05 Việt Nam.
- `latest_available_trading_date`: ngày mới nhất có dữ liệu giá hợp lệ nhận được để xây dựng candidate; **không có nghĩa toàn bộ sàn đã đủ**.
- `latest_synced_trading_date`: ngày mới nhất của phiên bản đã công bố. Khi PARTIAL, mốc này giữ nguyên.

Lịch hiện dùng `configs/hose_collection_calendar.json`, kế thừa phạm vi 16–30/11/2026 của repository; có ngày đóng cửa bổ sung 24/11. Chưa xác minh độc lập lại thông báo lịch trong lần nâng cấp này. Ngoài phạm vi lịch, hệ thống dừng với lỗi `CALENDAR_COVERAGE_UNKNOWN`; cần cập nhật lịch từ thông báo sàn có dẫn nguồn. Không suy diễn mọi thứ Hai–thứ Sáu là phiên giao dịch, cũng không coi API rỗng là ngày nghỉ. Lịch quan sát từ cả ba chỉ số phải khớp các ngày có MasterData, đồng thời không thiếu các phiên kỳ vọng đã khai báo.

## Chất lượng và độ bao phủ

Universe từng ngày là MasterData cùng ngày kết hợp bằng chứng loại `Stock` từ SSI catalog hoặc danh tính cổ phiếu đã lưu. Lưu `universe_daily.csv`, catalog nguyên bản, timestamp quan sát và lý do phân loại. Board lấy theo ngày; không dùng sàn hiện tại để ghi đè sàn lịch sử. Cặp mã chuyển sàn ở hai ngày khác nhau là hai khóa hợp lệ; một mã thuộc hai sàn cùng ngày bị từ chối.

Chỉ nhận nến có giá hữu hạn, dương; high không nhỏ hơn open/low/close, low không lớn hơn open/high/close; volume/value không âm. Khóa `(board,symbol,tradingDate)` duy nhất. OHLC/Summary phải có close và khối lượng khớp nhau. Giá trị khớp lệnh lấy **`Summary.totalMatchValue`**; trường `OHLC.value` vẫn lưu riêng, không thay bằng close × volume. Return dùng đúng chính sách hiện có: SSI percentage, hoặc priceChange/refPrice; không tự suy từ close. Quy tắc UNCLASSIFIED vẫn do module hiện có quyết định.

`VALID` là một cặp giá đã qua kiểm tra. Sentinel giá bằng 0 và OHLC/Summary cùng xác nhận volume/value bằng 0 được ghi `EXPLICIT_NO_TRADE`, không tạo nến. Hai endpoint cùng trả rỗng là `EMPTY_UNRESOLVED`: không tự kết luận đình chỉ, hủy niêm yết hoặc không khớp lệnh. Lỗi HTTP được tách thành `REQUEST_FAILED`, không đổi thành dữ liệu rỗng. Báo cáo theo từng sàn/ngày tách eligible, valid_prices, explicit_no_trade và unresolved. `price_coverage_pct` dùng universe làm mẫu số, khác coverage return trong các bản ghi đã quan sát.

Giới hạn còn lại: catalog là ảnh chụp tại thời điểm thu; cổ phiếu lịch sử đã hủy niêm yết và biến mất khỏi cả catalog lẫn bộ danh tính cũ chưa thể khôi phục đầy đủ. Empty chưa có bằng chứng trạng thái niêm yết/đình chỉ theo ngày sẽ chặn công bố. Vì SSI không trả cờ completeness/finality toàn sàn, không thể cam kết không thiếu một giao dịch chỉ bằng HTTP 200, số nến cố định hoặc tổng khối lượng chỉ số. Tổng giao dịch chỉ số và tổng cổ phiếu cũng có thể khác phạm vi, nên không áp đặt đẳng thức không được SSI đảm bảo.

## Lưu trữ và phục hồi

`data/processed` và `data/raw` gốc không bị ghi đè. Mỗi run chứa response nguyên bản, log HTTP, universe, kế hoạch, cấu hình quy tắc đóng băng, input SHA256, audit từng mã/ngày và báo cáo validation. Candidate lưu CSV tương thích cùng toàn bộ kết quả tính lại trong `data/eod_sync/candidates/`. Chỉ khi mọi điều kiện đạt, candidate chuyển sang `releases/` và **một file** `active.json` được thay nguyên tử. Bản cũ giữ nguyên như bản sao lưu. Dừng giữa chừng trước commit không đổi dữ liệu đang hiển thị; ứng dụng đọc một base cố định cho mỗi payload.

Hiệu chỉnh một bản ghi hợp lệ cũ cần cặp `--refresh-from/--refresh-to`; không âm thầm ghi đè. Refresh cũng không xóa bản ghi hợp lệ chỉ vì lần tải mới thiếu nó. Bản lịch sử gốc có nến BNW 14/04/2026 sai envelope; SSI thật hiện vẫn trả cùng lỗi. Bản mới bị PARTIAL cho đến khi có giá sửa hợp lệ; không sửa high/open bằng suy đoán.

Dashboard đọc `/api/market/sync-status` mỗi 15 giây, hiển thị trạng thái và ba ngày, API health, độ bao phủ từng sàn, cảnh báo dữ liệu chưa xác nhận. Khi đổi active pointer, cache dữ liệu EOD và cache biểu đồ kỹ thuật được vô hiệu hóa. Truy cập Dashboard chỉ đọc trạng thái, không kích hoạt thu SSI.

## Xem trước dữ liệu 18–19/11 chưa xác nhận

Tải lại Dashboard tại `http://127.0.0.1:3000`. Trong ô **Dữ liệu**, chọn **Xem trước 18–19/11 · Chưa xác nhận**, rồi chọn **Phiên** 18/11 hoặc 19/11. Áp dụng cho tổng quan, cổ phiếu, phân tích ngành và biểu đồ kỹ thuật. Chế độ mặc định **Đã xác nhận** tiếp tục đọc phiên 17/11; việc xem trước không công bố candidate hoặc thay đổi lịch đồng bộ.

Khung cảnh báo màu vàng ghi rõ số mã có giá hợp lệ/universe và số UNKNOWN của phiên/sàn đang chọn. Mở **Danh sách mã UNKNOWN** để tìm mã, sàn, phiên và giá trống. Các mã này không được đưa vào heatmap như thể có giá hiện tại. Số tổng hợp chỉ mô tả các mã đã nhận dữ liệu, không phải kết quả toàn sàn đã xác nhận. Timeline Market Regime của phiên sau mốc xác nhận hiển thị UNCLASSIFIED trong bản xem trước; riêng ô **Trạng thái thị trường** luôn lấy bản ghi mới nhất đã xác nhận của phạm vi đang chọn, ghi rõ ngày và lý do nếu chưa phân loại. Không lùi về một ngày cũ chỉ để có nhãn khác UNCLASSIFIED; không sửa quy tắc hoặc file kết quả gốc. Xem [kiểm tra nguyên nhân UNCLASSIFIED](../report/market_regime_unclassified_20261119.md).

Trong **Biểu đồ kỹ thuật**, lựa chọn nguồn được giữ nguyên. FPT có thể xem giá đóng cửa 19/11 là 45.700đ; ABR trả rỗng nên nến 18–19/11 là UNKNOWN, giá/volume/chỉ báo để null. Không nối chỉ báo qua nến thiếu, không dùng close phiên cũ để thay thế. Chọn ngày 18/11 sẽ không lấy nến ngày 19/11. Chuyển lại **Đã xác nhận** trả biểu đồ về bộ dữ liệu đã công bố.

API chỉ đọc: `/api/market/preview?board=HOSE&date=2026-11-19`; biểu đồ dùng `/api/market/technical/history?board=HOSE&symbol=FPT&dataset=preview`. `dataset` chỉ nhận `confirmed` hoặc `preview`, không nhận đường dẫn. Cache tách nguồn, sàn và ngày; request preview không sử dụng manual snapshot/upstream thay cho candidate. Candidate chưa hoàn tất hoặc ngoài thư mục được phép không được chọn.

Kiểm chứng: **64 kiểm thử Python**, **24 Node**, **4 Edge** đạt, kèm TypeScript và production build. Xem [kết quả Python](../data/eod_sync/preview_verification/python_tests.json), [kiểm tra API đang chạy ở cổng 3000](../data/eod_sync/preview_verification/live_api.json), [ảnh giao diện](../Dashboard/test-results/eod-preview-desktop.png). Việc xem trước không nâng kết quả nghiệm thu đồng bộ từ PARTIAL lên PASS.

Các kiểm thử trong `tests/test_daily_ohlcv_sync.py` dùng fixture trong thư mục tạm, không trộn dữ liệu giả vào dữ liệu tài chính thật. Kết quả tích hợp SSI và đối chiếu candidate được ghi riêng trong báo cáo nghiệm thu.
