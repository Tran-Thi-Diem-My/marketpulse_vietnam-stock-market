# Sáu phiên kiểm chứng Market Regime

Kiểm chứng phép tính và tính nhất quán quy tắc trên cùng nguồn SSI; chưa có nhãn chuyên gia độc lập, không xác nhận trạng thái kinh tế hay năng lực dự báo.

| Nhãn | Phiên | Phạm vi | Phép tính | Quy tắc | Diễn giải |
|---|---|---|---|---|---|
| BROAD_RALLY | 2025-12-16 | ALL | PASS | PASS | Có giới hạn |
| BROAD_SELL_OFF | 2026-02-02 | HOSE | PASS | PASS | Có giới hạn |
| NARROW_RALLY | 2025-12-19 | ALL | PASS | PASS | Có giới hạn |
| CHOPPY | 2026-03-19 | UPCOM | PASS | PASS | Có giới hạn |
| QUIET | 2026-11-17 | ALL | PASS | PASS | Có giới hạn |
| UNCLASSIFIED | 2025-12-12 | UPCOM | PASS | PASS | Có giới hạn |

## Broad Rally — Tăng lan tỏa · ALL · 2025-12-16

Phiên sớm nhất theo ngày/sàn sau khởi tạo; ưu tiên giữ tín hiệu trái chiều nếu có. Narrow dùng ALL; UNCLASSIFIED chọn NO_RULE_MATCH đủ cửa sổ.

Net Breadth 31,9337 vượt ngưỡng theo hướng phân loại 1,3518; Median 0,4200 và EW Return 0,9681 cùng dấu dương.

VN-Index là tham chiếu HOSE; chỉ báo gộp ba sàn. Phân kỳ chưa chứng minh nhóm vốn hóa lớn dẫn dắt hoặc nguyên nhân dòng tiền.

Điều kiện chính và thứ tự ưu tiên:

2. BROAD_RALLY
- AND → TRUE
  - Net Breadth 31.933701657458563 GT 1.3518132061891028 → TRUE
  - Net Breadth 31.933701657458563 GT 0 → TRUE
  - Median Return 0.42 GT 0 → TRUE
  - Equal-Weighted Return 0.9680773480662983 GT 0 → TRUE

Ủng hộ: GTGD nhóm tăng (19860442408000.0 GT 2728079594000.0): TRUE; A/D Ratio (2.389423076923077 GT 1): TRUE

Trái chiều: Net Breadth MA5 (-7.748625986003769 LT 0): TRUE; Thay đổi A/D Line 5 phiên (-397.0 LT 0): TRUE

Chưa ủng hộ: Net Breadth MA5 (-7.748625986003769 GT 0): FALSE; Thay đổi A/D Line 5 phiên (-397.0 GT 0): FALSE

Chưa đánh giá được: Không có

Kết luận: phép tính PASS; quy tắc PASS; diễn giải có giới hạn. Tái tính đúng quy tắc không chứng minh một trạng thái kinh tế độc lập hay khả năng dự báo.

## Broad Sell-off — Giảm lan tỏa · HOSE · 2026-02-02

Phiên sớm nhất theo ngày/sàn sau khởi tạo; ưu tiên giữ tín hiệu trái chiều nếu có. Narrow dùng ALL; UNCLASSIFIED chọn NO_RULE_MATCH đủ cửa sổ.

Net Breadth -20,8995 vượt ngưỡng theo hướng phân loại -15,4299; Median -0,2500 và EW Return -0,1992 cùng dấu âm.

Phân kỳ chỉ số và EW Return là mô tả, chưa chứng minh nguyên nhân dòng tiền.

Điều kiện chính và thứ tự ưu tiên:

3. BROAD_SELL_OFF
- AND → TRUE
  - Net Breadth -20.8994708994709 LT -15.429876636773187 → TRUE
  - Net Breadth -20.8994708994709 LT 0 → TRUE
  - Median Return -0.25 LT 0 → TRUE
  - Equal-Weighted Return -0.19915343915343917 LT 0 → TRUE

Ủng hộ: GTGD nhóm giảm (15295645388000.0 GT 13814093624000.0): TRUE; A/D Ratio (0.6201923076923077 LT 1): TRUE

Trái chiều: Net Breadth MA5 (4.576585170393059 GT 0): TRUE; Thay đổi A/D Line 5 phiên (87.0 GT 0): TRUE

Chưa ủng hộ: Net Breadth MA5 (4.576585170393059 LT 0): FALSE; Thay đổi A/D Line 5 phiên (87.0 LT 0): FALSE

Chưa đánh giá được: Không có

Kết luận: phép tính PASS; quy tắc PASS; diễn giải có giới hạn. Tái tính đúng quy tắc không chứng minh một trạng thái kinh tế độc lập hay khả năng dự báo.

## Narrow Rally — Tăng phân hóa · ALL · 2025-12-19

Phiên sớm nhất theo ngày/sàn sau khởi tạo; ưu tiên giữ tín hiệu trái chiều nếu có. Narrow dùng ALL; UNCLASSIFIED chọn NO_RULE_MATCH đủ cửa sổ.

Benchmark Return 1,6300 dương; nhánh kích hoạt là cả breadth yếu và Median không dương. Net Breadth 4,0323, Median 0,0000, EW Return 0,3051.

VN-Index là tham chiếu HOSE; chỉ báo gộp ba sàn. Phân kỳ chưa chứng minh nhóm vốn hóa lớn dẫn dắt hoặc nguyên nhân dòng tiền.

Điều kiện chính và thứ tự ưu tiên:

1. NARROW_RALLY
- AND → TRUE
  - Benchmark Return 1.63 GT 0 → TRUE
  - OR → TRUE
    - Net Breadth 4.032258064516129 LE 5.0 → TRUE
    - Median Return 0.0 LE 0 → TRUE

Ủng hộ: Benchmark Return (1.63 GT 0.30510080645161286): TRUE; Return Dispersion (4.285818393767308 GT 4.137318767171175): TRUE

Trái chiều: Net Breadth MA5 (2.490165805094386 GT 0): TRUE; Thay đổi A/D Line 5 phiên (118.0 GT 0): TRUE

Chưa ủng hộ: A/D Ratio (1.112994350282486 LE 1): FALSE; Net Breadth MA5 (2.490165805094386 LE 0): FALSE; Thay đổi A/D Line 5 phiên (118.0 LE 0): FALSE

Chưa đánh giá được: Không có

Kết luận: phép tính PASS; quy tắc PASS; diễn giải có giới hạn. Tái tính đúng quy tắc không chứng minh một trạng thái kinh tế độc lập hay khả năng dự báo.

## Choppy — Giằng co, biến động phân hóa · UPCOM · 2026-03-19

Phiên sớm nhất theo ngày/sàn sau khởi tạo; ưu tiên giữ tín hiệu trái chiều nếu có. Narrow dùng ALL; UNCLASSIFIED chọn NO_RULE_MATCH đủ cửa sổ.

Dispersion 6,2272 vượt Q75 6,1843, đồng thời các chỉ báo hướng xung đột. Xác nhận đảo chiều theo thời gian được trình bày riêng.

Phân kỳ chỉ số và EW Return là mô tả, chưa chứng minh nguyên nhân dòng tiền.

Điều kiện chính và thứ tự ưu tiên:

4. CHOPPY
- AND → TRUE
  - Return Dispersion 6.2272249179024435 GT 6.184332968303561 → TRUE
  - OR → TRUE
    - Net Breadth -6.0606060606060606 ABS_LE 5.0 → FALSE
    - Xung đột hướng ngoài ngưỡng trung tính None DIRECTION_CONFLICT None → TRUE

Ủng hộ: Median Return (0.0 ABS_LE 0.1): TRUE

Trái chiều: Average Absolute Return (3.436424242424242 LT 3.453490049820869): TRUE

Chưa ủng hộ: Average Absolute Return (3.436424242424242 GT 3.8533893012843174): FALSE; Equal-Weighted Return (0.864060606060606 ABS_LE 0.1): FALSE; Số lần đảo dấu breadth (1.0 GE 2): FALSE

Chưa đánh giá được: Không có

Kết luận: phép tính PASS; quy tắc PASS; diễn giải có giới hạn. Tái tính đúng quy tắc không chứng minh một trạng thái kinh tế độc lập hay khả năng dự báo.

## Quiet — Biến động tương đối thấp và thanh khoản suy yếu · ALL · 2026-11-17

Phiên Quiet ALL 17/11/2026 đã được yêu cầu kiểm chứng, có tín hiệu hướng trái chiều.

AAR 2,0985 dưới Q25 2,1837, Dispersion 3,7106 dưới Q25 3,9247 và Liquidity Ratio 0,7896 dưới 0.8. Đây là biến động/thanh khoản thấp tương đối, không khẳng định hướng giá trung tính.

VN-Index là tham chiếu HOSE; chỉ báo gộp ba sàn. Phân kỳ chưa chứng minh nhóm vốn hóa lớn dẫn dắt hoặc nguyên nhân dòng tiền.

Điều kiện chính và thứ tự ưu tiên:

5. QUIET
- AND → TRUE
  - Average Absolute Return 2.0984852071005915 LT 2.183732759559018 → TRUE
  - Return Dispersion 3.710573939241729 LT 3.9246818537259385 → TRUE
  - Liquidity Ratio / MA20 trước phiên 0.7896116161956139 LT 0.8 → TRUE

Ủng hộ: Median Return (0.0 ABS_LE 0.1): TRUE

Trái chiều: Net Breadth (-16.09467455621302 ABS_GT 5.0): TRUE; Equal-Weighted Return (-0.20184615384615384 ABS_GT 0.1): TRUE

Chưa ủng hộ: Net Breadth (-16.09467455621302 ABS_LE 5.0): FALSE; Equal-Weighted Return (-0.20184615384615384 ABS_LE 0.1): FALSE; Net Breadth MA5 (-9.845987755895695 ABS_LE 5.0): FALSE

Chưa đánh giá được: Không có

Kết luận: phép tính PASS; quy tắc PASS; diễn giải có giới hạn. Tái tính đúng quy tắc không chứng minh một trạng thái kinh tế độc lập hay khả năng dự báo.

## UNCLASSIFIED — Chưa đủ điều kiện gán nhãn · UPCOM · 2025-12-12

Phiên sớm nhất theo ngày/sàn sau khởi tạo; ưu tiên giữ tín hiệu trái chiều nếu có. Narrow dùng ALL; UNCLASSIFIED chọn NO_RULE_MATCH đủ cửa sổ.

Các điều kiện hiện có không khớp trạng thái nào; không ép gán nhãn.

Phân kỳ chỉ số và EW Return là mô tả, chưa chứng minh nguyên nhân dòng tiền.

Điều kiện chính và thứ tự ưu tiên:

1. NARROW_RALLY
- AND → FALSE
  - Benchmark Return -1.25 GT 0 → FALSE
  - OR → TRUE
    - Net Breadth -21.32701421800948 LE 5.0 → TRUE
    - Median Return 0.0 LE 0 → TRUE
2. BROAD_RALLY
- AND → FALSE
  - Net Breadth -21.32701421800948 GT 12.137208489119617 → FALSE
  - Net Breadth -21.32701421800948 GT 0 → FALSE
  - Median Return 0.0 GT 0 → FALSE
  - Equal-Weighted Return -0.35552132701421807 GT 0 → FALSE
3. BROAD_SELL_OFF
- AND → FALSE
  - Net Breadth -21.32701421800948 LT 0.5801278035333919 → TRUE
  - Net Breadth -21.32701421800948 LT 0 → TRUE
  - Median Return 0.0 LT 0 → FALSE
  - Equal-Weighted Return -0.35552132701421807 LT 0 → TRUE
4. CHOPPY
- AND → FALSE
  - Return Dispersion 6.335663450917294 GT 5.725306633409703 → TRUE
  - OR → FALSE
    - Net Breadth -21.32701421800948 ABS_LE 5.0 → FALSE
    - Xung đột hướng ngoài ngưỡng trung tính None DIRECTION_CONFLICT None → FALSE
5. QUIET
- AND → FALSE
  - Average Absolute Return 4.023436018957345 LT 2.9038362034600977 → FALSE
  - Return Dispersion 6.335663450917294 LT 5.037115905733 → FALSE
  - Liquidity Ratio / MA20 trước phiên 1.3496118117061968 LT 0.8 → FALSE

Ủng hộ: Không có

Trái chiều: Không có

Chưa ủng hộ: Không có

Chưa đánh giá được: Không có

Kết luận: phép tính PASS; quy tắc PASS; diễn giải có giới hạn. Tái tính đúng quy tắc không chứng minh một trạng thái kinh tế độc lập hay khả năng dự báo.
