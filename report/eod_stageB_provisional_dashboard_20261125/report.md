# BÁO CÁO NGHIỆM THU GIAI ĐOẠN B — PROVISIONAL PUBLICATION & DASHBOARD

- **Dự án:** Market Pulse Vietnam – Nhịp thị trường Việt Nam
- **Ngày hoàn thành:** 25/11/2026
- **Trạng thái tổng thể:** **PASS (10/10 Acceptance Criteria: `AC-P01` đến `AC-P10`)**

---

## 1. Tóm tắt kết quả triển khai theo Task (`TASK-B01` → `TASK-B06`)

### TASK-B01 & TASK-B02 — Provisional Publication Pipeline & Phân tách Hai Kênh Công bố (`AC-P01`, `AC-P02`, `AC-P03`, `AC-P09`)
- Đã triển khai `publish_provisional_release()` và `rollback_provisional_release()` trong [`src/eod_sync/pipeline.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/pipeline.py), kết nối trực tiếp với CLI [`scripts/sync_daily_ohlcv.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/scripts/sync_daily_ohlcv.py) (`--publish-provisional`, `--publish-provisional-candidate`, `--rollback-provisional`) và resolver [`src/eod_active.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_active.py).
- **Kênh 1 — Historical/Verified Release:**
  - Con trỏ [`data/eod_sync/active.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/data/eod_sync/active.json) giữ nguyên tuyệt đối tại release `data/eod_sync/releases/all_vnindex_confirmed_ea470857f4` (phiên xác nhận `2026-11-17`).
  - Không bị ghi đè bởi dữ liệu Provisional và không dùng dữ liệu Provisional làm seed cho các chỉ báo phụ thuộc chuỗi lịch sử (`MA5`, `Cumulative A/D Line`, `MA20`, `Market Regime`).
- **Kênh 2 — Latest/Provisional Analytics Release:**
  - Con trỏ độc lập [`data/eod_sync/provisional_active.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/data/eod_sync/provisional_active.json) và [`data/eod_sync/provisional/active.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/data/eod_sync/provisional/active.json) trỏ tới bản phát hành bất biến `data/eod_sync/provisional/releases/prov_C3_COVERAGE_f2bedbf9`.
  - Bao gồm đầy đủ: [`manifest.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/data/eod_sync/provisional/releases/prov_C3_COVERAGE_f2bedbf9/manifest.json) (`SHA-256: d43b506a6666eca258467a5fc846ef0d1a44c6f8198cbfade8af306c16e9240c`), `coverage_sidecar.csv`, `scoped_readiness.csv`, `provisional_analytics.csv`, `quarantine_registry.json`, `stock_day_resolution.csv`, `indicator_dependency_map.json`, và lịch sử rollback [`data/eod_sync/provisional/history.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/data/eod_sync/provisional/history.json).

### TASK-B03 — Tích hợp Dashboard Consumer & Quản lý Cache theo Kênh/Release ID (`AC-P04`, `AC-P08`)
- Bổ sung `provisional_payload(root, board, trading_date)` trong [`src/react_dashboard_data.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/react_dashboard_data.py) và chế độ `--mode provisional` trong [`scripts/export_react_dashboard.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/scripts/export_react_dashboard.py).
- Nâng cấp [`Dashboard/localData.ts`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/localData.ts), [`Dashboard/syncStatus.ts`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/syncStatus.ts) và endpoint `GET /api/market/provisional` trong [`Dashboard/server.ts`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/server.ts):
  - Khóa cache phụ thuộc vào kênh công bố (`HISTORICAL_VERIFIED` vs `PROVISIONAL`) và `release_id` + dấu thời gian/kích thước của manifest.
  - Không trộn file giữa hai bản phát hành; lưu `lastGoodByChannel` để giữ bản phát hành hợp lệ trước đó kèm cảnh báo nếu việc tải release mới gặp lỗi.

### TASK-B04 — Nâng cấp Giao diện Dashboard (`AC-P04`, `AC-P05`, `AC-P06`)
- Xây dựng component [`Dashboard/src/components/ProvisionalAnalyticsPanel.tsx`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/src/components/ProvisionalAnalyticsPanel.tsx) và nâng cấp [`Dashboard/src/components/DataContext.tsx`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/src/components/DataContext.tsx), [`Dashboard/src/App.tsx`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/src/App.tsx):
  1. **Phần 1 — Historical Analytics (`data-testid="historical-analytics-section"`):** Hiển thị chuỗi lịch sử đã xác nhận đến `2026-11-17`, 9 chỉ báo đầy đủ, phân loại Market Regime lịch sử và thuyết minh giới hạn dữ liệu legacy BNW `14/04/2026`.
  2. **Phần 2 — Latest Market Analytics — Provisional (`data-testid="provisional-analytics-section"`):**
     - Hỗ trợ chọn 5 phiên sơ bộ (`2026-11-18`, `2026-11-19`, `2026-11-20`, `2026-11-23`, `2026-11-25`) và 4 phạm vi (`HOSE`, `HNX`, `UPCOM`, `ALL`).
     - Hiển thị 7 chỉ báo đơn phiên đạt trạng thái `PROVISIONAL`: `Net Breadth`, `Median Return`, `Equal-Weighted Return`, `Advance/Decline Ratio`, `Average Absolute Return`, `Up/Down Matched Trading Value Ratio`, `Return Dispersion`.
     - Hiển thị số mã Tăng / Giảm / Đứng giá trên tập dữ liệu hợp lệ, `Observed Coverage`, `Expected / Valid / Unresolved count`, `Publication status`, `Data source`, `Last successful update`, `Last checked`, `Expected EOD trading date`.
     - Hiển thị nguyên văn câu thuyết minh bắt buộc: *“Kết quả sơ bộ được tính trên tập cổ phiếu có dữ liệu hợp lệ, chưa xác nhận khả năng đại diện đầy đủ cho toàn thị trường.”*
     - Hiển thị `Market Regime` với `Official label: null` và trạng thái `INDETERMINATE (BLOCKED)` kèm giải thích rõ lý do chưa đủ điều kiện readiness.
     - Hiển thị `Net Breadth MA5` và `Cumulative A/D Line` ở trạng thái `BLOCKED (null)`, tuyệt đối không thay bằng `0`.

### TASK-B05 — Xử lý Lỗi Lịch sử BNW `14/04/2026`
- Bảo toàn hồ sơ chứng cứ của `UPCOM:BNW:2026-04-14` (`close=4100`, `high=3900`, `low=3900`) trong `quarantine_registry.json` với `production_approved: false` và `historical_quarantine_applied: false`.
- Không áp dụng quarantine vào lịch sử chính thức khi chưa có phê duyệt và không miễn trừ BNW khỏi cổng kiểm định toàn vẹn lịch sử (`blocks_historical_verified_channel: true`).
- Theo `indicator_dependency_map.json`, 7 chỉ báo đơn phiên của giai đoạn `18–25/11/2026` chỉ phụ thuộc phiên hiện tại (`"Current session"`) và có `invalid_count = 0` trên toàn bộ 4 phạm vi, nên lỗi BNW ngày `14/04/2026` không chặn công bố sơ bộ các chỉ báo đơn phiên ngày `18–25/11/2026`.

### TASK-B06 — Nghiệm thu End-to-End Local (`AC-P01` → `AC-P10`)
- Đã chạy thực tế lệnh publish bản phát hành Provisional `prov_C3_COVERAGE_f2bedbf9` cho 5 phiên `2026-11-18..2026-11-25` (140 tổ hợp indicator-session-scope đạt `PROVISIONAL`, 60 tổ hợp `BLOCKED`).
- Đã kiểm chứng [`data/eod_sync/session_ledger.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/data/eod_sync/session_ledger.json) cập nhật chính xác `provisional_publication_status = "PUBLISHED"` và `historical_publication_status = "NOT_PUBLISHED"` cho cả 5 phiên `18–25/11/2026`.

---

## 2. Bảng đối chiếu 10 Tiêu chí Nghiệm thu (`AC-P01` → `AC-P10`)

| Mã AC | Nội dung tiêu chí | Kết quả | Bằng chứng kiểm chứng |
| :--- | :--- | :---: | :--- |
| **AC-P01** | Provisional Publication Pipeline chạy hoàn chỉnh từ raw/candidate data đến release có checksum và manifest. | **PASS** | `data/eod_sync/provisional/releases/prov_C3_COVERAGE_f2bedbf9/manifest.json` (`SHA-256: d43b506a...`) |
| **AC-P02** | Historical active release không bị ghi đè bởi dữ liệu Provisional. | **PASS** | `data/eod_sync/active.json` giữ nguyên `all_vnindex_confirmed_ea470857f4` (`2026-11-17`) |
| **AC-P03** | Provisional release không làm seed lịch sử cho các chỉ báo chuỗi. | **PASS** | `active_base()` và `provisional_base()` tách biệt hoàn toàn thư mục release và pointer |
| **AC-P04** | Dashboard hiển thị đồng thời dữ liệu lịch sử đã công bố và dữ liệu Provisional 18–25/11/2026. | **PASS** | Hai khu vực độc lập trên UI (`historical-analytics-section` & `provisional-analytics-section`) |
| **AC-P05** | Mọi chỉ báo Provisional có badge, coverage, expected/valid/unresolved counts và thuyết minh rõ ràng. | **PASS** | 7 chỉ báo đơn phiên có đầy đủ badge `PROVISIONAL`, counts, coverage % và banner thuyết minh |
| **AC-P06** | Market Regime không hiển thị nhãn nghiên cứu như kết luận chính thức khi readiness là `INDETERMINATE`. | **PASS** | Hiển thị `Official label: null` và `INDETERMINATE (BLOCKED)`; `MA5` & `A/D Line` là `BLOCKED (null)` |
| **AC-P07** | Session Ledger phản ánh đúng trạng thái của cả hai kênh publication. | **PASS** | `data/eod_sync/session_ledger.json`: `historical_publication_status: NOT_PUBLISHED`, `provisional_publication_status: PUBLISHED` |
| **AC-P08** | Cache được invalidate đúng khi release ID thay đổi. | **PASS** | `Dashboard/localData.ts` & test `Dashboard/tests/syncStatus.test.ts` PASS |
| **AC-P09** | Rollback hoạt động an toàn. | **PASS** | `rollback_provisional_release()` & test `test_provisional_publication_channel_isolation_bnw_policy_and_rollback` PASS |
| **AC-P10** | Tất cả unit test, integration test và browser test liên quan đạt PASS. | **PASS** | 156/156 Python tests PASS, 26/26 Node tests PASS, `tsc --noEmit` 0 lỗi, Playwright E2E test 1/1 PASS |
