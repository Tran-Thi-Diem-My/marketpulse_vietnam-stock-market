# Rà soát Market Regime theo bốn ưu tiên — 19/11/2026

Đã thực hiện trên 250 phiên xác nhận 14/11/2025–17/11/2026, bốn phạm vi, tổng 1.000 bản ghi phạm vi–phiên. Chỉ thay ánh xạ benchmark ALL vào đầu vào phân loại; **không đổi tám chỉ báo, Return Dispersion, ngưỡng hoặc thứ tự năm quy tắc**. Đây vẫn là hệ thống mô tả theo quy tắc thử nghiệm, chưa phải mô hình dự báo đã được kiểm định.

## 1. Benchmark ALL — đã cập nhật pipeline và công bố phiên bản dẫn xuất

`prepare_regime_features` hiện lấy VNINDEX Return từ dòng **HOSE đúng cùng phiên**, gán cho ALL làm **tham chiếu HOSE, không phải chỉ số tổng hợp ba sàn**. Chỉ báo ALL giữ nguyên HOSE+HNX+UPCOM. Provenance được lưu trong features: `benchmark_board`, `benchmark_scope`, `indicator_scope`. Không forward-fill benchmark; dòng ALL mâu thuẫn hoặc nguồn HOSE mang mã chỉ số khác bị từ chối.

Ánh xạ này dùng chung cho job EOD tăng dần, rebuild lịch sử và bộ tạo Regime. 750 bản ghi chỉ số sàn gốc được giữ nguyên; thêm 250 ánh xạ tham chiếu trong features, không tạo 250 quan sát chỉ số mới. Phần tính toán được kiểm thử với đầu vào trùng/mâu thuẫn, thiếu ngày và không sửa bảng chỉ báo truyền vào.

Kết quả chỉ **149 nhãn ALL thay đổi**; 750 bản ghi HOSE/HNX/UPCOM giữ nguyên toàn bộ features chung và kết quả phân loại. UNCLASSIFIED toàn bộ giảm **459 → 310**; ALL giảm **229 → 80**. Việc giảm là hệ quả sửa đầu vào benchmark, không phải mục tiêu tối ưu ngưỡng.

Phiên bản được công bố bằng con trỏ nguyên tử `data/eod_sync/active.json`, trỏ đến `data/eod_sync/releases/all_vnindex_confirmed_ea470857f4`. Bản gốc `data/processed` và giá/return/chỉ báo lịch sử được giữ nguyên; manifest lưu hash đầu vào/đầu ra và cấu hình. Có `previous_active.json` để truy vết. Bản xem trước được dựng lại riêng tại `data/eod_sync/candidates/all_vnindex_preview_47ff312598`, vẫn PARTIAL. Chưa công bố giá 18–19/11.

Trạng thái xác nhận mới nhất ngày **17/11**: ALL **QUIET**, HOSE và HNX **UNCLASSIFIED/NO_RULE_MATCH**, UPCOM **NARROW_RALLY**. ALL Quiet đi kèm hai tín hiệu xác nhận trái chiều (breadth và EW Return không trung tính); Dashboard hiển thị rõ cảnh báo này.

## 2. Rà soát 175 NO_RULE_MATCH — chưa có cơ sở sửa ngưỡng/ưu tiên

Đây là 175 bản ghi gốc của ba sàn, được theo dõi riêng; không trộn với các phiên ALL mới đánh giá được sau sửa benchmark. Cả 175 vẫn NO_RULE_MATCH sau cập nhật. Có 170 đủ mọi đầu vào chính; 5 còn thiếu ngưỡng lịch sử, nhưng các quy tắc đều đã bị loại bởi điều kiện khác theo logic ba giá trị.

- **159/175 có Median Return = 0**; 15 có Median âm, 1 có Median dương.
- **83/175** thuộc tổ hợp breadth âm ngoài vùng trung tính, Median = 0, EW âm. Đây là lực giảm chưa đáp ứng điều kiện “Median âm” của Broad Sell-off, không tự động là lỗi dữ liệu.
- Chỉ **1/175** có return chỉ số dương; 174 không đạt điều kiện cần của Narrow Rally.
- Trong 175 trường hợp, 112 không vượt điều kiện breadth dưới Q25; 160 không có Median âm; 69 không có EW âm; 137 không đạt điều kiện thanh khoản thấp của Quiet. Các nhóm chồng lấn, không cộng các số này thành tổng.
- Tỷ lệ mã đứng giá có Q25/median/Q75 khoảng **18,23% / 26,91% / 30,49%**. Median Return bằng 0 không có nghĩa đa số mã đều đứng giá, cũng chưa chứng minh giá bị thiếu.

**Quyết định:** giữ nguyên ngưỡng và điều kiện. Không đổi `Median < 0` thành `Median <= 0` chỉ để lấp các trường hợp này; làm vậy đổi ý nghĩa “giảm diện rộng”. Không thay thứ tự ưu tiên để xử lý NO_RULE_MATCH: khi không quy tắc nào khớp, đổi thứ tự không tạo ra một quy tắc khớp.

Có **98 bản ghi** trong mẫu sau cập nhật khớp nhiều điều kiện chính; thứ tự hiện tại vẫn xử lý chúng nhất quán. Cần bộ nhãn tham chiếu độc lập hoặc lịch sử ngoài mẫu trước khi quyết định ưu tiên khác tốt hơn. Các tổ hợp biến động vừa phải có thể hợp lệ mà không thuộc năm loại đang định nghĩa; giữ NO_RULE_MATCH là phù hợp hơn ép nhãn.

## 3. Lịch sử, MA20 và phân vị — tính toán đúng, thiếu mẫu có lý do

Đã kiểm tra độc lập **7.000 giá trị**: Q25/Q75 của breadth, dispersion, AAR và MA20 thanh khoản, trên tất cả 1.000 bản ghi. Các phép tính dùng các quan sát trước phiên hiện tại, không dùng phiên hiện tại để thiết lập ngưỡng. Liquidity Ratio chia cho MA20 trước đó, chỉ khi mẫu số dương.

- MA5 thiếu **16 bản ghi**: bốn phiên đầu của bốn phạm vi. Không tự điền.
- MA20 thanh khoản thiếu **80 bản ghi**: 20 phiên đầu của bốn phạm vi.
- Mỗi cột Q25/Q75 thiếu **120 bản ghi**: 80 khởi tạo và 40 do hai phiên return coverage dưới 95% làm 20 cửa sổ phía sau của mỗi sàn không đủ 20 phiên hợp lệ.
- Hai phiên chất lượng thấp đã biết: HNX 23/06/2026 và UPCOM 02/07/2026. Không kéo cửa sổ xa hơn hoặc lấy dữ liệu tương lai để bù cho thiếu mẫu.
- Kiểm tra tính lại theo **7 mốc cắt lịch sử** (đầu mẫu, biên khởi tạo, giữa và cuối mẫu) khớp toàn bộ prefix tương ứng. Không phát hiện look-ahead hoặc lệch ngày.

Giữ cấu hình: cửa sổ/min-history 20, Q25/Q75 = 0,25/0,75, coverage tối thiểu 95%, liquidity ratio thấp 0,8. Không sửa ngưỡng nhằm giảm UNCLASSIFIED.

## 4. Phân phối, độ ổn định và ý nghĩa tài chính

Phân phối sau cập nhật; mỗi dòng là 250 bản ghi phạm vi–phiên:

| Phạm vi | Narrow Rally | Broad Rally | Broad Sell-off | Choppy | Quiet | Unclassified |
|---|---:|---:|---:|---:|---:|---:|
| ALL | 40,8% | 8,4% | 12,4% | 3,2% | 3,2% | 32,0% |
| HOSE | 33,6% | 16,0% | 22,4% | 0,8% | 2,4% | 24,8% |
| HNX | 42,4% | 4,0% | 6,8% | 2,4% | 5,2% | 39,2% |
| UPCOM | 59,6% | 4,0% | 1,2% | 4,8% | 2,4% | 28,0% |

Trên 1.000 bản ghi, năm trạng thái chiếm **69,0%**, UNCLASSIFIED **31,0%**. Không cân bằng tỷ lệ năm trạng thái bằng việc điều chỉnh ngưỡng.

### Độ nhạy và thay đổi qua thời gian

Đã thử chỉ trong chẩn đoán: breadth trung tính 4/6 thay vì 5; liquidity 0,75/0,85 thay vì 0,8; EW trung tính 0,08/0,12 thay vì 0,1; cửa sổ phân vị 15/30 thay vì 20; phân vị 20/80 và 30/70 thay vì 25/75. Đồng thuận nhãn với cấu hình hiện tại **97,4–99,9%** trên mẫu đang có. Tất cả các cấu hình thử đều không được công bố.

Đây là độ nhạy cục bộ trong mẫu, không phải chứng minh ổn định ngoài mẫu. ALL đổi trạng thái **176/249 cặp phiên liền nhau**, độ dài chuỗi trung vị **1 phiên**, tối đa 5 phiên. Con số trước cập nhật là 38 lần đổi nhưng phần lớn do ALL bị kẹt UNCLASSIFIED, không phải bằng chứng bản cũ ổn định hơn. Ba sàn khác giữ nguyên số lần đổi trạng thái.

### Đánh giá từng trạng thái

- **Broad Rally:** dấu breadth/Median/EW đồng thuận tăng và breadth vượt Q75. Phù hợp mô tả tăng diện rộng; tín hiệu xu hướng năm phiên có thể chưa xác nhận tại điểm đảo chiều.
- **Broad Sell-off:** dấu breadth/Median/EW đồng thuận giảm và breadth dưới Q25. Điều kiện Median âm giải thích vì sao nhiều phiên Median = 0 không được gán loại này.
- **Narrow Rally:** chỉ số tham chiếu tăng với breadth yếu hoặc Median không dương. Với ALL, sự phân kỳ giữa chỉ số HOSE và cổ phiếu ba sàn chỉ là đối chiếu hai phạm vi; không suy ra chắc chắn dòng tiền tập trung vốn hóa lớn hay nguyên nhân biến động. Trong 441 nhãn, 259 có ít nhất một xác nhận trái chiều, nhiều tín hiệu là xu hướng/ngưỡng phụ.
- **Choppy:** dispersion cao cùng breadth gần trung tính hoặc xung đột hướng. Điều kiện đảo chiều liên tiếp là xác nhận bổ sung, không tự động chứng minh một xu hướng bền vững.
- **Quiet:** AAR và dispersion thấp tương đối, liquidity dưới 0,8 MA20. Hướng giá trung tính hiện là xác nhận phụ, không phải điều kiện chính. **32/33 nhãn Quiet có tín hiệu hướng trái chiều**; vì vậy không được diễn giải Quiet là “thị trường chắc chắn đi ngang”. Dashboard bổ sung lời giải thích và cảnh báo, không sửa quy tắc để che vấn đề ngữ nghĩa.

Số tín hiệu xác nhận/đối nghịch không phải xác suất đúng. Không có nhãn chuyên gia độc lập hoặc kiểm định dự báo ngoài mẫu trong lần rà soát này. Chưa đủ bằng chứng để nới điều kiện, thêm hysteresis hay thay ưu tiên. Hướng đánh giá tiếp theo là lịch sử dài hơn, chia tập theo thời gian và kiểm tra nhãn tham chiếu; không chọn cấu hình theo tỷ lệ phân loại cao nhất.

## Bằng chứng và tái lập

- [Tổng hợp bốn ưu tiên](market_regime_review_20261119/summary.json).
- [175 trường hợp gốc](market_regime_review_20261119/original_175_no_rule_match.csv), [tổ hợp chỉ báo](market_regime_review_20261119/no_match_indicator_combinations.csv), [chi tiết chất lượng quy tắc](market_regime_review_20261119/rule_quality_details.json).
- [Cửa sổ lịch sử thiếu](market_regime_review_20261119/missing_history_windows.csv), [kiểm tra lịch sử sau công bố](market_regime_review_20261119/published_validation.json).
- [Phân phối trước/sau](market_regime_review_20261119/distribution_before_after.csv), [so sánh từng phiên](market_regime_review_20261119/session_comparison.csv), [độ nhạy](market_regime_review_20261119/sensitivity_diagnostics.csv), [tín hiệu trái chiều](market_regime_review_20261119/contradictory_confirmations.csv).
- [Kiểm thử Python](market_regime_review_20261119/python_tests.json): **82/82 đạt**; **24/24 Node** đạt, TypeScript và production build đạt. **5 tình huống Edge đạt** (bốn bài hồi quy và bài ALL được chạy lại sau khi sửa bộ chọn nhãn trùng tên). [Ảnh thẻ ALL Quiet](../Dashboard/test-results/all-regime-vnindex-reference.png).
- [Hash kiểm tra sau công bố](market_regime_review_20261119/publication_integrity.json): tệp gốc không đổi, bản dẫn xuất đúng manifest, cấu hình ngưỡng không đổi.

```powershell
# Tạo phiên bản dẫn xuất và báo cáo; chưa đổi active pointer
.\.venv\Scripts\python.exe -X utf8 scripts/review_market_regimes.py
# Xác minh một staging cụ thể trước commit
.\.venv\Scripts\python.exe -X utf8 scripts/validate_market_regimes.py --data-dir <stage>/processed --report report/market_regime_review_20261119/historical_validation.json
# Chỉ công bố staging đã xác minh, dưới khóa đồng bộ chung
.\.venv\Scripts\python.exe -X utf8 scripts/review_market_regimes.py --publish <stage>
```

Việc sửa benchmark không giải quyết các phản hồi giá rỗng 18–19/11, nến BNW lịch sử sai từ SSI hay giới hạn universe lịch sử. Trạng thái đồng bộ EOD vẫn PARTIAL và phiên giá xác nhận vẫn 17/11. Các báo cáo kiểm tra cũ là ảnh chụp trước thay đổi; không ghi đè chúng để khớp nhãn mới.
