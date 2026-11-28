# Giai đoạn 1B — Chẩn đoán dữ liệu và phương án xử lý

Ngày 25/11/2026. **Phạm vi chẩn đoán: PASS; publication production: BLOCKED.** Chỉ thực hiện TASK-1B-01 đến 04 và phân tích BNW tại TASK-1B-07 theo mục 17 yêu cầu. Không triển khai các chính sách production trước phê duyệt.

## Trước triển khai và bằng chứng đầu vào

Đã rà lại repository, active, process và task. Active vẫn 17/11; không thấy Python collector/EOD đang chạy, task EOD Ready. Run phục hồi có 7.591 stock-days: 4.343 VALID, 3.248 EMPTY, không còn unpaired. 6.100 manifest entries được xác minh; replay observations khớp từng khóa/kết quả với audit. Lịch sử pair được kiểm tra lại bằng quy tắc hiện hành: 229.913/229.914 hợp lệ, loại BNW invalid khỏi thống kê last valid (không sửa nguồn).

Đầu vào được pin tại [profile_summary.json](profile_summary.json), [inspection_before.json](inspection_before.json), [input_integrity.json](input_integrity.json). Source run `data\eod_sync\runs\recovery_2026-11-25_20261125T102434Z`; candidate đã có `data\eod_sync\candidates\recovery_2026-11-25_20261125T102434Z_0e8b7bdfe2`. Đã sử dụng diagnosis_final và transitions của giai đoạn 1 để đối chiếu bối cảnh; kết quả mới tính lại từ native checkpoints và dữ liệu lịch sử, không mặc định các số cũ đúng.

## TASK-1B-01 — toàn bộ trường hợp rỗng

| board | symbols | stock_days | valid_stock_days | empty_stock_days | empty_rate_pct |
|---|---|---|---|---|---|
| HNX | 299 | 1495 | 941 | 554 | 37.06 |
| HOSE | 412 | 2056 | 1892 | 164 | 7.98 |
| UPCOM | 808 | 4040 | 1510 | 2530 | 62.62 |
| ALL | 1519 | 7591 | 4343 | 3248 | 42.79 |

868 mã có ít nhất một phiên rỗng: A = 394 rỗng cả năm phiên, B = 474 thiếu xen kẽ; C = 339 có lịch sử hợp lệ là tập con A, 55 mã A không có pair hợp lệ trong cửa sổ lịch sử đã lưu. Các nhóm không phải nguyên nhân chính thức. D = 0 trong nhóm rỗng theo tín hiệu thay đổi universe hiện có; E vẫn cần xác minh nguyên nhân theo ngày. UPCOM chiếm 2.530/3.248 stock-days rỗng. Toàn bộ 3.248 có MasterData nhưng thiếu cả OHLC và Summary ở checkpoint trước thử mới.

[empty_profile_by_symbol.csv](empty_profile_by_symbol.csv) có tần suất, chuỗi thiếu, last valid cùng/khác sàn, first/last metadata, nhóm và trạng thái UNKNOWN. [empty_stock_days.csv](empty_stock_days.csv) có từng stock-day và last valid trước ngày đó; [empty_profile_by_session.csv](empty_profile_by_session.csv) và [empty_profile_by_board.csv](empty_profile_by_board.csv) phân tích theo phiên/sàn/ALL. [empty_root_cause_report.md](empty_root_cause_report.md).

## TASK-1B-02/03 — universe và trạng thái giao dịch

Universe hiện tại = MasterData đúng ngày giao với tập SSI Stock hiện tại hoặc legacy. Cả 1.519 mã nằm trong catalog Stock, không thấy nonstock hoặc missing current catalog trong tập phục hồi; không quan sát chuyển sàn trong so sánh active/current. Đây không chứng minh universe lịch sử đầy đủ hoặc tất cả được phép giao dịch.

Catalog và universe được thu lúc khoảng 16:30 ngày 25/11 (chi tiết UTC trong [universe_audit.json](universe_audit.json)), sau một số phiên mục tiêu. Chỉ 42 mã có firstTradingDate, 0 có lastTradingDate. Không có nguồn status theo ngày hoàn chỉnh để kiểm tra hết đình chỉ/hạn chế/hủy niêm yết. Không loại mã vì trả rỗng.

AMY/BMJ mới xuất hiện trong MasterData từ 20/11: HOSE tăng từ 410 lên 412 mã, HNX 299 và UPCOM 808. Thông báo HOSE trên website issuer xác nhận AMY niêm yết có hiệu lực 09/11 và giao dịch đầu tiên 20/11; không tạo missing stock-day cho AMY trước ngày đó. BMJ có giao dịch quan sát từ 20/11, chưa có chứng nhận first-trade được chấp nhận từ catalog này. [universe_changes.csv](universe_changes.csv), [universe_eligibility_by_stock_day.csv](universe_eligibility_by_stock_day.csv).

Đã lưu sáu tài liệu primary trong chín nguồn thử: bốn tài liệu SSI, AMY và quyết định DRH 762/QĐ-SGDHCM (đọc scan gốc, đình chỉ từ 12/10). Chưa đóng chuỗi quyết định thay thế/khôi phục đến các ngày mục tiêu; không áp INELIGIBLE cho DRH tự động. HNX ECI/GKM bị lỗi kiểm tra chứng thư khi capture, không tắt TLS verify và không xem lỗi truy cập là status. [official_source_manifest.json](official_source_manifest.json), [official_status_review.csv](official_status_review.csv), [eligibility_verification.csv](eligibility_verification.csv).

Điều kiện tối thiểu cho VERIFIED_NO_TRADE, INELIGIBLE, MISSING_DATA và ledger effective/observed time đã đề xuất tại [verification_policy_options.md](verification_policy_options.md). Không có stock-day nào được tự động chuyển VERIFIED_NO_TRADE hoặc INELIGIBLE trong production.

Nguồn primary: [SSI catalog](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesByBoard), [SSI Summary](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary), [SSI MasterData](https://developers.ssi.com.vn/en/docs/api-reference/data-masterData), [SSI OHLC](https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc), [AMY/HOSE notice](https://amy.vn/pictures/files/investor/cong-bo-thong-tin/thang-11/cv-105-cong-bo-thong-tin-bat-thuong-niem-yet-va-ngay-giao-dich-dau-tien.pdf), [DRH/HOSE decision](https://staticfile.hsx.vn/Uploads/UploadDocuments/2502258/20261005%20-%20DRH%20-%20QD%20762%20chuyen%20CP%20tu%20HCGD%20sang%20DCGD.pdf).

## TASK-1B-04 — phép thử truy vấn có giới hạn

13 mã được chọn trước fetch, đủ ba sàn và các cohort có mặt; 22 stock-days so sánh, 18 trong số đó là EMPTY cũ. Đã thực hiện **108/110 logical requests**, 108 HTTP events GET, tổng thời gian các thao tác 44.94s (bao gồm thời gian throttle/retry; không phải độ trễ mạng thuần). Dùng DailySSI hiện có, rate cấu hình 2 requests/s, tối đa hai attempt cho lỗi transient; không suy ra hạn mức tài khoản từ rate này.

36 request OHLC dạng ngày YYYY/MM/DD theo mô tả tài liệu bị HTTP 400, không phải data rỗng. Sáu timestamp controls ban đầu thành công, sau đó dùng 30 request xác minh định dạng trong phần ngân sách còn lại; tổng vẫn 108. Không sửa collector: format timestamp collector hiện dùng hoạt động. HTTP 400 không retry vô hạn; retained error logs tách khỏi native success. Schema error/empty/valid được giữ riêng.

ALT HNX 25/11 có pair native VALID mới; cả range timestamp và single-day đều trả bản ghi. 1/18 stock-days rỗng được lấy mẫu có pair mới = 5,56%, không suy rộng ra toàn bộ. Trong phép thử mới, số single-day VALID bị fresh range bỏ sót = 0. Hai query diễn ra khác thời điểm; không khẳng định nguyên nhân nội bộ SSI hoặc quan hệ nhân quả chỉ do shape. Đợt giai đoạn 1 vẫn có bằng chứng query shape/timing khác phản hồi, nên fallback được đề xuất có giới hạn, không áp tự động hoặc retry 3.248 hàng hàng loạt.

ALT mới chỉ được ghi trong [stock_day_resolution.csv](stock_day_resolution.csv), raw riêng và checksum. Candidate/active cũ chưa merge: baseline vẫn 3.248 EMPTY; đã có 1 pair bằng chứng mới, còn 3.247 chưa có pair mới. Đây không đồng nghĩa 3.247 mã không giao dịch.

[query_strategy_comparison.json](query_strategy_comparison.json) có từng query, dates, response rows, HTTP status/attempt, thời gian, nguồn/SHA và ngân sách; [query_stock_day_results.csv](query_stock_day_results.csv) có so sánh từng cặp; [query_sample_plan.json](query_sample_plan.json) là kế hoạch đã chốt trước fetch. Replay kiểm tra checksum và query identity, không gọi SSI lại.

## TASK-1B-07 — BNW và tác động tài chính

Open 17.295,6 > High 17.089,862 vẫn tái hiện. Close OHLC/Summary 16.897,841, quantity cùng 200; Summary priceChange 400, return +2,3%, Master refPrice 17.400 cho change/ref = +2,2988506%. Ngược lại close/ref - 1 = -2,8859713% chỉ là chẩn đoán khác cơ sở giá, không dùng để thay lợi suất chính thức.

OHLC value 3.379.568,2 khác Summary totalMatchValue 3.520.000; file SSI trước đó xác nhận bộ adjusted và unadjusted tương ứng. Cross-endpoint và file cùng SSI không phải xác nhận từ một nhà cung cấp độc lập. Có thêm native exact-day mới, đối chiếu tại [bnw_impact_analysis.json](bnw_impact_analysis.json). Không kết luận toàn stock-day hợp lệ từ Close/volume khớp.

Phép thử field withholding Open/High trên bản sao cho panel hoàn toàn giống baseline: các chỉ báo dùng return từ Summary/priceChange-reference, Close chỉ phục vụ diagnostic, totalMatchValue phục vụ liquidity. OHLC history và candle vẫn invalid; không thể đánh dấu candle hợp lệ hoặc phê duyệt field-level quarantine chỉ dựa trên kết quả này.

Phép thử omission toàn stock-day trên bản sao tạo **346 khác biệt giá trị metric**, **310 board-date bị ảnh hưởng** ở UPCOM/ALL; HOSE/HNX không ảnh hưởng trực tiếp. Cụ thể bỏ một mã UP: n_up/n_valid giảm một ở 14/04, A/D Line giảm một từ ngày đó đến hết dữ liệu; MA5 chịu ảnh hưởng năm phiên. Net Breadth, EW, A/D Ratio, AAR, Up Value, Up/Down Value, dispersion thay đổi tại ngày gốc; Median và số DOWN/FLAT không đổi trong mẫu thực này nhưng vẫn là dependency cần đánh giá khi quarantine khác. Mọi indicator và feature/Market Regime được tính lại bằng engine/config hiện có: **0 label và 0 classification_reason thay đổi** trong phép thử BNW. Chưa đánh giá toàn bộ tổ hợp missingness như một production treatment.

[bnw_financial_impact_analysis.csv](bnw_financial_impact_analysis.csv), [bnw_regime_changes.csv](bnw_regime_changes.csv), [bnw_dependency_references.json](bnw_dependency_references.json) và [bnw_research_only/manifest.json](bnw_research_only/manifest.json) ghi rõ RESEARCH_ONLY_NOT_FOR_PUBLICATION. Không tạo giá/candle thay thế hoặc loại BNW khỏi official history.

Để minh họa độ bất định do missingness, ALL 25/11 observed breadth -23.19%; khoảng nhận dạng hướng giá có thể từ -56.81% đến 30.74% nếu mọi unresolved đều eligible và có return hữu hạn. Đây là bound có điều kiện, không phải dữ liệu được điền hoặc ước lượng thị trường. Thiếu return/value không cho phép ràng buộc đầy đủ median/EW/liquidity/Regime mà không có giả định thêm. [missing_breadth_sensitivity.csv](missing_breadth_sensitivity.csv).

## Phương án chính sách, kiểm thử và bàn giao

Đã chuẩn bị các đề xuất để xem xét, **chưa áp production**: [verification_policy_options.md](verification_policy_options.md), [data_coverage_policy.md](data_coverage_policy.md), [quarantine_policy.md](quarantine_policy.md), [quality_gate_review.md](quality_gate_review.md). Ưu tiên BNW A nếu có correction; B whole-day quarantine chỉ là lựa chọn nghiên cứu chờ phê duyệt; C chưa đủ chứng cứ độc lập, D cần quyết định riêng về basis. Không thay gate hoặc threshold để candidate vượt kiểm định.

**100/100 kiểm thử PASS**, gồm toàn bộ 89 cũ và 11 mới: chuỗi thiếu theo phiên, không look-ahead, profile không suy diễn no-trade, historical pair invalid/mismatch, universe flag không tự loại, sample budget, bounds, range/single replay không publish, raw tampering và request cap. [tests.json](tests.json), [tests.txt](tests.txt). Đây không phải production acceptance hoặc nghiệm thu browser/cloud.

Preservation **PASS**: 249 file hiện hữu không đổi, hash 94 output active, output candidate phase 1, 6.100 raw manifest entries cùng native probe và tài liệu primary được kiểm tra lại. [preservation_checks.json](preservation_checks.json). Source mới: `src/eod_sync/quality_audit.py`, `scripts/audit_eod_phase1b.py`, `scripts/fetch_eod_quality_sources.py`, `tests/test_eod_quality_audit.py`; báo cáo/scenario trong thư mục này. Không sửa source hiện hữu. Pypdf chỉ cài ở `.tmp/phase1b-pdf` phục vụ đọc tài liệu; không đổi dependencies. Raw/source documents ở ignored `data/`, không commit/upload cloud. Không thay Windows task, Dashboard, VN-Index hoặc 20-stock collector, không mở rộng 50 mã.

Acceptance đầy đủ và phạm vi từng PASS/DEFERRED/BLOCKED tại [acceptance_results.json](acceptance_results.json). TASK-01..04 đã thực hiện về chẩn đoán/nghiên cứu; không có tuyên bố tất cả nguyên nhân missing đã được giải quyết. AC-Q10 và Q15 vẫn BLOCKED vì chưa có policy approved hoặc dữ liệu đủ để công bố. Các task classifier/quarantine/coverage/gate production và comparative candidates đầy đủ chưa triển khai theo giới hạn mục 17.

Đề nghị xem xét riêng chính sách bằng chứng lifecycle, coverage sidecar giữ UNKNOWN và treatment BNW trước bước tiếp. Active/dashboard xác nhận vẫn **17/11/2026**; không báo UP_TO_DATE, không công bố candidate nghiên cứu như chính thức.
