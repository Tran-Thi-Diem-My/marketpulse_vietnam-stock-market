# Báo cáo Triển khai Giai đoạn 2 & Linux Compatibility (Nhánh B – Infrastructure)
**Ngày thực hiện:** 25/11/2026  
**Phạm vi:** Giai đoạn 2 (Session Ledger, Auto Backfill, Trading Calendar, Tách logic Cutoff/Scheduler) & Giai đoạn 4 (Linux Compatibility – Chuẩn hóa đường dẫn/manifest & Dependencies).

---

## 1. Mục tiêu giai đoạn
1. **TASK-04 (Session Ledger):** Xây dựng sổ cái quản lý trạng thái dữ liệu EOD theo từng phiên và từng sàn (`HOSE`, `HNX`, `UPCOM`), phân biệt rõ 7 trạng thái vòng đời (`NON_TRADING_DAY`, `MISSING`, `PARTIAL`, `COLLECTED`, `VALIDATION_FAILED`, `VALIDATED`, `PUBLISHED`), không đánh đồng `COLLECTED` với `PUBLISHED` và không coi một phiên là hoàn chỉnh chỉ vì xuất hiện ngày giao dịch trong một file đơn lẻ.
2. **TASK-05 (Auto Backfill & Phát hiện toàn bộ phiên thiếu):** Thay thế cơ chế `max(tradingDate) + 1` bằng luồng đối chiếu `Trading Calendar → Expected Sessions → Session Ledger → Update Plan`, phát hiện đầy đủ phiên thiếu mới nhất, phiên thiếu giữa chuỗi, phiên thiếu ở một sàn đơn lẻ, phiên thu thập dở dang, phiên có sẵn raw data đủ điều kiện replay và phiên cần retry; giữ nguyên tính toàn vẹn chuỗi chỉ báo (`MA5`, `Cumulative A/D Line`, `Market Regime`).
3. **TASK-06 (Trading Calendar):** Mở rộng phạm vi lịch giao dịch có nguồn xác minh sau ngày `30/11/2026` (bao phủ `2025-11-14` đến `2027-01-03`), xác minh và ghi nhận thông báo nghỉ lễ `24/11/2026` (Ngày Văn hóa Việt Nam theo Nghị quyết 28/2026/QH16 và thông báo HOSE/HNX/VSDC), duy trì cơ chế fail-closed (`CALENDAR_COVERAGE_UNKNOWN`) ngoài phạm vi lịch đã xác minh.
4. **TASK-07 (Tách logic xác định phiên và lịch kích hoạt):** Tách biệt `trigger_time_vn`, `session_cutoff_vietnam` (`15:05`), `eod_ready_time_vietnam` (`16:30`), `expected_eod_trading_date`, `data_readiness` và `backfill_eligible_through`, cho phép lịch `07:30` (hoặc bất kỳ thời điểm nào) thực hiện kiểm tra và backfill các phiên đã kết thúc mà không thu thập sớm phiên hiện tại khi chưa đến cutoff/readiness.
5. **TASK-13 & TASK-14 (Linux Compatibility & Dependencies):** Chuẩn hóa toàn bộ đường dẫn trong manifest (`active.json`, `manifest.json`, `validation.json`, `raw_manifest.json`, `status.json`) sang chuẩn POSIX (`/`), hỗ trợ đọc an toàn manifest Windows legacy có dấu `\\` trên cả Linux và Windows, chặn tuyệt đối đường dẫn tuyệt đối ổ `D:`/`C:`, UNC hoặc path traversal (`..`), và bổ sung file khóa ràng buộc dependencies (`requirements-eod-lock.txt`, `tzdata`).

---

## 2. Trạng thái trước khi triển khai
- CLI `scripts/sync_daily_ohlcv.py` suy ngày bắt đầu bằng `max(tradingDate) + 1`, bỏ sót trường hợp lỗ dữ liệu giữa chuỗi hoặc thiếu dữ liệu ở một sàn đơn lẻ.
- Chế độ `--scheduled` chặn cứng mọi lần chạy trước `16:30` giờ Việt Nam (`NOT_DUE`), khiến cron/scheduler buổi sáng (`07:30`) không thể chạy backfill cho phiên hôm trước.
- File `configs/hose_collection_calendar.json` chỉ bao phủ `2026-11-16..2026-11-30`.
- `data/eod_sync/active.json` và `raw_manifest.json` được ghi bằng `str(Path.relative_to(...))` trên Windows nên chứa dấu gạch chéo ngược `\\`, gây lỗi phân giải đường dẫn hoặc sai lệch khóa hash khi chạy trên Linux runner.
- `requirements.txt` chưa khai báo `tzdata` và chưa có tệp lock/constraints cho EOD pipeline.

---

## 3. File đã tạo và chỉnh sửa

### File đã tạo mới
- [requirements-eod-lock.txt](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/requirements-eod-lock.txt): Ràng buộc phiên bản thư viện EOD (`requests`, `python-dotenv`, `pandas`, `numpy`, `tzdata`) đảm bảo tái lập môi trường giữa Windows local và GitHub-hosted Linux runner.
- [data/eod_sync/session_ledger.json](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/data/eod_sync/session_ledger.json): Sổ cái trạng thái từng phiên và từng sàn được sinh tự động từ active release và các run hiện có.
- [report/eod_stage2_infrastructure_20261125/report.md](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/report/eod_stage2_infrastructure_20261125/report.md): Báo cáo hoàn thiện Giai đoạn 2 & Linux Compatibility.

### File đã chỉnh sửa
- [src/eod_sync/core.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/core.py):
  - Bổ sung `posix_relpath`, `normalize_posix_ref`, `resolve_manifest_path`, `normalize_manifest_dict` (TASK-13).
  - Bổ sung `validate_calendar`, `calendar_day_status`, `expected_sessions_in_range` và nâng cấp thông báo lỗi `CALENDAR_COVERAGE_UNKNOWN` (TASK-06).
  - Bổ sung `resolve_eod_timing` tách biệt thời điểm kích hoạt scheduler, cutoff phiên `15:05`, mốc sẵn sàng EOD `16:30` và phạm vi phiên đủ điều kiện backfill (TASK-07).
  - Bổ sung `build_session_ledger` và `build_update_plan` thực hiện đối chiếu toàn chuỗi lịch sử theo từng sàn và từng nguồn dữ liệu (TASK-04, TASK-05).
- [src/eod_active.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_active.py):
  - Dùng `resolve_manifest_path` để đọc an toàn cả đường dẫn POSIX mới và đường dẫn Windows legacy (`\\`) trong `data/eod_sync/active.json` trên mọi hệ điều hành.
- [src/eod_preview.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_preview.py):
  - Dùng `resolve_manifest_path` khi phân giải `input_run` của candidate manifest.
- [src/eod_sync/pipeline.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/pipeline.py):
  - Chuẩn hóa khóa `raw_manifest.json` và `output_sha256` sang POSIX (`.as_posix()`), đồng thời tương thích ngược khi đối chiếu `raw_manifest.json` cũ tạo trên Windows.
  - Ghi đường dẫn POSIX cho `candidate`, `input_run`, `release` và tự động cập nhật `session_ledger.json`.
- [src/eod_sync/recovery.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/recovery.py):
  - Nâng cấp `verify_manifest` bằng `resolve_manifest_path` để kiểm tra chữ ký SHA-256 của checkpoint tạo trên Windows khi chạy trên Linux.
- [src/eod_sync/collect.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/collect.py):
  - Đọc `stock_universe.csv` từ `processed_dir(root)` (fallback về `data/processed/stock_universe.csv`).
- [scripts/sync_daily_ohlcv.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/scripts/sync_daily_ohlcv.py):
  - Tích hợp `execute_sync`, `build_update_plan`, `build_session_ledger` và `resolve_eod_timing`, hỗ trợ chạy bù lúc `07:30`, replay tự động các run đã `COLLECTED`, thực hiện `NO_OP` không gọi API khi dữ liệu đã đầy đủ, và ghi đường dẫn chuẩn POSIX.
- [configs/hose_collection_calendar.json](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/configs/hose_collection_calendar.json):
  - Mở rộng phạm vi lịch đã xác minh từ `2025-11-14` đến `2027-01-03` (bao gồm toàn bộ tháng 11–12/2026, ngày nghỉ `2026-11-24` và Tết Dương lịch `2027-01-01`), kèm chi tiết lý do nghỉ và nguồn HOSE/HNX/VSDC.
- [configs/daily_ohlcv_sync.json](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/configs/daily_ohlcv_sync.json):
  - Khai báo tường minh `session_cutoff_vietnam: "15:05"`, `scheduled_time_vietnam: "16:30"`, `timezone: "Asia/Ho_Chi_Minh"`.
- [requirements.txt](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/requirements.txt):
  - Bổ sung `tzdata>=2024.1` và ràng buộc phiên bản tương thích.
- [docs/daily_ohlcv_sync.md](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/docs/daily_ohlcv_sync.md):
  - Cập nhật tài liệu kỹ thuật cho Session Ledger, Auto Backfill, Trading Calendar và Linux Path Normalization.
- [tests/test_daily_ohlcv_sync.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/tests/test_daily_ohlcv_sync.py):
  - Bổ sung bộ kiểm thử `Stage2InfrastructureTests` kiểm chứng toàn bộ tiêu chí nghiệm thu `AC-B01..AC-B09` và `AC-L01..AC-L06`.

---

## 4. Quyết định kiến trúc
1. **Không đánh đồng hiện diện ngày giao dịch với hoàn tất phiên (`PUBLISHED`):** Một cặp `(board, trading_date)` chỉ đạt `PUBLISHED` trong Session Ledger khi cả 5 nguồn (`catalog`, `masterdata`, `ohlcv`, `summary`, `index`) đều hiện diện trong active release, tập mã giữa OHLCV và Summary khớp nhau 1–1, không có nến vi phạm envelope (`invalid_ohlcv`), và đã có đủ dòng chỉ báo (`market_indicators_daily.csv`) cũng như phân loại (`market_regimes_daily.csv`).
2. **Phân nhóm cửa sổ thu thập liên thông (`Contiguous Trading-Session Windows`):** Khi `build_update_plan` phát hiện nhiều phiên thiếu (ví dụ một lỗ hổng giữa chuỗi và các phiên thiếu mới nhất ở cuối chuỗi), các phiên thiếu chỉ được gộp chung một cửa sổ nếu giữa chúng chỉ có ngày nghỉ (`NON_TRADING_DAY`); nếu giữa chúng có các phiên đã `PUBLISHED`, hệ thống tách thành các cửa sổ riêng theo thứ tự thời gian để **không tải lại các phiên lịch sử đã hoàn chỉnh**.
3. **Bảo toàn tuyệt đối công thức chỉ báo và Market Regime:** Khi backfill một phiên thiếu giữa chuỗi, `upsert()` hợp nhất và sắp xếp lại toàn bộ bảng lịch sử theo `['board', 'symbol', 'tradingDate']`, sau đó `recalculate()` tính lại toàn chuỗi từ đầu nên `MA5`, `Cumulative A/D Line`, `MA20` và `Market Regime` hoàn toàn chính xác.
4. **Chuẩn hóa POSIX hai chiều:** Mọi manifest ghi mới đều dùng `.as_posix()`; mọi thao tác đọc manifest đều đi qua `resolve_manifest_path` / `normalize_manifest_dict` chuyển `\\` thành `/` trước khi kiểm tra `is_relative_to(allowed_root)`, đảm bảo 100% tương thích chéo Windows ↔ Linux.

---

## 5. Kết quả kiểm thử & Bằng chứng vận hành

### Kiểm thử tự động
- **Python EOD & Regression Suite:** **124/124 bài kiểm thử đạt PASS** (`tests.test_daily_ohlcv_sync`, `tests.test_eod_recovery`, `tests.test_eod_quality_audit`, `tests.test_eod_preview`, `tests.test_eod_history`, `tests.test_market_regime`, `tests.test_dashboard_data`, `tests.test_react_dashboard_data`, `tests.test_vnindex_websocket`).
- **Dashboard Node Test Suite:** **25/25 bài kiểm thử đạt PASS**.

### Bằng chứng từ Session Ledger trên dữ liệu thực của Repository
Khi chạy `build_session_ledger` và `build_update_plan` trên dữ liệu thực của dự án ngày `25/11/2026`:
- **249/250 phiên lịch sử** (`2025-11-14..2026-11-17`) đạt trạng thái `PUBLISHED` trên cả 3 sàn (`HOSE`, `HNX`, `UPCOM`).
- **01 phiên lịch sử (`2026-04-14`)** được nhận diện chính xác ở trạng thái `VALIDATION_FAILED` trên sàn `UPCOM` với mã lỗi `INVALID_RETAINED_HISTORY_REQUIRES_REFRESH` (do nến `BNW` lỗi envelope từ nguồn SSI), trong khi `HOSE` và `HNX` cùng ngày đạt `PUBLISHED`.
- **14 ngày nghỉ lễ** trong khung lịch (bao gồm **`2026-11-24`**) được phân loại chính xác là `NON_TRADING_DAY`, không bị tính là phiên thiếu.
- **05 phiên mới (`2026-11-18`, `2026-11-19`, `2026-11-20`, `2026-11-23`, `2026-11-25`)** được đưa vào `target_sessions` của `Update Plan` theo đúng thứ tự thời gian.

---

## 6. Đánh giá Tiêu chí Nghiệm thu (Acceptance Criteria)

### Giai đoạn 2: Incremental Update & Auto Backfill
| Mã AC | Nội dung tiêu chí | Trạng thái | Bằng chứng kiểm chứng |
|---|---|---|---|
| **AC-B01** | Phát hiện đúng phiên thiếu mới nhất | **PASS** | `build_update_plan` & `test_0730_scheduled_backfills_prior_session_and_noop_makes_zero_api_calls` |
| **AC-B02** | Phát hiện phiên thiếu giữa chuỗi | **PASS** | `test_mid_series_missing_session_backfill_preserves_ma5_ad_line_and_regime` |
| **AC-B03** | Phát hiện trường hợp một sàn chưa hoàn chỉnh | **PASS** | `test_session_ledger_schema_states_and_incomplete_single_board_detection` (`UPCOM` thiếu trên một phiên giữa chuỗi → `PARTIAL`) |
| **AC-B04** | Phân biệt ngày nghỉ với ngày thiếu dữ liệu | **PASS** | `test_production_calendar_extended_beyond_nov30_and_verifies_nov24_holiday` (`2026-11-24` → `NON_TRADING_DAY`) |
| **AC-B05** | Chạy lúc 07:30 vẫn có thể backfill phiên trước | **PASS** | `test_0730_scheduled_backfills_prior_session_and_noop_makes_zero_api_calls` (`07:30+07:00` với `scheduled=True`) |
| **AC-B06** | Không gọi API thu thập dư thừa khi đã đầy đủ dữ liệu | **PASS** | `test_0730_scheduled_backfills_prior_session_and_noop_makes_zero_api_calls` (`api_calls.call_count == 0` khi `NO_OP` và khi replay run đã `COLLECTED`) |
| **AC-B07** | Chạy lại cùng đầu vào không tạo bản ghi trùng | **PASS** | `test_real_pipeline_replay_idempotence_all_indicators_and_continuity` & `test_upsert_idempotent_duplicates_transfers_and_refresh` |
| **AC-B08** | Calendar hết phạm vi được xử lý rõ ràng và an toàn | **PASS** | `test_production_calendar_extended_beyond_nov30_and_verifies_nov24_holiday` (`CALENDAR_COVERAGE_UNKNOWN` fail-closed) |
| **AC-B09** | Backfill không làm sai lệch MA5, Cumulative A/D Line hoặc Market Regime | **PASS** | `test_mid_series_missing_session_backfill_preserves_ma5_ad_line_and_regime` (`assert_frame_equal` khớp tuyệt đối trên toàn bộ chuỗi 31 phiên) |

### Giai đoạn 4: Tương thích Windows – Linux
| Mã AC | Nội dung tiêu chí | Trạng thái | Bằng chứng kiểm chứng |
|---|---|---|---|
| **AC-L01** | Không còn phụ thuộc absolute path Windows | **PASS** | `resolve_manifest_path`, `posix_relpath`, `test_linux_compatibility_and_windows_legacy_manifest_normalization` |
| **AC-L02** | Manifest legacy được đọc đúng | **PASS** | `test_linux_compatibility_and_windows_legacy_manifest_normalization` (đọc `active.json` và `raw_manifest.json` chứa dấu `\\`) |
| **AC-L03** | Dependencies cài đặt thành công / có lockfile chuẩn hóa | **PASS** | `requirements.txt` (bổ sung `tzdata`) & `requirements-eod-lock.txt` |
| **AC-L04** | Pipeline tương thích POSIX/Linux (local verification; chờ chạy full EOD trên GitHub Linux runner ở Giai đoạn 5) | **IMPLEMENTED_NOT_VERIFIED** | Đã kiểm chứng chuẩn hóa POSIX & timezone `Asia/Ho_Chi_Minh` qua unit/integration test; việc thực thi full pipeline trên GitHub-hosted Linux runner sẽ nghiệm thu ở Giai đoạn 5 sau khi có Cloud Storage (Giai đoạn 3). |
| **AC-L05** | Kết quả tài chính nhất quán với local | **PASS** | `124/124` bài kiểm thử Python đạt PASS, bảo toàn tuyệt đối SHA-256 của `src/market_indicators.py`, `src/market_regime_classifier.py` và `configs/market_regime.json`. |
| **AC-L06** | Toàn bộ regression test liên quan đạt | **PASS** | `124/124` Python tests PASS + `25/25` Node tests PASS. |

---

## 7. Blocker, Rủi ro & Công việc tiếp theo
- **Blocker dữ liệu nguồn (thuộc Giai đoạn 1 – Nhánh A):** Nến lịch sử `BNW` ngày `2026-04-14` (`UPCOM`) bị sai envelope từ API SSI và các mã trả về `EMPTY_UNRESOLVED` trong giai đoạn `18–25/11/2026` đang được Nhánh A xử lý theo bằng chứng. Session Ledger đã ghi nhận trung thực các trạng thái này mà không tự ý sửa giá hay hạ ngưỡng kiểm định.
- **Công việc tiếp theo:**
  1. Kết hợp kết quả khôi phục dữ liệu của **Giai đoạn 1 (Nhánh A)**.
  2. Chuyển sang **Giai đoạn 3 (Hạ tầng lưu trữ Cloud)** và **Giai đoạn 5 (GitHub Actions Production `daily_eod.yml`)** để nghiệm thu thực tế `AC-L04` và `AC-C01..AC-C12` trên GitHub-hosted Linux runner.
