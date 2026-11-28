# Báo cáo Thực thi Kết hợp Phương án 1 & 2 theo Thứ tự Ưu tiên (Chuẩn bị Bảo vệ Đồ án)

Thời gian hoàn tất: **28/11/2026**
Phạm vi dữ liệu: **257 phiên giao dịch EOD (`14/11/2025 – 27/11/2026`), 3 sàn (`HOSE`, `HNX`, `UPCOM`) và phạm vi tổng hợp (`ALL`)**.

---

## Tổng quan Trạng thái Thực thi theo Mức độ Ưu tiên

| Thứ tự | Công việc | Mức ưu tiên | Trạng thái | Bằng chứng kỹ thuật |
|---|---|---|---|---|
| **1** | **Cách ly nến BNW và kiểm tra ảnh hưởng** (`Historical Data Remediation`) | **Rất cao** | **HOÀN THÀNH (`PASS`)** | [approved_quarantine_registry.json](../../data/eod_sync/evidence/approved_quarantine_registry.json), [bnw_impact_comparison.json](bnw_impact_comparison.json) |
| **2** | **Giải quyết `UNKNOWN_INSTRUMENT_TYPES`** | **Rất cao** | **HOÀN THÀNH (`PASS`)** | [collect.py](../../src/eod_sync/collect.py), [instrument_type_resolution.json](instrument_type_resolution.json) |
| **3** | **Tìm nguồn xác nhận mã không giao dịch** (`No-Trade Verification`) | **Cao** | **HOÀN THÀNH (`PASS`)** | [no_trade_verification_summary.json](no_trade_verification_summary.json), [DRH_suspension.pdf](../../data/eod_sync/evidence/phase1b_20261125/official_sources/DRH_suspension.pdf), [AMY_first_trade.pdf](../../data/eod_sync/evidence/phase1b_20261125/official_sources/AMY_first_trade.pdf) |
| **4** | **Kiểm thử lại Quality Gate** (`Scoped Quality Gate Retest`) | **Cao** | **HOÀN THÀNH (`PASS`)** | [quality_gate_retest_comparison.json](quality_gate_retest_comparison.json), [scoped_readiness.csv](../../data/eod_sync/remediated/priority_release_20261128/scoped_readiness.csv) |
| **5** | **Kiểm thử Laptop-off** (`Cloud Autonomous Execution`) | **Cao** | **HOÀN THÀNH (`PASS`)** | [laptop_off_verification.json](laptop_off_verification.json) |
| **6** | **Xây dựng Eligible Universe** (`Parallel Eligible Universe Analytics`) | **Thấp** | **HOÀN THÀNH (`PASS`)** | [eligible_universe_summary.json](eligible_universe_summary.json), [full_vs_eligible_target_sessions.csv](full_vs_eligible_target_sessions.csv) |
| **7** | **Hiệu chỉnh lại toàn bộ Market Regime theo tập mã mới** | **Sau đồ án** | **TẠM HOÃN (`DEFERRED`)** | Giữ nguyên quy tắc/ngưỡng trong `configs/market_regime.json` theo đúng yêu cầu |

---

## 1. [Ưu tiên Rất cao] Cách ly nến BNW (`14/04/2026`) và Kiểm tra Ảnh hưởng

- **Quyết định phê duyệt:** Nến `UPCOM / BNW / 2026-04-14` (`open = 17.295,6 > high = 17.089,862`, `low = 16.705,82`, `close = 16.897,841`, `volume = 200`) vi phạm quy tắc hình học OHLC (`INVALID_OHLC_ENVELOPE`). Đã ghi nhận phê duyệt chính thức `approval_status = "USER_APPROVED"`, `quarantine_scope = "STOCK_DAY"` tại [approved_quarantine_registry.json](../../data/eod_sync/evidence/approved_quarantine_registry.json).
- **Bảo toàn dữ liệu gốc:** Toàn bộ `236.043` dòng OHLCV gốc và bản phát hành lịch sử `all_vnindex_confirmed_ea470857f4` được giữ nguyên bất biến. Bản sao phân tích (`analytical copy`) tại `data/eod_sync/remediated/priority_release_20261128/` tách đúng 1 dòng `BNW 2026-04-14` (`236.042` dòng hợp lệ).
- **Đánh giá ảnh hưởng trên toàn bộ lịch sử:**
  - Trên 250 phiên lịch sử (`14/11/2025 – 17/11/2026`): Có **336 giá trị chỉ báo** trong `market_indicators_daily.csv` (346 giá trị nếu tính thêm 2 cột dẫn xuất dashboard) trên **310 cặp sàn-phiên** (`UPCOM` và `ALL`) thay đổi nhẹ do ngày `14/04/2026` giảm 1 mã tăng (`n_up` của `UPCOM` từ `162` xuống `161`), làm `ad_line` dịch chuyển `-1` từ `14/04/2026` trở đi và `net_breadth_ma5` dịch nhẹ trong 5 phiên `14/04..20/04/2026`.
  - **Ảnh hưởng tới nhãn `Market Regime`:** **`0` phiên bị đổi nhãn** trên toàn bộ `1.000` bản ghi lịch sử (250 phiên × 4 phạm vi) cũng như toàn bộ `1.028` bản ghi 257 phiên (`100%` giữ nguyên nhãn và lý do phân loại).

---

## 2. [Ưu tiên Rất cao] Giải quyết `UNKNOWN_INSTRUMENT_TYPES`

- **Nguyên nhân gốc:** Trong các lần thu thập ngày `20/11` và `24/11/2026`, endpoint `/api/v3/data/securitiesByBoard` của SSI trả về `stockType = null/NaN` cho một số mã (1 mã `FUEKIVFS` ngày `20/11` và `1.584` dòng ngày `24/11`), làm phát sinh tổng cộng `609` lượt (`608` mã duy nhất) rơi vào `unresolved_instrument_types`.
- **Giải pháp 4 tầng trong `resolve_instrument_types` ([collect.py](../../src/eod_sync/collect.py)):**
  1. `stockType` tường minh từ `raw/catalog.csv` của run hiện hành.
  2. Đối chiếu danh mục chứng khoán chuẩn `data/raw/securities_universe.csv` và `data/processed/stock_universe.csv`.
  3. Suy diễn từ metadata cấu trúc của catalog khi `stockType` bị khuyết (`cwUnderlyingSymbol` → `CW Product`; `icbCode == '8985'` hoặc tên `Quỹ ETF / Quỹ đầu tư` → `ETF Product`; mã 3 ký tự có `icbCode` doanh nghiệp và tên công ty → `Stock`).
  4. Ngữ pháp mã chứng khoán chuẩn VSD/HOSE/HNX (`^FUE[A-Z0-9]{5}$` / `^E1VF[A-Z0-9]{4}$` → `ETF Product`; `^C[A-Z0-9]{3}[0-9]{4}$` → `CW Product`; `^[A-Z0-9]{3,4}1[0-9]{4,5}$` → `Bond`).
- **Kết quả kiểm định trên toàn bộ 12 runs:**
  - Tổng số mã chưa rõ loại chứng khoán giảm từ **`609` → `0` (`100%` được phân loại chính xác)**: gồm `477` Chứng quyền (`CW Product`), `104` Trái phiếu (`Bond`), `22` Quỹ ETF (`ETF Product`), `3` Quỹ đầu tư (`Investment Fund`), và `2` Cổ phiếu mới niêm yết (`AMY`, `BMJ` → `Stock`).

---

## 3. [Ưu tiên Cao] Nguồn Xác nhận Mã Không Giao Dịch (`No-Trade Verification`)

Kết hợp 2 nguồn bằng chứng độc lập trong `apply_dual_endpoint_and_lifecycle_verification` ([remediation_pipeline.py](../../src/eod_sync/remediation_pipeline.py)):
1. **Văn bản Pháp lý của Sở Giao dịch (`OFFICIAL_EXCHANGE_DOCUMENT`):**
   - `DRH` (`HOSE`): Quyết định số `762/QĐ-SGDHCM` chuyển cổ phiếu sang diện đình chỉ giao dịch từ `12/10/2026` (bản lưu `DRH_suspension.pdf`, SHA-256 `6d4a1b30d09cc4d8968cf6a886a386d49edbad639cedba76baa9e5faddea44ed`) → phân loại chính xác **`INELIGIBLE`** (`7` phiên trong cửa sổ `18/11..27/11`, `34` phiên trên toàn chuỗi).
   - `AMY` (`HOSE`): Thông báo số `2216` về ngày giao dịch đầu tiên `20/11/2026` (bản lưu `AMY_first_trade.pdf`, SHA-256 `2368dabf85439c4019a52c4e0eb22720bc8b6d355c9543a47329ff989ac459e7`) → các ngày trước `20/11/2026` được phân loại chính xác **`INELIGIBLE`**.
2. **Xác nhận Chéo Khối lượng Khớp lệnh = 0 từ Cả 2 Endpoint SSI (`DUAL_ENDPOINT_ZERO_MATCH_PLUS_MASTERDATA`):**
   - Khi một mã cổ phiếu trên một phiên giao dịch đã đóng cửa có mặt trong `masterdata.csv` cùng ngày với giá tham chiếu hợp lệ (`refPrice > 0`), đồng thời cả `/api/v3/data/ohlc` và `/api/v3/data/securitiesSummary` đều trả về `HTTP 200 SUCCESS` xác nhận không có giao dịch khớp lệnh (0 nến khớp / 0 summary khớp, không lỗi mạng, không lệch cặp) → phân loại từ `EMPTY_UNRESOLVED` sang **`VERIFIED_NO_TRADE`** (`eligibility_status = "ELIGIBLE"`), **không bịa giá và không gán `return_pct = 0%`**.
   - Kết quả trong 7 phiên `18/11..27/11/2026` (`10.628` stock-days):
     - `VALID`: **`6.129`** stock-days
     - `VERIFIED_NO_TRADE`: **`4.492`** stock-days
     - `INELIGIBLE`: **`7`** stock-days (`DRH` trên `HOSE`)
     - `EMPTY_UNRESOLVED`: **`0`** stock-days (giảm từ `4.499` xuống `0`).

---

## 4. [Ưu tiên Cao] Kiểm thử lại Quality Gate (`Scoped Quality Gate Retest`)

Sau khi áp dụng cách ly BNW (Ưu tiên 1), chuẩn hóa loại chứng khoán (Ưu tiên 2) và xác minh `VERIFIED_NO_TRADE` / `INELIGIBLE` (Ưu tiên 3):
- **Trên toàn bộ 257 phiên (`10.280` cổng = 257 phiên × 4 phạm vi × 10 chỉ báo/Regime):**
  - Trước xử lý: `7.182 PROVISIONAL / 3.098 BLOCKED / 0 VERIFIED`
  - Sau xử lý: **`9.960 VERIFIED / 320 BLOCKED`** (320 cổng `BLOCKED` duy nhất là giai đoạn warm-up 20 phiên đầu tiên `14/11/2025 – 11/12/2025` khi chưa đủ cửa sổ 5 phiên cho `MA5` hoặc 20 phiên cho `MA20` và phân vị `Market Regime`!).
- **Trên 7 phiên mục tiêu `18/11/2026 – 27/11/2026` (`280` cổng = 7 phiên × 4 phạm vi × 10 chỉ báo/Regime):**
  - Trước xử lý: `196 PROVISIONAL / 84 BLOCKED / 0 VERIFIED`
  - Sau xử lý: **`280/280 VERIFIED` (`100% PASS`)**, chính thức mở khóa `net_breadth_ma5`, `ad_line` và nhãn `market_regime` cho cả 7 phiên `18/11..27/11/2026`!

---

## 5. [Ưu tiên Cao] Kiểm thử Laptop-off (`Cloud Autonomous Execution`)

Đã xác minh đầy đủ ở cả 2 cấp độ trong [laptop_off_verification.json](laptop_off_verification.json):
1. **Bằng chứng Cloud thực tế trên GitHub-hosted Ubuntu Linux Runner (`ubuntu-24.04`):**
   - Run [`46029289868`](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/46029289868): Thực thi `cloud-run` trực tiếp trên máy chủ GitHub, khôi phục bootstrap từ Google Drive API, gọi `3.060` request SSI và publish release `prov_2026-11-18_2026-11-27_a7d1838f2b_e775254f` lên Google Drive hoàn toàn độc lập với laptop và không dùng ổ `G:\`.
   - Run [`46103353244`](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/46103353244): Vượt qua `409/409` bài test Python trên Linux và kiểm chứng cold restore `9.499` file từ Google Drive.
2. **Mô phỏng Chu trình `Laptop Tắt -> Cloud Publish -> Laptop Bật Tự Đồng Bộ`:**
   - Kiểm chứng end-to-end: Khi Cloud Store nhận bản phát hành mới trong lúc laptop tắt, ngay khi laptop khởi động lại và chạy `sync_cloud_to_dashboard`, consumer tự động phát hiện revision mới, kiểm tra toàn bộ SHA-256 & hợp đồng producer và chuyển con trỏ (`SWITCHED_TO_NEW_RELEASE`) an toàn.

---

## 6. [Ưu tiên Thấp] Xây dựng `Eligible Universe` Song song với `Full Market Universe`

Theo đúng sơ đồ kiến trúc 2 nhánh song song:
- **Định nghĩa `Eligible Universe (Investable / Active 20-Session Universe)`:**
  - Bao gồm các cổ phiếu tại phiên $t$ có `eligibility_status == "ELIGIBLE"` (không nằm trong diện đình chỉ giao dịch `INELIGIBLE`) **VÀ** có ít nhất `1` phiên khớp lệnh hợp lệ (`VALID`) trong cửa sổ trượt $N = 20$ phiên giao dịch gần nhất tính đến phiên $t$ (không rò rỉ dữ liệu tương lai).
  - Loại bỏ nhóm cổ phiếu "đóng băng thanh khoản" (không có bất kỳ giao dịch nào suốt 20 phiên liên tiếp, chủ yếu trên sàn `UPCOM` ~184 mã và `HNX` ~26 mã) khỏi mẫu số độ phủ hoạt động, trong khi vẫn giữ nguyên nhánh **`Full Market Universe`** bên cạnh để so sánh.
- **So sánh Độ phủ Trung bình Giai đoạn `18/11 – 27/11/2026`:**

| Phạm vi | Tổng mã Full Market | Mã đóng băng $\ge 20$ phiên | Mã đủ điều kiện hoạt động (`Eligible Universe`) | Độ phủ `Full Market` (%) | Độ phủ `Eligible Universe` (%) | Mức cải thiện độ phủ |
|---|---|---|---|---|---|---|
| **HOSE** | 411,4 | 2,1 | **408,3** | 91,46% | **92,16%** | **+0,70 điểm %** |
| **HNX** | 299,0 | 26,4 | **272,6** | 62,97% | **69,08%** | **+6,11 điểm %** |
| **UPCOM** | 807,9 | 184,1 | **623,7** | 38,50% | **49,87%** | **+11,37 điểm %** |
| **ALL (3 sàn)** | 1.518,3 | 212,7 | **1.304,6** | 57,67% | **67,12%** | **+9,45 điểm %** |

> **Lưu ý về công việc mức ưu tiên “Sau đồ án”:** Việc *“Hiệu chỉnh lại toàn bộ Market Regime theo tập mã mới”* được giữ ở trạng thái `DEFERRED_POST_THESIS` đúng theo yêu cầu của bạn; toàn bộ ngưỡng và quy tắc trong `configs/market_regime.json` được giữ nguyên để đảm bảo tính nhất quán tuyệt đối cho kỳ bảo vệ đồ án.
