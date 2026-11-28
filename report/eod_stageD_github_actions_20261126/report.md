# BÁO CÁO NGHIỆM THU GIAI ĐOẠN D — GITHUB ACTIONS & LINUX ACCEPTANCE

- **Dự án:** Market Pulse Vietnam – Nhịp thị trường Việt Nam
- **Ngày hoàn thành:** 26/11/2026
- **GitHub Actions Run ID:** [`45744662460`](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/45744662460) (Job ID: `139657686223`, kết luận: **`success`**)
- **Nhánh kiểm chứng:** `stage-d/github-actions-linux` (Commit SHA: `6f250d96a26b203b7307405ed6dcaa249bba9022`; nhánh `main` giữ nguyên tại `b474c7a3e17259eeb94079371da8ada34bc8d8aa`)

---

## 1. Kết quả Thực thi trên GitHub-Hosted Linux Runner (`TASK-D01` & `TASK-D05`)

### Bằng chứng Môi trường Runner Thực (`ubuntu-24.04`)
- **Runner Environment:** `github-hosted` (`Linux-7.0.0-1017-azure-x86_64-with-glibc2.39`)
- **Python & Packages (`AC-L03`):** Python `3.12.16`, `pandas==3.1.1`, `numpy==2.5.5`, `requests==2.34.2`, `tzdata`, `boto3==1.44.11`, `websocket-client==1.9.2`, `plotly==7.1.0`.
- **Timezone:** `Asia/Ho_Chi_Minh` (`UTC+07:00`, offset xác nhận `25200s = 7.0h`).
- **Bộ kiểm thử Hồi quy trên Linux (`AC-L06`):** **203/203 bài kiểm thử Python đạt PASS** (`0 failures, 0 errors`) trong `79.197s` trên `ubuntu-24.04`.
- **Xác thực & Truy vấn Live SSI REST v3 bằng `DailySSI` trên Linux:**
  - Ngày giao dịch kiểm tra: `2026-11-25`
  - `/api/v3/data/ohlc` (`FPT`): HTTP `200` (`code: 200`)
  - `/api/v3/data/securitiesSummary` (`FPT`): HTTP `200` (`code: 200`)
  - `/api/v3/data/securitiesSummary` (`VNINDEX`): HTTP `200` (`code: 200`)
  - Số request HTTP thực tế được ghi vào `http_events.jsonl`: `3` (không rò rỉ token/secret trong log).

### Ma trận Tiêu chí Tương thích Windows – Linux (`AC-L01` → `AC-L06`)

| Mã AC | Nội dung tiêu chí | Trạng thái trước Giai đoạn D | Trạng thái sau Giai đoạn D | Bằng chứng trên GitHub Linux Runner (`45744662460`) |
| :--- | :--- | :---: | :---: | :--- |
| **AC-L01** | Không còn phụ thuộc absolute path Windows | PASS | **PASS** | `posix_relpath`, `resolve_manifest_path`, 203/203 tests PASS trên Linux |
| **AC-L02** | Manifest legacy Windows (`\`) được đọc đúng | PASS | **PASS** | Step 5 (`windows_legacy_active_pointer_resolved: true`) đọc thành công `active.json` và `raw_manifest.json` chứa dấu `\` trên Linux |
| **AC-L03** | Dependencies cài đặt thành công từ lockfile trên runner sạch | PASS (local) | **PASS** | Step 4 cài đặt thành công `requirements-eod-lock.txt` trên `ubuntu-24.04` Python `3.12.16` |
| **AC-L04** | Full EOD pipeline chạy thành công trên GitHub-hosted Linux runner | `IMPLEMENTED_NOT_VERIFIED` | **PASS** | Step 6 chạy trọn vẹn 20 bước pipeline từ restore bootstrap → checkpoint → Availability → Coverage Sidecar → Scoped Gate → 9 chỉ báo & Market Regime → Provisional release → CAS commit → Session Ledger |
| **AC-L05** | Kết quả tài chính trên Linux nhất quán tuyệt đối với local | PASS (local) | **PASS** | Step 6 Bước 15 (`parity_verified: true`, `ac_l05_financial_parity_with_windows_verified: true`) đối chiếu `assert_frame_equal` (`rtol=1e-10, atol=1e-10`) cho `market_indicators_daily.csv` và `market_regimes_daily.csv` |
| **AC-L06** | Toàn bộ regression test liên quan đạt PASS | PASS (local) | **PASS** | Step 5: **203/203 Python tests PASS** trên GitHub-hosted Linux runner |

---

## 2. Chi tiết Triển khai theo Task (`TASK-D01` → `TASK-D05`)

### TASK-D02 — Production Workflow [`.github/workflows/daily_eod.yml`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/.github/workflows/daily_eod.yml)
- Đã cấu hình 3 khung giờ lập lịch tự động (`schedule`):
  - `30 10 * * 1-5` (**17:30 giờ Việt Nam**)
  - `30 13 * * 1-5` (**20:30 giờ Việt Nam**)
  - `30 0 * * 1-6` (**07:30 giờ Việt Nam** — chạy kiểm tra/backfill buổi sáng cho các phiên đã đóng mà không bị chặn bởi guard `16:30`)
- Hỗ trợ `workflow_dispatch` (chọn `mode: auto | cloud-run | linux-acceptance`), `concurrency: marketpulse-daily-eod-production` (`cancel-in-progress: false`), `timeout-minutes: 45`, `permissions: contents: read`.
- Tái sử dụng `secrets.SSI_API_KEY` và `secrets.SSI_API_SECRET`, đồng thời hỗ trợ tự động nhận diện Google Drive Cloud Storage secrets (`GDRIVE_FOLDER_ID` + `GDRIVE_CLIENT_ID`/`GDRIVE_CLIENT_SECRET`/`GDRIVE_REFRESH_TOKEN` hoặc `GDRIVE_SERVICE_ACCOUNT_JSON`).

### TASK-D03 — Luồng Vận hành Cloud 20 Bước ([`scripts/cloud_eod_runner.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/scripts/cloud_eod_runner.py) & [`src/eod_sync/object_storage.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/object_storage.py))
- Đã bổ sung `GoogleDriveObjectStore` trong [`src/eod_sync/object_storage.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/object_storage.py) kết nối trực tiếp với Google Drive REST API v3 (OAuth2 Refresh Token hoặc Service Account JSON), kiểm tra SHA-256 trên mọi thao tác `get`/`put`, kiểm tra quyền riêng tư thư mục (`inspect_private_configuration`) và thực thi CAS (`if_absent` / `if_match`).
- Đã kiểm chứng 3 chu kỳ liên tiếp trên Linux runner (lưu trong [`cloud_execution_evidence.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/report/eod_stageD_github_actions_20261126/cloud_execution_evidence.json)):
  1. **Chu kỳ 1 (`17:30 VN` — Provisional Publication):**
     - Restore 41 file bootstrap từ nguồn Windows legacy → giải mã `active.json` và `raw_manifest.json` chứa dấu `\` → phân loại `VALID: 8, EMPTY_UNRESOLVED: 1` → Scoped Quality Gate (`PROVISIONAL: 28, BLOCKED: 12`) → tạo và upload bản phát hành `prov_test_b0896d29de_2c3fc721` (`manifest_sha256: 97755900561bec4bfac6111cce2141d1c536fb264a8a81f769633c2aa1419c08`) → CAS commit kênh `provisional` (`revision_id: 2fd6ce99816848239619ac11f9b1ee64`) trong khi kênh `historical` (`hist_win_legacy_v1`) giữ nguyên tuyệt đối.
     - Kết quả 3 cờ tách biệt:
       - `workflow_execution_success: true`
       - `provisional_publication_success: true`
       - `verified_publication_success: false`
     - Sau khi xóa hoàn toàn thư mục runtime của Chu kỳ 1 (mô phỏng runner kết thúc), dữ liệu và manifest trong ObjectStore vẫn tồn tại nguyên vẹn.
  2. **Chu kỳ 2 (`17:40 VN` — Restore ở lần chạy tiếp theo & Bounded Retry `NO_OP`):**
     - Runner sạch mới restore gói bootstrap đã cập nhật từ Chu kỳ 1 (`80 files`, bao gồm cả release Provisional mới và `session_ledger.json`).
     - `build_update_plan` nhận diện phiên `2026-10-13` đang trong cửa sổ cooldown 30 phút (`retry_eligibility: COOLDOWN_ACTIVE`, `retry_count: 1`) → trả về `action: NO_OP`, dừng ở Bước 8 với **`api_request_count: 0`**.
     - Kết quả 3 cờ tách biệt:
       - `workflow_execution_success: true`
       - `provisional_publication_success: false`
       - `verified_publication_success: false`
  3. **Chu kỳ 3 (`07:30 VN` sáng hôm sau — Morning Backfill Timing):**
     - Xác nhận khi chạy với `scheduled=True` lúc `07:30+07:00`, `resolve_eod_timing` trả về `expected_eod_trading_date: "2026-10-13"`, `backfill_eligible: true`, `data_readiness: "READY"`, không bị từ chối bởi guard `16:30`.

### TASK-D04 — Kiểm soát Publisher ([`src/eod_sync/storage_artifacts.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/src/eod_sync/storage_artifacts.py))
- Đã triển khai `acquire_publisher_lease` và `release_publisher_lease` sử dụng CAS trên `status/publisher_lease.json` kết hợp với ETag CAS của `commit_channel`, ngăn chặn tuyệt đối hai tiến trình (Windows và Cloud) ghi đè active manifest đồng thời.
- Giữ nguyên Windows Task `MarketPulse-DailyOHLCV-Sync`, `MarketPulseVietnam_GoogleDrive_Backup` và bộ thu thập WebSocket VN-Index.

---

## 3. Hồ sơ Bằng chứng Lưu trữ

- [`report/eod_stageD_github_actions_20261126/cloud_execution_evidence.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/report/eod_stageD_github_actions_20261126/cloud_execution_evidence.json): Biên nhận JSON tải trực tiếp từ artifact `eod-execution-evidence-45744662460` của GitHub Linux runner.
- [`report/eod_stageD_github_actions_20261126/cloud_run_final.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/report/eod_stageD_github_actions_20261126/cloud_run_final.json): Metadata đầy đủ của GitHub Actions Run `45744662460`.
- [`report/eod_stageD_github_actions_20261126/cloud_job.log`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/report/eod_stageD_github_actions_20261126/cloud_job.log): Toàn bộ log thực thi trên `ubuntu-24.04`.
- [`report/eod_stageD_github_actions_20261126/verification.json`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/report/eod_stageD_github_actions_20261126/verification.json): Ma trận nghiệm thu Giai đoạn D và `AC-L01..AC-L06`.
- [`docs/github_actions_daily_eod.md`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/docs/github_actions_daily_eod.md): Hướng dẫn chi tiết lấy `GDRIVE_FOLDER_ID` và OAuth Refresh Token / Service Account JSON để kích hoạt chế độ `cloud-run` trên kho Google Drive 400 GB của bạn.
