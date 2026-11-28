# Giai đoạn 1 — Khôi phục EOD, ngày 25/11/2026

Trạng thái nghiệm thu: **BLOCKED**. Đã phục hồi thêm **376 stock-days** hợp lệ từ dữ liệu SSI thực, không làm mất stock-day VALID nào (0 hồi quy). Quality gate vẫn chặn công bố. Active/dashboard xác nhận tiếp tục ở **2026-11-17**; không trình bày candidate như dữ liệu đã xác nhận.

## Mục tiêu và kiểm tra trước chỉnh sửa

Khôi phục các phiên 18, 19, 20, 23 và 25/11 bằng pipeline hiện có. Không có phiên mới thiếu hoàn toàn; cả năm phiên có dữ liệu một phần. Ngày 24/11 là ngày nghỉ trong calendar đã kiểm tra, không tính là phiên thiếu.

Run Windows `2026-11-18_2026-11-25` đã kết thúc 16:49:26 ngày 25/11, PARTIAL, API OK, 1.519 mã, không có lỗi request được ghi nhận. Khi rà soát không còn tiến trình EOD/stock/VN-Index Python; task EOD Ready. Không chạy chồng: script phục hồi giữ cùng OS lock `data/eod_sync/sync.lock` suốt chẩn đoán, thu bổ sung và validation. Không thay đổi task/scheduler.

Active có 229.914 dòng OHLCV và panel, 250 phiên, 1.000 dòng chỉ báo/Market Regime (bốn phạm vi), 750 dòng chỉ số, universe 1.517 mã; không có khóa trùng. Đã kiểm tra tám candidate hiện hữu và giữ nguyên chúng. Dữ liệu chỉ số của ba sàn có đủ năm phiên mục tiêu. Bằng chứng trước sửa: [inventory.json](inventory.json), [status_before.json](status_before.json), [active_before.json](active_before.json), [source_before.json](source_before.json).

## Nguyên nhân và cách xử lý

1. **BNW, UPCOM, 14/04/2026:** open 17.295,6 > high 17.089,862. Truy vấn REST lại đúng ngày tái hiện lỗi. File Parquet chính thức của SSI có bộ giá adjusted khớp REST theo độ chính xác REST và cùng vi phạm OHLC. Giá unadjusted hợp lệ nhưng khác cơ sở giá/giá trị giao dịch; không trộn hai cơ sở. Timestamp native không có timezone được ghi riêng, không tự chuyển/merge. [bnw_recheck.json](bnw_recheck.json), [bnw_basis_diagnosis.json](bnw_basis_diagnosis.json), [bnw_parquet_observations.json](bnw_parquet_observations.json). Cần SSI xác nhận/sửa bộ adjusted hoặc quyết định chuyển cơ sở thống nhất đã được phê duyệt và kiểm định riêng.
2. **Truy vấn phụ thuộc khoảng ngày:** kiểm tra FPT, HPG, ACB trong cùng đợt cho thấy Summary khoảng 18–25/11 thiếu 25/11, trong khi truy vấn riêng 25/11 có bản ghi. Đây là khác biệt phản hồi quan sát được; chưa kết luận cơ chế nội bộ của SSI. [query_shape_comparison.json](query_shape_comparison.json). Đã bổ sung native checkpoint theo ngày cho đúng endpoint còn thiếu, không tạo response tổng hợp.
3. **Hai endpoint cùng rỗng:** vẫn chưa đủ bằng chứng phân biệt không giao dịch/đình chỉ với thiếu dữ liệu. Không đổi EMPTY thành giá đứng, volume 0 hoặc EXPLICIT_NO_TRADE. Cần chứng cứ no-trade hợp lệ hoặc dữ liệu nguồn bổ sung. HTTP 200 không phải bằng chứng đầy đủ phiên.

Đây không phải lỗi không kết nối SSI toàn bộ: các request phục hồi thành công. Pipeline phát hiện và chặn dữ liệu không đủ điều kiện; cách truy vấn khoảng ngày hiện tại có thể bỏ sót dữ liệu mà truy vấn đơn ngày trả về. Helper mới xử lý phục hồi thủ công; chưa đổi luồng scheduler tự động.

## Thu bổ sung và replay

Đợt đầu tái sử dụng raw/checkpoint gốc, refresh có mục tiêu 647 mã / 1.294 response native, 0 lỗi; chỉ nhận response mới khi chứa nguyên vẹn mọi hàng cũ, giữ prior riêng. VALID tăng 3.967 → 4.118. Các request mới không đồng nghĩa stock-days đều mới: nhiều hàng đã có trước được giữ nguyên.

Đợt hai yêu cầu 225 endpoint/ngày còn thiếu; 225 hoàn tất, 0 lỗi request. Replay native qua `validate_and_build` hiện có; invariant, return coverage, ghép OHLC/Summary và toàn bộ quality gate giữ nguyên. Candidate mới được tính lại toàn bộ chỉ báo hiện hành (gồm Dispersion) và Market Regime, tách khỏi active.

| Kết quả stock-day | Trước | Sau |
|---|---:|---:|
| VALID | 3967 | 4343 |
| EMPTY_UNRESOLVED | 3600 | 3248 |
| UNPAIRED_OR_CONFLICTING | 24 | 0 |

Tổng 7.591 stock-days; đây là số cặp mã–phiên, không phải số cổ phiếu. Chi tiết trước/sau, giá trị, mã/sàn/ngày, quy tắc, nguồn raw và kết quả từng lỗi: [diagnosis_final.csv](diagnosis_final.csv). Toàn bộ chuyển trạng thái: [stock_day_transitions_final.csv](stock_day_transitions_final.csv).

| Phiên | Sàn | VALID | EMPTY_UNRESOLVED | Thiếu cặp/xung đột |
|---|---|---:|---:|---:|
| 2026-11-18 | HNX | 190 | 109 | 0 |
| 2026-11-18 | HOSE | 385 | 25 | 0 |
| 2026-11-18 | UPCOM | 299 | 509 | 0 |
| 2026-11-19 | HNX | 186 | 113 | 0 |
| 2026-11-19 | HOSE | 379 | 31 | 0 |
| 2026-11-19 | UPCOM | 284 | 524 | 0 |
| 2026-11-20 | HNX | 184 | 115 | 0 |
| 2026-11-20 | HOSE | 380 | 32 | 0 |
| 2026-11-20 | UPCOM | 355 | 453 | 0 |
| 2026-11-23 | HNX | 183 | 116 | 0 |
| 2026-11-23 | HOSE | 368 | 44 | 0 |
| 2026-11-23 | UPCOM | 296 | 512 | 0 |
| 2026-11-25 | HNX | 198 | 101 | 0 |
| 2026-11-25 | HOSE | 380 | 32 | 0 |
| 2026-11-25 | UPCOM | 276 | 532 | 0 |

Run cuối: `data\eod_sync\runs\recovery_2026-11-25_20261125T102434Z`. Candidate: `data\eod_sync\candidates\recovery_2026-11-25_20261125T102434Z_0e8b7bdfe2`. Quyết định gate: `INVALID_RETAINED_HISTORY_REQUIRES_REFRESH, UNRESOLVED_STOCK_DAYS`. [daily_supplement/recovery_result.json](daily_supplement/recovery_result.json), [daily_supplement/supplement_results.json](daily_supplement/supplement_results.json).

## Thay đổi và quyết định kiến trúc

- Bổ sung `src/eod_sync/recovery.py`: kiểm tra checksum/path, chẩn đoán, clone an toàn, refresh không mất/sửa hàng cũ, bổ sung nguồn native theo ngày.
- Bổ sung `scripts/recover_eod_phase1.py`: CLI thủ công, dùng SSI client, OS lock và pipeline hiện có; không thay status của scheduler.
- Chỉnh `src/eod_sync/collect.py`: đọc manifest supplement, xác minh checksum, mã/ngày/endpoint/timeframe và đường dẫn giới hạn trong thư mục. Bản ghi trùng vẫn do observations xử lý; xung đột vẫn bị gate chặn; rỗng không suy diễn no-trade. Luồng canonical cũ được giữ.
- Bổ sung `tests/test_eod_recovery.py`: tám kiểm thử về bảo toàn hàng cũ, raw native, clone, checksum, danh tính payload, path traversal, nguồn rỗng và xung đột.
- Bổ sung thư mục báo cáo này, gồm `verify_recovery.py` để tái kiểm tra. Raw và Parquet nằm dưới `data/`, không upload cloud hoặc đưa vào Git. Các clone làm tăng dung lượng đĩa; không xóa lịch sử/candidate để thu gọn.

Không tạo lại API client hoặc engine tài chính. Không sửa công thức/ngưỡng/config, Dashboard, VN-Index, thử nghiệm 20 mã; không mở rộng 50 mã. Không merge/push main. Không thay storage/quyền cloud/scheduler.

## Kiểm thử và bảo toàn

**89/89 kiểm thử PASS**, 0 failure, 0 error. Bao phủ EOD sync, history, preview, Market Regime, dashboard-data và React dashboard-data; đây không phải nghiệm thu giao diện bằng trình duyệt hoặc production cloud. [tests.json](tests.json), [tests.txt](tests.txt).

Kiểm tra hậu phục hồi: **PASS**. Hash 94 output active; raw manifest gốc, hai run phục hồi; 246 file nguồn trước sửa (chỉ `src/eod_sync/collect.py` thay đổi trong nhóm hiện hữu). So sánh toàn bộ cột lịch sử đến 17/11 của OHLCV, Summary, panel, chỉ báo, Market Regime và index returns; khóa/nhãn/chuỗi phải bằng nhau, số với rtol/atol 1e-10. [preservation_and_replay.json](preservation_and_replay.json). Giá trị lịch sử được giữ nguyên không đồng nghĩa candle BNW đã đạt gate mới: blocker được giữ rõ ràng.

## Nghiệm thu và công việc tiếp theo

| Tiêu chí | Trạng thái |
|---|---|
| AC-R01 | PASS |
| AC-R02 | PASS |
| AC-R03 | PASS |
| AC-R04 | BLOCKED |
| AC-R05 | BLOCKED |
| AC-R06 | PASS |
| AC-R07 | PASS |
| AC-R08 | PASS |

AC-R04 và AC-R05 BLOCKED vì vẫn còn dữ liệu nguồn chưa giải quyết; không hạ gate để công bố. Các root cause chưa xác định (đặc biệt EMPTY) được ghi rõ, không gán toàn bộ lỗi cho SSI hoặc pipeline khi thiếu bằng chứng.

Bước tiếp theo là xác minh no-trade/nguồn cho các stock-days còn rỗng và xử lý bộ giá adjusted BNW với SSI; sau khi có dữ liệu hợp lệ, replay lại và chỉ publish khi mọi gate PASS. Chưa bắt đầu giai đoạn 2–8. Các quyết định về cloud có phí, upload dữ liệu SSI, storage và production scheduler cần trình riêng để xác nhận theo yêu cầu.
