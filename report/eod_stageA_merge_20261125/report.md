# Báo cáo Giai đoạn A — Hợp nhất Nhánh A (Data Quality 1C) & Nhánh B (Infrastructure Stage 2)
**Ngày thực hiện:** 25/11/2026  
**Phạm vi:** `TASK-A01` đến `TASK-A07` (`AC-A01` đến `AC-A10`).

---

## 1. Trạng thái Repository đã tích hợp (TASK-A01)
- **Nhánh hiện tại:** `main` (commit baseline `b474c7a3e17259eeb94079371da8ada34bc8d8aa`; nhánh chẩn đoán độc lập trên remote: `origin/audit/ssi-connectivity-20261125`).
- **Tiến trình nền:** Không có tiến trình `python` EOD sync chạy chồng tại thời điểm tích hợp (`0` tiến trình).
- **Bảo toàn dữ liệu & active release:**
  - `data/eod_sync/active.json` vẫn trỏ tới `data\eod_sync\releases\all_vnindex_confirmed_ea470857f4` (`latest_synced_trading_date: "2026-11-17"`).
  - Toàn bộ 40 tệp dữ liệu gốc trong `data/processed/*` và `data/raw/*` cùng `src/market_indicators.py`, `src/market_regime_classifier.py`, `configs/market_regime.json` và các candidate/research outputs (`C0`, `C1`, `C2_ALT`, `C3_COVERAGE`, `C4A_FIELDS`, `C4B_WHOLE_DAY`, `C5_SCOPED`) được giữ nguyên vẹn 100%.

---

## 2. Các file giao thoa giữa hai nhánh và cách xử lý Semantic Merge
Hai nhánh đã được phát triển trên cùng workspace và có 3 điểm giao thoa chính đã được hợp nhất ngữ nghĩa (semantic merge) mà không revert hay mất bất kỳ chức năng nào:

| File giao thoa | Nội dung Nhánh A (Data Quality 1C) | Nội dung Nhánh B (Infrastructure Stage 2) | Cách xử lý Semantic Merge |
|---|---|---|---|
| [src/eod_sync/core.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/core.py) | Sử dụng `atomic_json`, `digest`, `resolve_manifest_path` cho `scoped_quality.py` và `test_scoped_quality.py`. | `validate_calendar`, `calendar_day_status`, `expected_sessions_in_range`, `resolve_eod_timing`, `build_session_ledger`, `build_update_plan`, `posix_relpath`, `resolve_manifest_path`, `normalize_manifest_dict`. | Giữ toàn bộ hàm hạ tầng Nhánh B; nâng cấp `build_session_ledger` (schema v2) bổ sung theo dõi 2 kênh công bố (`historical_publication_status`, `provisional_publication_status`, `indicator_readiness`, `market_regime_readiness`, `release_ids`, `policy_version`) và bổ sung `evaluate_retry_eligibility` + `deferred_retry_sessions` trong `build_update_plan`. |
| [src/eod_sync/scoped_quality.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/scoped_quality.py) & [src/eod_sync/bounded_fallback.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/bounded_fallback.py) | `resolve_stock_day`, `coverage_sidecar`, `scoped_gates`, `dependency_map`, `registry_event`, `active_registry`, `apply_quarantine`, `restore_quarantine`, `stage_analytics_layers`, `fallback_pairs`. | Chuẩn hóa đường dẫn POSIX (`resolve_manifest_path`, `posix_relpath`) và chính sách bounded retry theo `retry_minutes`/`retry_count`. | Giữ nguyên 100% logic và chữ ký hàm của Nhánh A; dùng `resolve_manifest_path` trong `evidence_valid` & `verify_candidate_manifest`; bổ sung `classify_audit_frame` & `build_pipeline_quality_artifacts`; mở rộng `fallback_pairs` hỗ trợ retry có kiểm soát theo `cooldown_minutes`, `evidence_token` hoặc `force_retry` mà vẫn giữ lịch sử `previous_attempts`. |
| [src/eod_sync/pipeline.py](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/pipeline.py) | `observations`, `recalculate`, `validate_pair` được tái sử dụng bởi `build_eod_phase1c.py`. | `validate_and_build` ghi manifest chuẩn POSIX, tương thích `raw_manifest.json` Windows legacy, tự động cập nhật `session_ledger.json`. | Tích hợp trực tiếp `build_pipeline_quality_artifacts` và `classify_audit_frame` vào `validate_and_build`, tự động xuất `stock_day_resolution.csv`, `coverage_sidecar.csv`, `scoped_readiness.csv`, `quarantine_registry.json`, `indicator_dependency_map.json` và metadata tách biệt `publication_status` (`VERIFIED`/`PROVISIONAL`/`BLOCKED`) với `operational_status` (`UP_TO_DATE`/`PARTIAL`). |

---

## 3. Xác nhận các chức năng Nhánh A được bảo toàn (TASK-A02, A03, A05, A06)
1. **Availability Classification (`TASK-A02`):** Đã tích hợp vào `validate_and_build` qua `build_pipeline_quality_artifacts` và `classify_audit_frame`. Phân loại đầy đủ 7 trạng thái (`VALID`, `VERIFIED_NO_TRADE`, `INELIGIBLE`, `EMPTY_UNRESOLVED`, `MISSING_DATA`, `INVALID_DATA`, `UNPAIRED_OR_CONFLICTING`), giữ `eligibility_status = UNKNOWN` khi chưa đủ bằng chứng, lưu provenance, checksum, `policy_version = EOD_QUALITY_1C_V1`, `effective_at` và `observed_at`.
2. **Coverage Sidecar (`TASK-A03`):** Tự động sinh `coverage_sidecar.csv` và `indicator_dependency_map.json` trong mỗi lần chạy pipeline; tách biệt `expected_count`, `eligible_count` (`null` khi `UNKNOWN`), `observed_count`, `valid_count`, `unresolved_count`, `verified_no_trade_count`, `invalid_count`, `quarantined_count` và `trading_value_coverage` (`null` khi chưa có benchmark độc lập).
3. **Scoped Quality Gate (`TASK-A05`):** Tự động sinh `scoped_readiness.csv` và `quarantine_registry.json` (`production_approved: False`); kiểm định đủ 7 tầng (raw integrity, stock-day/field, board/session, indicator readiness, historical dependency, Market Regime readiness, publication scope); tách biệt `publication_status` (`VERIFIED`, `PROVISIONAL`, `BLOCKED`) khỏi `operational_status` (`UP_TO_DATE`, `PARTIAL`, `STALE`, `PENDING`, `UPDATING`, `FAILED`).
4. **Bounded Fallback & Negative Checkpoint (`TASK-A06`):** Kết nối `evaluate_retry_eligibility` vào `build_session_ledger` / `build_update_plan` và mở rộng `fallback_pairs` trong `src/eod_sync/bounded_fallback.py`, ngăn chặn thu thập lặp vô hạn các mã `EMPTY_UNRESOLVED` khi đang trong thời gian chờ (`retry_minutes`) hoặc đã chạm trần `retry_count`, đồng thời cho phép retry khi hết cooldown trong ngân sách, có bằng chứng mới (`latest_evidence_at` / `evidence_token`) hoặc yêu cầu tường minh (`force_retry=True`).

---

## 4. Xác nhận 9/9 Acceptance Criteria Giai đoạn 2 (Nhánh B) và 10/10 AC Giai đoạn A
- **Giai đoạn 2 (`AC-B01` đến `AC-B09`):** **9/9 PASS** (không phát sinh bất kỳ hồi quy nào sau khi nâng cấp Session Ledger lên schema v2 hỗ trợ 2 kênh công bố).
- **Giai đoạn A (`AC-A01` đến `AC-A10`):** **10/10 PASS**:
  - `AC-A01` (Hợp nhất hai nhánh không mất chức năng): **PASS**
  - `AC-A02` (Availability Classification hoạt động trong pipeline): **PASS**
  - `AC-A03` (Coverage Sidecar được tạo tự động): **PASS**
  - `AC-A04` (Session Ledger hỗ trợ hai publication channel): **PASS**
  - `AC-A05` (Scoped Quality Gate hoạt động đúng): **PASS**
  - `AC-A06` (Bounded fallback và retry policy không gây thu thập vô hạn): **PASS**
  - `AC-A07` (9/9 AC-B tiếp tục đạt): **PASS**
  - `AC-A08` (Toàn bộ regression test thống nhất đạt): **PASS**
  - `AC-A09` (Công thức và threshold Market Regime được bảo toàn): **PASS**
  - `AC-A10` (Raw, active release và candidate cũ không bị mất): **PASS**

---

## 5. Báo cáo tổng số kiểm thử thực tế sau hợp nhất (TASK-A07)
Không cộng cơ học 134 test của Nhánh A với 124 test của Nhánh B. Đối chiếu danh sách module thực tế:
- **9 module chung giữa hai nhánh (105 test trước Giai đoạn A + 29 test `test_scoped_quality` của Nhánh A = 134 test):**
  - `tests.test_eod_recovery`: 8 tests
  - `tests.test_daily_ohlcv_sync`: 25 tests (trước Giai đoạn A) → **27 tests** (bổ sung 2 test tích hợp Giai đoạn A: `test_pipeline_integrates_availability_classification_coverage_sidecar_and_scoped_gate` và `test_session_ledger_dual_channels_and_bounded_retry_prevents_infinite_loop`)
  - `tests.test_eod_history`: 8 tests
  - `tests.test_eod_preview`: 8 tests
  - `tests.test_market_regime`: 22 tests
  - `tests.test_dashboard_data`: 7 tests
  - `tests.test_react_dashboard_data`: 16 tests
  - `tests.test_eod_quality_audit`: 11 tests
  - `tests.test_scoped_quality`: 29 tests (thuộc Nhánh A)
- **Module WebSocket VN-Index trong bộ kiểm thử Nhánh B:**
  - `tests.test_vnindex_websocket`: 19 tests
- **Tổng số bài kiểm thử Python thống nhất đã chạy:** **155/155 PASS** (`0` failures, `0` errors).
- **Tổng số bài kiểm thử Dashboard Node.js:** **25/25 PASS** (`0` failures).

---

## 6. Blocker còn lại trước khi chuyển sang Giai đoạn B (Provisional Publication & Dashboard Integration)
1. **Dữ liệu nguồn SSI cho kỳ 18–25/11/2026 và nến lịch sử BNW 14/04/2026:**
   - Trong 5 phiên `2026-11-18..2026-11-25`, có `4.344` stock-days đạt `VALID` và `3.247` stock-days ở trạng thái `EMPTY_UNRESOLVED` từ API SSI; nến lịch sử `BNW` (`2026-04-14`, `UPCOM`) vẫn vi phạm envelope OHLC từ nguồn SSI.
   - Do đó, kênh **Historical/Verified** chính thức vẫn dừng ở ngày `2026-11-17` (không có scope `VERIFIED` mới).
2. **Sẵn sàng chuyển sang Giai đoạn B:**
   - Toàn bộ 7 chỉ báo đơn phiên (`net_breadth_pct`, `median_return_pct`, `ew_return_pct`, `ad_ratio`, `avg_absolute_return_pct`, `up_down_value_ratio`, `return_dispersion_pct`) trên cả 4 phạm vi (`HOSE`, `HNX`, `UPCOM`, `ALL`) trong 5 phiên `18–25/11/2026` (140 tổ hợp) đã đạt trạng thái `PROVISIONAL` trong Scoped Quality Gate và Session Ledger (`ELIGIBLE_PROVISIONAL`), trong khi `net_breadth_ma5`, `ad_line` và `market_regime` (60 tổ hợp) được gắn nhãn `BLOCKED` / `INDETERMINATE`.
   - Không còn blocker kỹ thuật nào cản trở việc triển khai **Giai đoạn B (Provisional Publication Pipeline & Dashboard Consumer/UI)**.
