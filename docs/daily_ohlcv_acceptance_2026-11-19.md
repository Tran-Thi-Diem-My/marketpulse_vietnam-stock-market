# Nghiệm thu Automatic Daily OHLCV Synchronization — 19/11/2026

**Kết quả tổng thể: PARTIAL.** Đã triển khai, kiểm thử và chạy trên dữ liệu SSI thật. Chưa công bố phiên 18–19/11 vì dữ liệu nguồn chưa đủ điều kiện chất lượng. Không chuyển kết quả thử thành số liệu toàn thị trường đã xác nhận.

## Kết quả thực tế

- Thu cả OHLC và Securities Summary cho **1.517 mã**: HOSE 410, HNX 299, UPCOM 808. Universe được đối chiếu với MasterData cùng ngày và loại Stock trong catalog/danh tính cổ phiếu đã lưu; không còn mã có loại instrument chưa giải quyết trong lần thu này.
- Đã tải xong khoảng 18–19/11, **0 lỗi request** trong báo cáo collection. Có **1.723 cặp mã–phiên hợp lệ**, **1.311 cặp rỗng chưa xác minh**; không tự gán giá, return hoặc volume cho các cặp rỗng.
- Candidate mới chứa **231.637** mã–phiên, không trùng khóa. Dữ liệu gốc vẫn là 229.914 mã–phiên đến 17/11; không ghi đè.
- `latest_expected_trading_date = 2026-11-19`; `latest_available_trading_date = 2026-11-19`; `latest_synced_trading_date = 2026-11-17`.
- Hai lý do chưa công bố: `UNRESOLVED_STOCK_DAYS`, `INVALID_RETAINED_HISTORY_REQUIRES_REFRESH`.

| Phiên | Sàn | Universe | Giá hợp lệ | Chưa xác minh | Bao phủ giá |
|---|---|---:|---:|---:|---:|
| 18/11 | HOSE | 410 | 385 | 25 | 93,90% |
| 18/11 | HNX | 299 | 190 | 109 | 63,55% |
| 18/11 | UPCOM | 808 | 299 | 509 | 37,00% |
| 19/11 | HOSE | 410 | 379 | 31 | 92,44% |
| 19/11 | HNX | 299 | 186 | 113 | 62,21% |
| 19/11 | UPCOM | 808 | 284 | 524 | 35,15% |

Tất cả trường hợp chưa xác minh trong lần thu này là `EMPTY_UNRESOLVED`; chưa có bằng chứng đủ để gọi chúng là mã đình chỉ/hủy niêm yết/không giao dịch. Coverage return trong các bản ghi quan sát hợp lệ không phải coverage universe. Bảng này không được dùng để suy ra tỷ lệ mất giao dịch của WebSocket.

BNW ngày 14/04/2026 có open 17.295,6 lớn hơn high 17.089,862. Đã gọi lại **cả hai endpoint SSI thật**, nguồn vẫn trả cùng envelope sai. Không sửa bằng suy đoán và không xóa nến gốc. Raw đối chiếu ở [probe BNW](../data/eod_sync/probes/bnw_history_repair/).

FPT ngày 19/11 minh họa vì sao không thay thế giá trị khớp lệnh: `OHLC.value = 842602890000`, trong khi `Summary.totalMatchValue = 852509975000`. Panel dùng đúng trường Summary; [kiểm chứng offline](../data/eod_sync/runs/2026-11-18_2026-11-19/offline_verification.json) xác nhận.

## Kiểm thử và tính nhất quán

- **56 kiểm thử Python đạt**: đồng bộ, lịch phiên, dữ liệu sai/trùng, ba phiên chạy bù, HTTP/auth retry, lịch sử EOD, Regime và biểu đồ kỹ thuật. [Kết quả JSON](../data/eod_sync/python_tests_result.json), [log](../data/eod_sync/python_tests_final.log).
- **24 kiểm thử Node đạt**, TypeScript `--noEmit` đạt, Vite production build đạt.
- **3 kiểm thử Edge đạt**: trạng thái EOD, toàn bộ luồng biểu đồ kỹ thuật, mở đúng mã từ chi tiết cổ phiếu. Sau khi replay kết thúc đã chạy lại kiểm tra trạng thái PARTIAL và chụp [ảnh giao diện](../Dashboard/test-results/eod-sync-status.png).
- Hai lần replay cùng input cho **34 CSV có SHA256 giống nhau**. [Hash lần đầu](../data/eod_sync/runs/2026-11-18_2026-11-19/first_replay_outputs.json), [manifest lần sau](../data/eod_sync/runs/2026-11-18_2026-11-19/validation.json).
- Đã so toàn bộ **1.000 dòng chỉ báo cũ và 1.000 dòng Market Regime cũ** với prefix tương ứng trong candidate: khớp. Kiểm chứng không trùng khóa, bất biến đếm, miền giá trị breadth và không tạo giá cho mã rỗng đều đạt.
- **42 tệp dữ liệu nguồn/công thức/cấu hình quy tắc** được đối chiếu SHA256 và không thay đổi. XML cả ba task WebSocket cũng [không đổi](../data/eod_sync/scheduler/websocket_tasks_unchanged.json).

Các bài có fixture/mock được dùng để kiểm tra nhánh không thể chủ động tạo trên SSI thật: outage, timeout, rate limit, dữ liệu hiệu chỉnh hợp lệ, crash, cạnh tranh tiến trình và ngày nghỉ. Fixture nằm trong thư mục tạm; không nhập vào dữ liệu thật.

## Ma trận 16 tiêu chí

PASS dưới đây ghi rõ bằng chứng chức năng; không có nghĩa điều kiện completeness của dữ liệu thực đã đạt.

| Tiêu chí | Kết quả | Bằng chứng và giới hạn |
|---|---|---|
| AC-01 Nhận diện phiên mới | PARTIAL | Đã nhận diện/thu 18–19/11 và tính candidate; chưa được phép công bố vì hai lý do nêu trên. Fixture đầy đủ công bố được. |
| AC-02 Chạy lại không trùng | PASS | Test upsert/replay; replay thật 34 CSV cùng hash, khóa mã–sàn–ngày duy nhất. |
| AC-03 Chạy bù nhiều phiên | PARTIAL | Fixture ba phiên chạy bù đạt; thực tế đã thu đủ request hai phiên thiếu nhưng chưa xác nhận đủ giá toàn universe. |
| AC-04 Cuối tuần/ngày nghỉ | PARTIAL | Test weekend, holiday, trước giờ đóng cửa và ngoài phạm vi lịch đạt. Lịch kế thừa repo chỉ phủ 16–30/11; chưa xác minh độc lập lại thông báo sàn hoặc lịch ngoài phạm vi này. |
| AC-05 Nguồn chưa hoàn chỉnh | PASS | Thực tế 1.311 cặp rỗng giữ PARTIAL; không có active pointer mới; Dashboard giữ 17/11. |
| AC-06 Retry/giữ dữ liệu cũ | PASS | Mock 429/5xx/timeout, auth refresh 401, 403 không retry vô ích, exhaustion; crash trước commit giữ bản cũ. |
| AC-07 Tính lại chỉ báo | PASS | Tái sử dụng nguyên hàm hiện có cho cả 9 chỉ báo; 1.000 dòng lịch sử đối chiếu khớp; snapshot 18–19/11 lưu riêng. Không công bố các snapshot này như số liệu hoàn chỉnh. |
| AC-08 Hiệu chỉnh lịch sử | PASS với fixture | Cần refresh rõ khoảng; đổi return lịch sử làm A/D phía sau thay đổi đúng và giữ ngày mới nhất. BNW thật vẫn chờ nguồn sửa hợp lệ. |
| AC-09 Tích hợp Regime | PASS | Dùng nguyên cấu hình/quy tắc; so 1.000 dòng cũ khớp; các phiên mới có kết quả trong candidate. |
| AC-10 Thiếu feature bắt buộc | PASS | Bộ test Regime hiện có xác nhận UNCLASSIFIED/lý do đúng; không thêm quy tắc suy đoán vào UI. |
| AC-11 Dashboard | PASS | Edge và ảnh thực xác nhận ba ngày, PARTIAL, coverage từng sàn, cảnh báo; biểu đồ vẫn đọc phiên đã xác nhận 17/11. |
| AC-12 Job tự động | PARTIAL | Đã cài task 16:30, logon catch-up, retry 4 × 30 phút. Launcher thực đã chạy, nhận khóa `ALREADY_RUNNING`, thoát 0. Chưa quan sát trigger 16:30 ngày 20/11 hoặc một lượt tự chạy đầy đủ không có khóa. |
| AC-13 Chạy đồng thời | PASS | Hai tiến trình OS thật tranh khóa; kill tiến trình giữ khóa rồi lấy lại được; task thật không chạy chồng replay. |
| AC-14 API không khả dụng | PASS với mock | Kiểm tra error/retry và cảnh báo trạng thái; log HTTP thật lưu riêng, không chứa credentials. Không cố tình gây gián đoạn SSI thật. |
| AC-15 Tái lập | PASS | Hai replay thật không mạng; input SHA256 được kiểm tra, sửa raw bị từ chối; tất cả 34 CSV giống hash. |
| AC-16 Kiểm tra từng sàn | PASS | Coverage JSON và audit từng mã–phiên cho cả HOSE/HNX/UPCOM, mẫu số là universe từng ngày. Không đánh đồng kiểm tra coverage với đạt completeness. |

## Bằng chứng vận hành

- [Validation và vị trí candidate mới nhất](../data/eod_sync/runs/2026-11-18_2026-11-19/validation.json).
- [Audit mã–phiên và đường dẫn raw](../data/eod_sync/runs/2026-11-18_2026-11-19/stock_day_audit.csv).
- [Universe theo ngày](../data/eod_sync/runs/2026-11-18_2026-11-19/universe_daily.csv), [coverage](../data/eod_sync/runs/2026-11-18_2026-11-19/coverage.json), [snapshot chỉ báo](../data/eod_sync/runs/2026-11-18_2026-11-19/indicator_snapshots.csv).
- [HTTP events](../data/eod_sync/runs/2026-11-18_2026-11-19/http_events.jsonl), [kết quả collection](../data/eod_sync/runs/2026-11-18_2026-11-19/collection.json), [input SHA256](../data/eod_sync/runs/2026-11-18_2026-11-19/raw_manifest.json).
- [Task Windows thực](../data/eod_sync/scheduler/verification.json): Ready, LastTaskResult 0, next 20/11/2026 16:30 +07; tài khoản Interactive nên cần Windows đã đăng nhập. Không cần IDE/Dashboard mở.

Hai lần kiểm tra task đầu bị console đóng làm hủy tiến trình; đã đổi sang launcher WScript tách console và xác minh thoát 0. Các checkpoint dang dở được giữ nguyên; không tác động các task WebSocket. Test server cục bộ được dừng sau kiểm thử.

## Điều kiện còn thiếu trước khi coi vận hành đầy đủ

1. Bằng chứng trạng thái theo ngày cho các mã SSI trả rỗng, hoặc nguồn SSI bổ sung dữ liệu để giải quyết từng cặp; không hạ tiêu chuẩn bằng cách tự loại các mã này khỏi universe.
2. Nguồn sửa hợp lệ cho nến BNW lịch sử, rồi chạy refresh có truy vết và tính lại lịch sử.
3. Xác minh/gia hạn lịch sàn ngoài 30/11; calendar unknown phải tiếp tục chặn cập nhật.
4. Quan sát task tự kích hoạt 16:30 và hoàn tất một lượt thực trong điều kiện không bị khóa.

Các metadata/bảng phụ kế thừa từ bộ EOD gốc vẫn có phạm vi lịch sử riêng, nhất là chất lượng lịch sử, corporate actions và foreign-flow; không dùng chúng để chứng minh completeness của phiên mới. Báo cáo validation/coverage mới là bằng chứng đồng bộ hiện tại. Universe lịch sử trước lần nâng cấp vẫn mang giới hạn survivorship như bộ cũ; nâng cấp không tự chứng minh toàn bộ cổ phiếu đã hủy niêm yết trong quá khứ.

Đặc tả SSI dùng để đối chiếu: [OHLC](https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc), [Securities Summary](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary), [MasterData](https://developers.ssi.com.vn/en/docs/api-reference/data-masterData), [Securities By Board](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesByBoard). Các khác biệt value và BNW bên trên dựa trên payload thực đã lưu, không dựa riêng vào ví dụ tài liệu.
