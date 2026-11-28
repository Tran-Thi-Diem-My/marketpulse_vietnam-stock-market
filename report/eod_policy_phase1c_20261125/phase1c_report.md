# Giai đoạn 1C — chính sách chất lượng và scoped release

**Triển khai/nghiệm thu nghiên cứu: PASS. Production acceptance: NOT_PERFORMED; publication: BLOCKED.** Active xác nhận vẫn 2026-11-17. Không gọi publisher production, không cập nhật pointer. Approval đã pin tại [policy_decision.txt](policy_decision.txt), [policy_approval.json](policy_approval.json).

## Kết quả chính và phạm vi có thể trình bày

| Phạm vi 18–25/11 | Verified mới | Provisional | Blocked |
|---|---|---|---|
| HOSE | Không | 7 chỉ báo đơn phiên | MA5, A/D Line, Market Regime |
| HNX | Không | 7 chỉ báo đơn phiên | MA5, A/D Line, Market Regime |
| UPCOM | Không | 7 chỉ báo đơn phiên | MA5, A/D Line, Market Regime |
| ALL | Không | 7 chỉ báo đơn phiên | MA5, A/D Line, Market Regime |

Provisional ở đây mới được stage trong research, chưa hiển thị/kích hoạt dashboard production. Bảy chỉ báo: Net Breadth, Median Return, Equal-Weighted Return, Advance/Decline Ratio, Average Absolute Return, Up/Down Matched Trading Value Ratio, Return Dispersion. Phải kèm ngày, số lượng expected/valid/unresolved và nhãn tập quan sát. Không công bố như kết quả đầy đủ toàn thị trường. C0 legacy active đến 17/11 được giữ nguyên, không phải VERIFIED mới dưới policy 1C. [target_scoped_readiness.csv](target_scoped_readiness.csv), [publication_scope_summary.csv](publication_scope_summary.csv).

## ALT và Availability Classification

Đã kiểm tra native ALT, HNX, 25/11: checksum/query endpoint/symbol/date, dated board từ universe, giá/volume pair và không xung đột checkpoint cũ. Copy native vào clone mới rồi dùng collect.read_pages và observations hiện có; không viết response tổng hợp. Candidate C2 độc lập tính lại qua recalculate hiện có. Counts từ replay: **{'VALID': 4344, 'EMPTY_UNRESOLVED': 3247}**, một chuyển trạng thái duy nhất ALT EMPTY → VALID. Không hard-code counts; không gọi SSI thêm (0 API calls). [alt_integration.json](alt_integration.json), [alt_transition.csv](alt_transition.csv).

Classification hỗ trợ đủ bảy trạng thái, eligibility riêng, evidence hash/version/effective/observed/supersession và sentinel legacy. Toàn bộ **383,266 stock-days** lịch sử/target trong C3 có ledger và replay quyết định đúng tuyệt đối trên timestamp/provenance pin. Five target sessions có 7.591 stock-days, 4.344 VALID và 3.247 EMPTY; eligibility vẫn UNKNOWN, không bulk no-trade/ineligible. MasterData không được coi là quyền giao dịch. [stock_day_resolution.csv](stock_day_resolution.csv), ledger lịch sử ở C3, [availability_policy.md](availability_policy.md).

## Sidecar, dependency và scoped gate

Coverage Sidecar tách expected candidates, listed/eligible chưa xác minh (null), observed, valid, no-trade, unresolved, invalid/quarantined và indicator-specific numerator. Giá trị giao dịch thị trường thiếu benchmark độc lập → null. Expected năm phiên vẫn 7.591 kể cả quarantine; không làm tỷ lệ tăng giả bằng bỏ mẫu lỗi. Formula/denominator chính thức của engine giữ nguyên, coverage trong observed panel không thay cho sidecar expected coverage. [coverage_sidecar.csv](coverage_sidecar.csv), [target_coverage_summary.csv](target_coverage_summary.csv).

Dependency map có đủ mười nhóm chỉ báo/Regime: required/optional fields, valid criteria, denominator, history, missingness, quarantine, publication. Gate nhận expected calendar riêng để phát hiện session mất giữa chuỗi, kiểm tra MA5, toàn origin A/D, previous MA20, lagged quantiles và benchmark. ALL không kế thừa pass từ HOSE. [indicator_dependency_map.json](indicator_dependency_map.json), [scoped_quality_gate_policy.md](scoped_quality_gate_policy.md).

Hai layer độc lập nằm trong C5/layers, mỗi lớp có active_manifest, manifest, analytics và sidecar riêng; verified layer mới rỗng, provisional không seed verified history. Market Regime blocked có official label null/INDETERMINATE, giữ raw observed label chỉ trong comparison research. Status công bố tách status thực thi. [candidate_inventory.json](candidate_inventory.json).

## BNW: hai candidate nghiên cứu và provenance

Registry được tạo theo quy tắc candle invalid tổng quát, không miễn trừ ticker. Source candle/legacy history còn nguyên; events có ID, key, fields, original values, source/hash, rule, allowed/prohibited usage, approval research, resolution/time và supersession. Replay không mutate nguồn; correction cần authority, basis, checksum, identity và pair hợp lệ, rồi replay/gate lại. Chưa có correction chính thức để áp production. [quarantine_registry.json](quarantine_registry.json).

C4A cách ly các trường tranh chấp Open/High trong analytical copy, không công nhận candle hợp lệ. Numeric panel/indicator/regime của C4A so C2 giống nhau: **True**, vì engine không dùng Open/High trực tiếp. Đây không xác minh độc lập các trường còn lại: native Summary/SSI file là cùng provider; priceChange/ref ≈ +2,29885% khớp reported +2,3%, nhưng adjusted close/ref chẩn đoán ≈ -2,88597%. Volume 200 khớp, OHLC value 3.379.568,2 khác Summary 3.520.000 và cơ sở adjusted/unadjusted. Bằng chứng 1B được tái sử dụng, không sửa giá hoặc trộn basis. Field quarantine không được dùng miễn gate stock-day chưa đủ chứng cứ.

C4B cách ly whole stock-day trên candidate theo approval nghiên cứu, không xóa raw hoặc ledger. Replay tính lại toàn bộ indicators/features/Market Regime. **346 thay đổi metric**, tái hiện 1B: **True**; **0 đổi nhãn Regime**. A/D Line UPCOM/ALL giảm một xuyên suốt phần sau 14/04; MA5 chịu ảnh hưởng năm phiên; thay đổi các chỉ báo tại ngày gốc, không phải chỉ một candle cục bộ. Thử nghiệm này không cho phép ghi đè verified history. [bnw_quarantine_comparison.json](bnw_quarantine_comparison.json), [comparative_metric_changes.csv](comparative_metric_changes.csv).

## Comparative candidates và độ nhạy

C0/C1 là baseline tham chiếu được pin read-only; C2 bổ sung ALT; C3 thêm ledger/sidecar; C4A/C4B hai nghiên cứu quarantine; C5 dùng C4B để đánh giá gate/layer. Các artifact dữ liệu mới độc lập, không thay C0/C1. Comparison theo board/date có A/D/unchanged, chín chỉ báo và observed Regime kèm environment/status/denominator note. [comparative_candidate_results.csv](comparative_candidate_results.csv).

Financial sensitivity có từng phiên/sàn, breadth identification interval, crossing zero và các mốc neutral/Q quan sát; A/D Ratio có conditional direction bounds, upper có thể vô hạn/undefined khi D=0. Các chỉ báo lợi suất/giá trị/chuỗi khác chưa có finite bounds đủ chứng cứ → INDETERMINATE. Bounds có giả định mọi unresolved eligible và return hữu hạn; tuyệt đối không đưa bounds vào indicator engine như dữ liệu. [financial_sensitivity_analysis.csv](financial_sensitivity_analysis.csv).

Đã chạy 20 missingness experiments trên 20 phiên lịch sử, 1.600 so sánh board/session: random hai seed, tập trung low value, extreme absolute return và sector ICB. Chỉ loại hàng thực, không tạo return/value. Có **101 thay đổi nhãn nghiên cứu**; không coi random đại diện missingness thực hoặc observed pseudo-baseline là ground truth toàn thị trường. Chưa chọn ngưỡng mới vì thiếu PIT eligible corpus và mục tiêu stability được duyệt. [coverage_threshold_analysis.md](coverage_threshold_analysis.md), [threshold_missingness_trials.csv](threshold_missingness_trials.csv), [threshold_sensitivity_summary.csv](threshold_sensitivity_summary.csv).

## Kiểm thử, bảo toàn và giới hạn vận hành

**134/134 kiểm thử PASS**, mọi ID trong 100 bài baseline được kiểm tra còn hiện diện. Module mới có 29 bài; các bài bổ sung khác đến từ thay đổi hạ tầng đang đồng thời diễn ra. [tests.json](tests.json), [tests.txt](tests.txt). Không dùng unit tests để kết luận production PASS.

Preservation/replay: **PASS**. Manifest C0/C1 và mọi candidate, raw run cũ/mới, root inputs, full availability/quarantine replay và full indicator/Regime recompute được đối chiếu. Financial engines/config không đổi; active không đổi. [preservation_and_replay.json](preservation_and_replay.json).

Source mới của 1C: `src/eod_sync/scoped_quality.py`, `src/eod_sync/bounded_fallback.py`, `scripts/build_eod_phase1c.py`, `scripts/analyze_eod_phase1c.py`, `tests/test_scoped_quality.py`; thêm báo cáo và finalize script trong thư mục này. `src/eod_sync/core.py` đã được chạm để bổ sung tương thích path trong khi hạ tầng được sửa đồng thời; bản shared file sau đó được mở rộng bởi luồng hạ tầng. Các thay đổi hiện hữu đồng thời được ghi riêng trong JSON preservation (không tự gán là do 1C, không revert). Rà diff cho thấy phần pipeline hiện có thêm ledger/serialization; 1C không gọi đường production validate/publish đó. Regression đã chạy trên shared working tree hiện tại.

Candidate/raw ở ignored data/, không upload cloud; không mở rộng Net Breadth Realtime, không sửa VN-Index collector, không tạo mô hình tài chính mới, không kích hoạt Windows task hoặc cloud production. Recovery metadata/raw không được thay thế bằng giá suy đoán. Thay đổi hạ tầng khác không được coi là nghiệm thu production trong báo cáo này.

## Acceptance và quyết định tiếp theo

| Tiêu chí | Kết quả |
|---|---|
| AC-CQ01 | PASS |
| AC-CQ02 | PASS |
| AC-CQ03 | PASS |
| AC-CQ04 | PASS |
| AC-CQ05 | PASS |
| AC-CQ06 | PASS |
| AC-CQ07 | PASS |
| AC-CQ08 | PASS |
| AC-CQ09 | PASS |
| AC-CQ10 | DEFERRED |
| AC-CQ11 | PASS |
| AC-CQ12 | PASS |
| AC-CQ13 | PASS |
| AC-CQ14 | PASS |
| AC-CQ15 | PASS |

AC-CQ10 chỉ DEFERRED phần đề xuất threshold số, không phải bỏ qua nghiên cứu: finite method/experiments đã chạy và cho thấy chưa đủ cơ sở chọn ngưỡng. Không thay threshold hiện tại.

1. VERIFIED mới: chưa có scope nào đủ điều kiện. Duy trì legacy active 17/11.
2. PROVISIONAL: bảy chỉ báo đơn phiên ở HOSE/HNX/UPCOM/ALL, chỉ trên observed subset có sidecar và disclosure; hiện chỉ stage research.
3. BLOCKED: Market Regime, MA5 và cumulative A/D các phiên mục tiêu; mọi kết quả có lỗi raw/field chưa cách ly đúng hoặc thiếu dependency.
4. Có thể trình bày bảy chỉ báo trên trong chế độ Provisional rõ ràng, không gọi là dữ liệu hoàn chỉnh hoặc Verified. Chưa tự bật dashboard mode mới.
5. BNW whole-day làm thay đổi lịch sử như 346 metric và cumulative origin; numeric label stability trong mẫu không phải miễn trừ gate.
6. Còn cần xem xét activation Provisional consumer/UI, áp quarantine/revision production và scoped publication production. Policy classification/sidecar nghiên cứu đã phê duyệt không xin lại; threshold mới chưa có cơ sở đề xuất.
7. Giai đoạn 2 có thể tiếp tục ngay trong test: Session Ledger, missing middle sessions, bounded backfill, calendar, trigger/cutoff, path normalization, Storage Adapter. Không cần chờ SSI sửa mọi nguồn; không đồng nghĩa được upload SSI hoặc bật scheduler/cloud production.

[publication_policy_proposal.md](publication_policy_proposal.md), [acceptance_results.json](acceptance_results.json).
