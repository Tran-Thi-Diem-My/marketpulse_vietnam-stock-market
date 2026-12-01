# Market Pulse Vietnam (`marketpulse_vietnam-stock-market`)

Hệ thống thu thập dữ liệu, kiểm định chất lượng, tính toán chỉ báo độ rộng – thanh khoản, phân loại trạng thái thị trường (**Market Regime**) và trực quan hóa cho thị trường chứng khoán Việt Nam (`HOSE`, `HNX`, `UPCOM`, `ALL`).

---

## 1. Kiến trúc hệ thống (Phân tách 3 lớp)

Hệ thống được tổ chức theo 3 tầng nghiệp vụ (**Tầng 1: Market Indicators → Tầng 2: Market Regime Classification → Tầng 3: Dashboard & Interpretation**) và tách bạch 3 lớp mã nguồn:

1. **Lớp kết nối & thu thập dữ liệu:**
   - SSI FastConnect REST EOD (`src/api/ssi_client.py`, `src/eod_sync/client.py`, `src/eod_sync/collect.py`).
   - SSI WebSocket Intraday VN-Index độc lập (`src/intraday/collector.py`, `src/intraday/protocol.py`, `src/intraday/operations.py`) và collector thử nghiệm cổ phiếu (`src/intraday/stock_pilot_collector.py`).
   - Lưu trữ đám mây Google Drive API / Object Storage (`src/eod_sync/object_storage.py`, `src/eod_sync/storage_artifacts.py`) và thu thập tin tức RSS (`src/news/rss_collector.py`, `src/news/storage.py`).
2. **Lớp xử lý tài chính & kiểm định chất lượng:**
   - Tính toán 9 chỉ báo thị trường theo phương pháp chính thức **`current_reference_fallback`** (`src/market_indicators.py`), thanh khoản ngành & khối ngoại (`src/money_flow.py`), chỉ báo kỹ thuật cổ phiếu (`src/stock_technical.py`).
   - Phân loại 5 nhóm **Market Regime** (`Broad Rally`, `Narrow Rally`, `Broad Sell-off`, `Choppy`, `Quiet`) kèm `UNCLASSIFIED` (`src/market_regime_classifier.py`), giải thích & kiểm chứng từng phiên (`src/regime_explainability.py`, `src/regime_case_studies.py`).
   - Cổng kiểm định chất lượng theo phạm vi, phân loại 7 trạng thái khả dụng, `Quarantine Registry`, `Coverage Sidecar`, `Eligible Universe` song song với `Full Market Universe` (`src/eod_sync/scoped_quality.py`, `src/eod_sync/remediation_pipeline.py`).
3. **Lớp giao diện & cầu nối trình bày:**
   - Giao diện **React + Express** trong `Dashboard/` (`Dashboard/server.ts`, `Dashboard/localData.ts`, `Dashboard/src/components/*`), kết nối chỉ đọc qua `src/react_dashboard_data.py`.
   - Giao diện **Streamlit** cục bộ dự phòng (`app.py`, `src/dashboard_charts.py`, `src/dashboard_data.py`).

---

## 2. Yêu cầu hệ thống & Cài đặt

- **Python:** 3.11+ (đã kiểm thử trên Python `3.12.10` Windows 11 và `3.12.16` Ubuntu 24.04).
- **Node.js:** 20+ (kèm `npm`) để chạy giao diện React Dashboard.

```powershell
# 1. Tạo môi trường ảo Python và cài đặt các thư viện cốt lõi
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-eod-lock.txt

# (Tùy chọn) Nếu chạy thêm Streamlit app.py hoặc WebSocket collector:
.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.venv\Scripts\python.exe -m pip install -r requirements-websocket.txt

# 2. Cài đặt thư viện giao diện React Dashboard
Push-Location Dashboard
npm.cmd ci
Pop-Location
```

---

## 3. Cấu hình môi trường (`.env`)

Mã nguồn **không chứa thông tin xác thực thật** (`.env` bị loại trừ trong `.gitignore`). Mẫu cấu hình đầy đủ nằm tại [`.env.example`](.env.example).

- **Khi chạy Dashboard chấm bài offline:** **Không bắt buộc tạo `.env`** (không cần SSI API Key hay Google Drive OAuth).
- **Khi chạy thu thập dữ liệu thật từ SSI hoặc đồng bộ Cloud:** Sao chép `.env.example` thành `.env` và điền các biến cần thiết:

| Biến môi trường | Mục đích | Bắt buộc khi |
|---|---|---|
| `SSI_API_KEY`, `SSI_API_SECRET` | Xác thực SSI FastConnect Data API | Thu thập dữ liệu EOD / WebSocket mới từ SSI |
| `SSI_BASE_URL`, `SSI_WEBSOCKET_URL` | Endpoint REST (`https://api.ssi.com.vn`) và WebSocket (`wss://stream.ssi.com.vn/ws/v3`) | Thu thập dữ liệu trực tiếp từ SSI |
| `GDRIVE_FOLDER_ID`, `GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN` | Xác thực OAuth 2.0 kết nối Google Drive API lưu trữ bootstrap & release EOD | Chạy Cloud EOD trên GitHub Actions hoặc đồng bộ Cloud-to-Dashboard |
| `GDRIVE_SERVICE_ACCOUNT_JSON` | Thay thế OAuth khi dùng Shared Drive / Workspace có phân quyền | Tùy chọn |
| `VIETPULSE_CLOUD_AUTOSYNC` | Bật/tắt tự động kiểm tra release mới từ Cloud khi mở Dashboard (`true`/`false`) | Tùy chọn (mặc định `true`) |
| `VIETPULSE_NEWS_AUTOCOLLECT` | Bật/tắt tự động thu thập tin tức RSS mỗi 15 phút khi server chạy (`true`/`false`) | Tùy chọn (mặc định `true`) |

Cấu hình quy tắc Market Regime nằm tại `configs/market_regime.json`, lịch giao dịch xác minh tại `configs/hose_collection_calendar.json`, cấu hình đồng bộ tại `configs/daily_ohlcv_sync.json` và mẫu cấu hình lưu trữ tại `configs/eod_storage.example.json`.

---

## 4. Hướng dẫn chạy chương trình & Kiểm thử

### 4.1. Chạy React Dashboard để chấm bài (Offline — 2 bước sau khi cài đặt)

Vì thư mục `data/` không đẩy trực tiếp vào lịch sử Git, dự án cung cấp gói dữ liệu đã xử lý **`marketpulse_grading_data.zip`** (~55 MB, không chứa secret hay raw JSON thô) đính kèm tại phần nộp bài / GitHub Releases:

```powershell
# Bước 1: Đặt file marketpulse_grading_data.zip vào thư mục gốc dự án rồi giải nén & kiểm tra SHA-256
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/restore_grading_data.ps1

# Bước 2: Khởi chạy Dashboard và mở trình duyệt tại http://127.0.0.1:3000
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_dashboard.ps1
```

*(Để đóng gói lại `marketpulse_grading_data.zip` mới nhất từ máy phát triển: `.venv\Scripts\python.exe -X utf8 scripts/pack_grading_data.py pack`)*

### 4.2. Chạy Streamlit Dashboard dự phòng & Các pipeline phân tích

```powershell
# Chạy Dashboard Streamlit cục bộ
.venv\Scripts\python.exe -X utf8 scripts/build_eod_dashboard_data.py
.venv\Scripts\python.exe -m streamlit run app.py

# Tính toán & kiểm định 9 chỉ báo Tầng 1 và dòng tiền ngành/khối ngoại
.venv\Scripts\python.exe -X utf8 scripts/build_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/survey_market_indicator_distributions.py
.venv\Scripts\python.exe -X utf8 scripts/build_money_flow.py

# Chạy tổng hợp xử lý dữ liệu lịch sử (Cách ly BNW, chuẩn hóa loại chứng khoán, xác minh No-Trade & Eligible Universe)
.venv\Scripts\python.exe -X utf8 scripts/run_priority_remediation.py
```

### 4.3. Chạy bộ kiểm thử tự động (Automated Tests)

Dự án có **35 module kiểm thử Python (`413` test độc lập)**, **8 bộ kiểm thử Node (`30` test)** và **10 kịch bản Playwright E2E**:

```powershell
# Chạy toàn bộ bộ kiểm thử Python (chặn mạng ngoài & bảo vệ dữ liệu thật)
.venv\Scripts\python.exe -X utf8 scripts/run_stage_f_acceptance.py python

# Hoặc chạy nhanh các module tính toán tài chính & kiểm định chất lượng trọng tâm
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_market_breadth tests.test_return_dispersion tests.test_market_regime tests.test_regime_explainability tests.test_scoped_quality tests.test_priority_remediation -v

# Chạy kiểm thử đơn vị Node, kiểm tra kiểu TypeScript và build production cho Dashboard
Push-Location Dashboard
npm.cmd test
npm.cmd run lint
npm.cmd run build
Pop-Location
```

---

## 5. Cấu trúc mã nguồn & Cấu trúc dữ liệu

### 5.1. Cấu trúc thư mục mã nguồn

```text
marketpulse_vietnam-stock-market/
├── .github/workflows/daily_eod.yml  # Pipeline EOD tự động trên GitHub Actions (17:30, 20:30, 07:30 VN)
├── configs/                         # Quy tắc Market Regime, lịch giao dịch HOSE/HNX/UPCOM, cấu hình sync/news
├── src/
│   ├── api/                         # Client kết nối SSI FastConnect
│   ├── eod_sync/                    # Thu thập, replay, kiểm định chất lượng, Quarantine, Object Storage, Remediation
│   ├── intraday/                    # Collector WebSocket VN-Index & thử nghiệm cổ phiếu intraday
│   ├── news/                        # Thu thập, xếp hạng và lưu trữ tin tức RSS (SQLite)
│   ├── market_indicators.py         # Tầng 1: 9 chỉ báo độ rộng, lợi suất, thanh khoản & Return Dispersion
│   ├── market_regime_classifier.py  # Tầng 2: Phân loại 5 trạng thái thị trường + UNCLASSIFIED
│   ├── regime_explainability.py     # Giải thích cây điều kiện, tín hiệu ủng hộ/trái chiều theo phiên
│   ├── regime_case_studies.py       # Kiểm chứng phép tính độc lập trên 6 phiên điển hình & 1.000 bản ghi
│   ├── money_flow.py                # Thanh khoản theo ngành ICB và dòng tiền khối ngoại
│   ├── stock_technical.py           # Chỉ báo kỹ thuật cổ phiếu (MA20/50/200, BB, RSI14, MACD, ATR14)
│   └── react_dashboard_data.py      # Cầu nối JSON chỉ đọc cho React Dashboard
├── Dashboard/                       # Ứng dụng web React + TypeScript + Express + bộ test Node/Playwright
├── scripts/                         # Các script vận hành, đồng bộ cloud, đóng gói dữ liệu chấm bài, nghiệm thu
├── tests/                           # 35 module kiểm thử tự động Python
├── docs/                            # Bộ tài liệu kiến trúc, phương pháp luận, data dictionary & vận hành
├── report/                          # Hồ sơ kiểm chứng & bằng chứng nghiệm thu từng giai đoạn
└── app.py                           # Dashboard Streamlit cục bộ
```

### 5.2. Cấu trúc dữ liệu (`data/`)

Dữ liệu EOD áp dụng cơ chế **2 kênh công bố bất biến, độc lập** (không ghi đè chéo) cùng **nhánh phân tích kép**:

- `data/eod_sync/active.json` → trỏ tới bản phát hành **Historical/Verified** (`all_vnindex_confirmed_ea470857f4`, 250 phiên xác nhận `14/11/2025 – 17/11/2026`, 229.914 mã–phiên).
- `data/eod_sync/provisional_active.json` → trỏ tới bản phát hành **Provisional** độc lập (cập nhật tự động qua GitHub Actions + Google Drive API tới phiên mới nhất `30/11/2026`).
- `data/eod_sync/remediated/priority_release_20261128/` → bản phân tích đã cách ly nến BNW, xác minh mã không giao dịch và chạy song song **Eligible Universe (20 phiên)** với **Full Market Universe**.
- `data/eod_sync/session_ledger.json` & `status.json` → sổ cái trạng thái từng phiên (`schema_version: 2`, chính sách `EOD_QUALITY_1C_V1`) và lịch sử retry/lỗi API.
- Các bảng CSV/SQLite cốt lõi trong bản phát hành:
  - `processed/market_ohlcv_full.csv`, `securities_summary_full.csv`, `market_stock_daily.csv`: dữ liệu giá, khớp lệnh, lợi suất chuẩn hóa theo mã–sàn–ngày.
  - `processed/market_indicators_daily.csv`, `market_regimes_daily.csv`, `market_eod_dashboard.csv`: 9 chỉ báo Tầng 1, đặc trưng & nhãn Market Regime Tầng 2.
  - `coverage_sidecar.csv`, `scoped_readiness.csv`, `quarantine_registry.json`: theo dõi độ phủ (`expected/valid/no_trade/unresolved/ineligible`), trạng thái cổng (`VERIFIED/PROVISIONAL/BLOCKED`) và bằng chứng cách ly.
  - `data/intraday/processed/vnindex_YYYY-MM-DD.csv` & `reports/session_YYYY-MM-DD.json`: chuỗi tick VN-Index WebSocket thực và báo cáo kết nối.
  - `data/news/market_news.sqlite`: cơ sở dữ liệu tin tức RSS đã chuẩn hóa.

Chi tiết từng cột dữ liệu và lược đồ sổ cái xem tại [`docs/data_dictionary.md`](docs/data_dictionary.md).

---

## 6. Giới hạn đã biết (Known Limitations)

1. **Độ đầy đủ dữ liệu nguồn SSI & tách bạch kênh Historical/Provisional:**
   - Kênh Historical xác nhận gốc giữ nguyên mốc `17/11/2026` kèm ghi nhận cảnh báo nến lỗi hình học **BNW ngày `14/04/2026`** (`open > high`). Việc cách ly nến BNW và xác minh mã không giao dịch (`VERIFIED_NO_TRADE` từ đối chiếu 2 endpoint + văn bản Sở cho `DRH`/`AMY`) được triển khai tách biệt trong nhánh `remediated` (bảo toàn 100% raw gốc, 0 phiên bị đổi nhãn Market Regime).
   - Trên kênh Provisional chưa áp dụng xác minh bổ sung, các mã trả rỗng ở cả 2 endpoint vẫn giữ là `EMPTY_UNRESOLVED`, không bịa giá hay gán lợi suất `0%`; 7 chỉ báo đơn phiên công bố ở mức `PROVISIONAL`, còn `MA5`, `A/D Line` và nhãn `Market Regime` chính thức bị chặn (`BLOCKED / null`) khi chuỗi lịch sử chưa hoàn chỉnh.
2. **Phạm vi benchmark của `ALL`:**
   - Thị trường Việt Nam chưa có chỉ số tổng hợp chính thức cho cả 3 sàn; do đó phạm vi `ALL` sử dụng **VN-Index Return (HOSE)** làm tham chiếu trong khi các chỉ báo độ rộng và lợi suất vẫn tính trên cả 3 sàn (`HOSE + HNX + UPCOM`). Giới hạn này được công bố rõ trên cả Dashboard và báo cáo.
3. **Phân ngành & dữ liệu khối ngoại/vốn hóa:**
   - Giao diện hiện dùng bảng phân ngành **ICB cũ của SSI (10 ngành)**; module ICB 11 ngành được giữ tách biệt do chưa nghiệm thu nguồn phân ngành thực tế (`UNVERIFIED`).
   - Dữ liệu SSI không cung cấp vốn hóa lịch sử đầy đủ; thanh khoản ngành tính trên giá trị khớp lệnh, không suy diễn thành dòng tiền ròng; dữ liệu khối ngoại thiếu giữ `null` (không điền `0`).
4. **Dữ liệu Intraday WebSocket & Realtime Breadth:**
   - Collector VN-Index WebSocket chạy độc lập trên máy cục bộ để ghi nhận chỉ số VN-Index theo thời gian thực. Thử nghiệm thu thập cổ phiếu 5–20 mã chỉ mang tính đánh giá kỹ thuật, **chưa phải Net Breadth hay Market Regime realtime toàn thị trường**.
5. **Diễn giải tài chính & hạng mục sau đồ án:**
   - Phân loại Market Regime và kiểm chứng 6 hồ sơ điển hình xác nhận **tính chính xác của phép tính và tính nhất quán của bộ quy tắc**, không khẳng định trạng thái kinh tế độc lập hay năng lực dự báo giá tương lai.
   - Nhánh **Eligible Universe (cửa sổ hoạt động 20 phiên)** đã chạy song song với `Full Market Universe` để đối chiếu độ phủ; việc **hiệu chỉnh lại toàn bộ ngưỡng phân loại Market Regime trên tập mã mới** được xếp vào lộ trình phát triển sau đồ án.
6. **Vận hành Cloud GitHub Actions:**
   - Lịch chạy `cron` trên GitHub Actions có thể có độ trễ hàng đợi nhẹ và yêu cầu workflow nằm trên nhánh mặc định. Dashboard local vẫn cần tiến trình server chạy trên máy người dùng khi truy cập `http://127.0.0.1:3000`.

---

## 7. Tài liệu kỹ thuật & Báo cáo nghiệm thu chi tiết

- **Kiến trúc & Dữ liệu:** [Kiến trúc & luồng dữ liệu](docs/system_architecture.md) · [Data dictionary & Session Ledger](docs/data_dictionary.md) · [Chính sách coverage & publication](docs/eod_quality_policies.md) · [Phương pháp tính lợi suất & giới hạn](docs/reference_price_validation.md) · [Công thức Return Dispersion](docs/methodology.md)
- **Market Regime & Giải thích:** [Quy tắc 5 nhóm Market Regime](docs/market_regime_rules.md) · [Giải thích & Kiểm chứng 6 hồ sơ](docs/market_regime_explainability.md) · [Báo cáo rà soát benchmark ALL & 250 phiên](report/market_regime_review_20261119.md)
- **Ngành, Dòng tiền & Kỹ thuật:** [Thanh khoản ngành ICB & khối ngoại](docs/money_flow_icb1.md) · [Chính sách ICB 11](docs/industry_icb11.md) · [Biểu đồ kỹ thuật cổ phiếu](docs/stock_technical_charts.md) · [Hướng dẫn React Dashboard](Dashboard/README.md) · [Dashboard EOD & Intraday](docs/dashboard_eod_intraday.md)
- **Intraday WebSocket & Pilot:** [Collector VN-Index WebSocket](docs/vnindex_websocket.md) · [Collector cổ phiếu thử nghiệm](docs/stock_pilot_collector.md)
- **Vận hành Cloud & Nghiệm thu:** [Vận hành GitHub Actions Daily EOD](docs/github_actions_daily_eod.md) · [Triển khai Cloud & Giới hạn vận hành](docs/eod_operations.md) · [Báo cáo nghiệm thu kỹ thuật Giai đoạn F](report/eod_stageF_acceptance_20261127/report.md) · [Báo cáo thực thi Ưu tiên 1–6 (BNW, Instrument Types, No-Trade, Quality Gate, Eligible Universe)](report/priority_remediation_20261128/report.md)
