# Hướng dẫn Vận hành GitHub Actions Daily EOD & Kết nối Google Drive Cloud Storage

Tài liệu này mô tả luồng vận hành 20 bước của workflow [`.github/workflows/daily_eod.yml`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/.github/workflows/daily_eod.yml), cơ chế kiểm soát publisher (`TASK-D04`), và hướng dẫn thiết lập Google Drive API cho GitHub-hosted Linux runner.

---

## 1. Kiến trúc và Lịch kích hoạt (`TASK-D02`)

Workflow `Daily EOD Market Analytics Pipeline` chạy trên `ubuntu-24.04` với quyền tối thiểu (`contents: read`), `concurrency: marketpulse-daily-eod-production` (`cancel-in-progress: false`), `timeout-minutes: 45` và múi giờ `Asia/Ho_Chi_Minh` (`UTC+07:00`).

### Ba khung giờ chạy tự động (`schedule`)
1. **17:30 giờ Việt Nam (`30 10 * * 1-5` UTC):** Lần thu thập EOD chính sau giờ đóng cửa thị trường (`15:05`) và mốc sẵn sàng dữ liệu (`16:30`).
2. **20:30 giờ Việt Nam (`30 13 * * 1-5` UTC):** Lần chạy kiểm tra/bổ sung buổi tối cho các mã có dữ liệu nguồn cập nhật muộn (tuân thủ cooldown 30 phút và ngân sách retry tối đa 4 lần).
3. **07:30 giờ Việt Nam (`30 0 * * 1-6` UTC):** Lần chạy kiểm tra/backfill buổi sáng cho các phiên giao dịch đã kết thúc trước đó (sử dụng cơ chế tách biệt `trigger_time_vn` và `session_cutoff_vietnam` từ `TASK-07`, không bị chặn bởi guard `16:30`).

---

## 2. Luồng vận hành 20 bước (`TASK-D03`)

Script [`scripts/cloud_eod_runner.py`](file:///d:/CKy%20GPM1/marketpulse_vietnam-stock-market/scripts/cloud_eod_runner.py) thực thi tuần tự 20 bước và ghi log chi tiết từng bước:
1. Checkout source đã kiểm soát.
2. Cài đặt và xác minh dependencies (`requirements-eod-lock.txt`) + timezone `Asia/Ho_Chi_Minh`.
3. Restore bootstrap vào thư mục runtime sạch.
4. Restore / tái tạo `Session Ledger` (`schema_version: 2`).
5. Restore và kiểm tra chữ ký SHA-256 của checkpoint (`raw_manifest.json`, hỗ trợ cả khóa Windows legacy `\`).
6. Xác định `expected_eod_trading_date` theo `configs/hose_collection_calendar.json`.
7. Xây dựng `Update Plan` (`build_update_plan`).
8. **NO_OP short-circuit:** Nếu không có phiên thiếu hoặc các phiên lỗi đang trong thời gian cooldown / hết ngân sách retry, dừng ngay với **0 cuộc gọi SSI API**.
9. Xác thực SSI (`DailySSI`).
10. Thu thập incremental data (hoặc phát lại checkpoint đã thu thập đủ).
11. Phân loại khả dụng dữ liệu (`Availability Classification` — 7 trạng thái).
12. Tính toán `Coverage Sidecar` (`coverage_sidecar.csv`).
13. Đánh giá `Scoped Quality Gate` (`scoped_readiness.csv`).
14. Tính toán 9 chỉ báo thị trường và phân loại `Market Regime`.
15. Tạo bản phát hành bất biến (`Historical/Verified` nếu vượt toàn bộ cổng kiểm định; hoặc `Provisional` nếu đạt điều kiện công bố sơ bộ).
16. Upload các blob dữ liệu và manifest của release lên Object Store (`GoogleDriveObjectStore` / `S3ObjectStore` / `LocalObjectStore`).
17. Cập nhật nguyên tử (CAS `if_match` / `if_absent`) active manifest của kênh tương ứng (`historical/manifests/active.json` hoặc `provisional/manifests/active.json`).
18. Cập nhật và lưu `Session Ledger` cùng gói bootstrap kế tiếp.
19. Ghi biên nhận trạng thái vận hành (`status/<status-id>/storage-manifest.json`), tách bạch rõ 3 cờ:
   - `workflow_execution_success`
   - `provisional_publication_success`
   - `verified_publication_success`
20. Giải phóng khóa phân tán `publisher_lease.json` và kết thúc workflow.

---

## 3. Kiểm soát Publisher giữa Windows và Cloud (`TASK-D04`)

- **Cơ chế khóa phân tán và CAS:** Trước khi thực thi, runner gọi `acquire_publisher_lease(store, holder_id, ttl_seconds=1800)` ghi nhận lease bằng CAS vào `status/publisher_lease.json`, đồng thời bước 17 sử dụng ETag CAS (`commit_channel(..., expected_etag=...)`) để chặn tuyệt đối việc hai tiến trình ghi đè active manifest của nhau.
- **Không tắt sớm Windows Scheduler:** Giữ nguyên Windows Task `MarketPulse-DailyOHLCV-Sync` và `MarketPulseVietnam_GoogleDrive_Backup` cho đến khi người dùng hoàn tất thiết lập Google Drive API Secrets trên GitHub và nghiệm thu chế độ `cloud-run`.
- **Bảo toàn tuyệt đối WebSocket VN-Index:** Tuyệt đối không thay đổi hoặc can thiệp bộ thu thập WebSocket VN-Index intraday trên máy local.

---

## 4. Hướng dẫn tạo nhanh Google Drive API Credentials cho GitHub Actions

Để GitHub-hosted Linux runner tự động tải bootstrap từ thư mục `MarketPulseVietnam_Backup` trên Google Drive và đẩy release mới lên Drive khi laptop tắt:

### Bước 1: Lấy `GDRIVE_FOLDER_ID`
1. Mở [drive.google.com](https://drive.google.com) trên trình duyệt và bấm vào thư mục **`MarketPulseVietnam_Backup`**.
2. Nhìn lên thanh địa chỉ trình duyệt: `https://drive.google.com/drive/folders/<CHUỖI_ID_THƯ_MỤC>`.
3. Sao chép `<CHUỖI_ID_THƯ_MỤC>` đó để đặt vào GitHub Secret **`GDRIVE_FOLDER_ID`**.

### Bước 2: Tạo xác thực (Chọn 1 trong 2 cách)

#### Cách A — Dùng OAuth 2.0 Refresh Token (Khuyên dùng cho tài khoản Google cá nhân 400 GB)
1. Truy cập [Google Cloud Console](https://console.cloud.google.com/), tạo hoặc chọn một Project và bật **Google Drive API** (`APIs & Services` → `Library` → tìm `Google Drive API` → `Enable`).
2. Vào `APIs & Services` → `Credentials` → `Create Credentials` → `OAuth client ID` (loại `Web application`, thêm `https://developers.google.com/oauthplayground` vào **Authorized redirect URIs**). Lưu lại **`Client ID`** và **`Client Secret`**.
3. Mở [Google OAuth 2.0 Playground](https://developers.google.com/oauthplayground/):
   - Bấm biểu tượng bánh răng (góc phải trên) → tích chọn **Use your own OAuth credentials** → nhập `Client ID` và `Client Secret`.
   - Ở cột bên trái, nhập scope `https://www.googleapis.com/auth/drive` → bấm **Authorize APIs** và đăng nhập tài khoản Google của bạn.
   - Bấm **Exchange authorization code for tokens** → sao chép giá trị **`Refresh token`**.
4. Vào GitHub Repository → `Settings` → `Secrets and variables` → `Actions`, thêm 4 Repository Secrets:
   - `GDRIVE_FOLDER_ID`
   - `GDRIVE_CLIENT_ID`
   - `GDRIVE_CLIENT_SECRET`
   - `GDRIVE_REFRESH_TOKEN`

#### Cách B — Dùng Service Account JSON
1. Trong Google Cloud Console → `IAM & Admin` → `Service Accounts` → `Create Service Account` → tab `Keys` → `Add Key` → `Create new key` (`JSON`).
2. Mở thư mục `MarketPulseVietnam_Backup` trên Google Drive → bấm **Share (Chia sẻ)** cho địa chỉ email của Service Account (`...@...iam.gserviceaccount.com`) với quyền **Editor**.
3. Thêm 2 Repository Secrets trên GitHub:
   - `GDRIVE_FOLDER_ID`
   - `GDRIVE_SERVICE_ACCOUNT_JSON` (dán toàn bộ nội dung file JSON).

### Bước 3: Upload gói Bootstrap ban đầu lên prefix `marketpulse/`
Sau khi có cấu hình được phê duyệt, chạy một lần trên máy local để đẩy gói bootstrap (4.941 blob bất biến từ Giai đoạn C) lên thư mục Drive:
```powershell
.venv\Scripts\python.exe scripts/eod_storage.py inspect-cloud --config configs/eod_storage.approved.json
.venv\Scripts\python.exe scripts/eod_storage.py upload-bootstrap --config configs/eod_storage.approved.json
```
Khi các GitHub Secrets trên đã hiện diện, workflow `.github/workflows/daily_eod.yml` (ở chế độ `auto`) sẽ tự động chuyển từ `linux-acceptance` sang `cloud-run`.
