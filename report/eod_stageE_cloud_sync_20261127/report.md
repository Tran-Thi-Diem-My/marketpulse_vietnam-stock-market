# BÁO CÁO NGHIỆM THU GIAI ĐOẠN D (FULL CLOUD-RUN) & GIAI ĐOẠN E — CLOUD-TO-DASHBOARD SYNCHRONIZATION

- **Dự án:** Market Pulse Vietnam – Nhịp thị trường Việt Nam
- **Ngày hoàn thành:** 27/11/2026
- **GitHub Actions Full-Market Cloud Run ID:** [`46029289868`](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/46029289868) (Job ID: `140608665191`, kết luận: **`success`**)
- **Trạng thái tổng thể:** **PASS (Giai đoạn C Live Cloud Migration + Giai đoạn D Full-Market Cloud Run + Giai đoạn E Cloud-to-Dashboard Synchronization)**

---

## 1. Nghiệm thu Full-Market EOD Run Thực tế trên GitHub-Hosted Linux Runner (`TASK-D05`)

Sau khi tải gói Bootstrap (`6.321 file`, `774,29 MB` logic / `4.941 blob` bất biến) lên thư mục Google Drive riêng tư `MarketPulseVietnam_Backup` (`folder_id: 1CzpNuBBxQ1loE1msz2crpqyAqmyfT1u8`) và mã hóa 4 Google Drive Repository Secrets (`GDRIVE_FOLDER_ID`, `GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`), GitHub-hosted Linux runner (`ubuntu-24.04`) đã tự động chọn chế độ **`cloud-run`** và thực thi trọn vẹn 20 bước:

| Trường bằng chứng (`TASK-D05`) | Giá trị thực tế từ GitHub Actions Run `46029289868` |
| :--- | :--- |
| **Run ID & URL** | [`46029289868`](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/46029289868) |
| **Commit SHA** | `0469bdd1380fb55fe87e58fb213c6b566fd30bd0` (nhánh `stage-d/github-actions-linux`) |
| **Runner Environment** | `github-hosted` · `Linux-7.0.0-1018-aws-x86_64-with-glibc2.39` (`ubuntu-24.04`) · Python `3.12.16` |
| **Regression Tests trên Linux** | **204/204 Python tests PASS** |
| **Bootstrap Restore (Step 3)** | `6.321 files` (`774.293.892 bytes`), manifest SHA-256: `db45f803c3a823220feeaa4f44ba0a747b7766c6d0e9b26d67b30ecb658be83b` |
| **Execution Time** | `1013.26s` (~16,8 phút) |
| **API Request Count** | **`3.060` HTTP requests** tới `https://api.ssi.com.vn` (`api_health: OK`) |
| **Expected & Collected Trading Date** | **`2026-11-27`** (thu thập bổ sung cả 2 phiên mới `2026-11-26` và `2026-11-27`, nâng chuỗi Provisional lên 7 phiên `2026-11-18..2026-11-27`) |
| **Coverage phiên `2026-11-27`** | **HOSE:** `369/412` mã (`89.56%`) · **HNX:** `188/299` mã (`62.88%`) · **UPCOM:** `358/807` mã (`44.36%`) |
| **Availability Classification (7 phiên)** | `VALID: 6.129` stock-days · `EMPTY_UNRESOLVED: 4.499` stock-days |
| **Scoped Quality Gate (7 phiên)** | `PROVISIONAL: 196` tổ hợp indicator-session-scope · `BLOCKED: 84` tổ hợp |
| **Publication Status** | `workflow_execution_success: true` · `provisional_publication_success: true` · `verified_publication_success: false` (`PROVISIONAL`) |
| **New Provisional Release ID** | **`prov_2026-11-18_2026-11-27_a7d1838f2b_e775254f`** |
| **Manifest Checksum (SHA-256)** | Producer manifest: `60eed364503208916f45d83f530a563fc0c3cb8e6e860fe351894c5a27c384e4` · Storage bundle: `dc84abcb115ccccb675fe8125dfc7c09891d19c27cbe5255815524d326e0f9c4` |
| **Cloud CAS Revision ID** | `8bb36df35a5e4a1f98ba4a49258e58b0` (Historical channel giữ nguyên tại `all_vnindex_confirmed_ea470857f4` · `2026-11-17`) |
| **Retry Count & Eligibility** | `retry_count: 1` · `retry_eligibility: COOLDOWN_ACTIVE` |

---

## 2. Nghiệm thu Đồng bộ Tự động Cloud-to-Dashboard (`TASK-E01` & `TASK-E02`)

### Kiến trúc Cloud Data Consumer (`TASK-E01`)
- Script [`scripts/sync_cloud_to_dashboard.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/scripts/sync_cloud_to_dashboard.py) và hàm `syncCloudReleasesIfDue()` trong [`Dashboard/localData.ts`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/localData.ts) / [`Dashboard/server.ts`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/Dashboard/server.ts):
  1. Đọc `historical/manifests/active.json` và `provisional/manifests/active.json` từ Google Drive Cloud Storage.
  2. So sánh `release_id` trên Cloud với `data/eod_sync/active.json` và `data/eod_sync/provisional_active.json` tại local.
  3. Khi phát hiện `release_id` mới (`prov_2026-11-18_2026-11-27_a7d1838f2b_e775254f` so với bản cũ `prov_C3_COVERAGE_f2bedbf9`), tự động tải gói release về thư mục staging cô lập, kiểm tra 100% chữ ký SHA-256 của từng file output và quality sidecar.
  4. Lưu release cũ vào `data/eod_sync/provisional/history.json` để hỗ trợ rollback, chuyển con trỏ `provisional_active.json` nguyên tử sang release mới và cập nhật `session_ledger.json`.
  5. Nếu Cloud không khả dụng hoặc lỗi mạng, giữ nguyên release hợp lệ trước đó (`status: CLOUD_ERROR_RETAINED_LOCAL`) và hiển thị cảnh báo rõ ràng trên UI (`data-testid="provisional-cloud-error"`).

### Kết quả Kiểm chứng Thực tế Kịch bản `TASK-E02`
1. **GitHub Actions chạy độc lập trên Cloud** và xuất bản release mới `prov_2026-11-18_2026-11-27_a7d1838f2b_e775254f` (chứa dữ liệu mới đến ngày **`2026-11-27`**) lên Google Drive.
2. **Trên máy laptop (chưa từng chạy EOD pipeline cho ngày 26–27/11):** Khi kích hoạt Cloud Consumer (`sync_cloud_to_dashboard.py` / mở Dashboard):
   - Consumer tự động phát hiện `remote_release_id = "prov_2026-11-18_2026-11-27_a7d1838f2b_e775254f"` khác với `previous_release_id = "prov_C3_COVERAGE_f2bedbf9"`.
   - Tải và xác minh toàn bộ file, trả về `action: "SWITCHED_TO_NEW_RELEASE"`, `status: "SYNCED"`.
   - `provisional_payload(root, "HOSE")` lập tức trả về dữ liệu phiên mới nhất **`2026-11-27`** (`availableDates: ["2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23", "2026-11-25", "2026-11-26", "2026-11-27"]`, `Observed Coverage: 89.56%`, `218 mã tăng · 92 mã giảm · 59 mã đứng giá`, `Publication status: PROVISIONAL`).
3. **Ghi chú vận hành rõ ràng trên UI (`data-testid="provisional-cloud-note"`):**
   > *“EOD pipeline chạy tự động trên GitHub Actions độc lập với laptop; Dashboard local chạy trên laptop và tự động đồng bộ release mới từ Cloud khi mở máy.”*
