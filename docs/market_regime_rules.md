# Tầng 2 — Market Regime Classification

Triển khai bộ quy tắc trong tài liệu người dùng `Idea final GPM1 (1).docx` (16/11/2026). Các quy tắc là thiết kế của dự án được tham khảo từ nghiên cứu; các nhãn/ngưỡng không được coi là mô hình dự báo đã kiểm định học thuật.

Tầng 1 và phương pháp nguồn biến động giá `current_reference_fallback` được giữ nguyên. Tầng 2 bổ sung đặc trưng và nhãn. Tầng 3 sử dụng kết quả để trực quan hóa và giải thích.

## Mã nguồn và cấu hình

- `src/market_regime_classifier.py`: tính đặc trưng, phân vị lịch sử và phân loại; không phụ thuộc mạng.
- `configs/market_regime.json`: ngưỡng và cửa sổ thử nghiệm có thể hiệu chỉnh.
- `scripts/collect_regime_indices.py`: lấy thay đổi chỉ số đại diện từ SSI, lưu snapshot phản hồi gốc và chỉ số dùng cho từng sàn.
- `scripts/build_market_regimes.py`: chạy pipeline Tầng 2 từ CSV Tầng 1.
- `scripts/validate_market_regimes.py`: kiểm tra chất lượng, thứ tự ưu tiên, đặc trưng và không sử dụng dữ liệu tương lai.

Các giá trị cụ thể chưa được tài liệu nguồn chốt được triển khai thành **mặc định thử nghiệm**, không phải ngưỡng đã được hiệu chỉnh:

| Tham số | Mặc định | Vai trò |
| --- | ---: | --- |
| history_window / min_history | 20 / 20 | Phân vị trên 20 phiên hợp lệ trước phiên hiện tại, theo từng sàn |
| low_quantile / high_quantile | 0,25 / 0,75 | P25 / P75, lấy đúng từ cấu hình |
| min_coverage_pct | 95% | Chất lượng của tập mã–phiên quan sát |
| min_valid_stocks | 2 | Không diễn giải một mã thành độ rộng thị trường |
| neutral_breadth_pct | 5 điểm % | Gần trung tính nếu abs(NB) ≤ 5; độ rộng yếu trong Narrow Rally nếu NB ≤ 5 |
| neutral_ew_return_pct | 0,1 điểm % | EW gần 0 và bỏ qua dấu quá nhỏ khi kiểm tra xung đột |
| neutral_median_return_pct | 0,1 điểm % | Median gần 0 và bỏ qua dấu quá nhỏ khi kiểm tra xung đột |
| low_liquidity_ratio | 0,8 | Thanh khoản thấp; điều kiện strict `<` |
| min_sign_changes_5 | 2 | Có ít nhất 2 lần đổi dấu giữa 5 quan sát liên tiếp |

Tên các cột `*_q25`/`*_q75` giữ để dễ nhận biết vai trò low/high; nếu đổi quantile trong cấu hình thì giá trị thực tế đi theo cấu hình lưu ở metadata.

## Đặc trưng bổ sung và lịch sử

- `index_return_pct`: tỷ lệ thay đổi chỉ số SSI. HOSE dùng VNINDEX, HNX dùng HNXINDEX, UPCOM dùng UPCOMINDEX; định danh được kiểm tra bằng [indexList](https://developers.ssi.com.vn/en/docs/api-reference/data-indexList). Bộ thu thập dùng tham số `index` của [securitiesSummary](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary).
- `total_trading_value`: tổng totalMatchValue của tất cả mã quan sát trên sàn, **kể cả mã thiếu tỷ lệ thay đổi giá**; không cộng giao dịch thỏa thuận. Có một giá trị thiếu/âm/không hữu hạn thì tổng phiên đó để thiếu.
- `liquidity_ratio_20 = total_trading_value_t / mean(total_trading_value_(t−20)...total_trading_value_(t−1))`. Mẫu số không chứa phiên hiện tại. Chỉ có tỷ lệ khi đủ 20 quan sát liên tiếp hợp lệ và trung bình dương. Đây là lựa chọn cụ thể để giải nghĩa MA20 trong tài liệu.
- `ad_line_change_5 = ad_line_t − ad_line_(t−5)`.
- `breadth_sign_changes_5`: đếm đổi dấu strict giữa 4 cặp liền kề của 5 phiên; dấu 0 không được tính là đảo dấu và không nối qua số 0 để suy ra đảo chiều.
- `index_ew_gap_pct = index_return_pct − ew_return_pct`.
- Phân vị dùng các phiên trước đó (`shift(1)` trước rolling), riêng từng board. Phiên coverage thấp không dùng để đặt ngưỡng; phải đủ min_history quan sát hợp lệ trong history_window. Không sử dụng phân vị toàn bộ 32 phiên để gán nhãn ngược về quá khứ.

Theo lựa chọn benchmark đã xác nhận, ALL dùng **VNINDEX Return cùng phiên từ HOSE làm tham chiếu** trong pipeline tạo features và phân loại. Đây **không phải chỉ số tổng hợp HOSE + HNX + UPCOM**. Các chỉ báo ALL và totalMatchValue vẫn gộp ba sàn. Nguồn được ghi bằng `benchmark_board=HOSE`, `benchmark_scope=HOSE_REFERENCE_NOT_THREE_BOARD_INDEX`, `indicator_scope=HOSE+HNX+UPCOM`. Không điền benchmark thiếu từ phiên trước, không chấp nhận dòng ALL mâu thuẫn với VNINDEX cùng ngày. Ngưỡng, điều kiện và thứ tự ưu tiên năm quy tắc giữ nguyên. Xem [đánh giá bốn ưu tiên trên lịch sử](../report/market_regime_review_20261119.md).

## Điều kiện chính và thứ tự ưu tiên

Thứ tự trong tài liệu được giữ: chất lượng → Narrow Rally → Broad Rally → Broad Sell-off → Choppy → Quiet → Unclassified.

| Nhãn mã | Điều kiện chính |
| --- | --- |
| NARROW_RALLY | Index > 0 AND (NB ≤ ngưỡng yếu/trung tính OR Median ≤ 0) |
| BROAD_RALLY | NB > P75 lịch sử AND NB > 0 AND Median > 0 AND EW > 0 |
| BROAD_SELL_OFF | NB < P25 lịch sử AND NB < 0 AND Median < 0 AND EW < 0 |
| CHOPPY | Dispersion > P75 lịch sử AND (abs(NB) ≤ ngưỡng trung tính OR các biến hướng mâu thuẫn) |
| QUIET | AAR < P25 lịch sử AND Dispersion < P25 lịch sử AND liquidity_ratio_20 < 0,8 |

Các dấu bằng không vượt ngưỡng phân vị/thanh khoản strict. Quy tắc tăng/giảm lan rộng còn yêu cầu dấu thực sự, tránh gán hướng chỉ dựa trên thứ hạng phân vị. Dispersion/AAR không phải điều kiện bắt buộc của Broad Rally hay Broad Sell-off.

"Các biến hướng mâu thuẫn" được triển khai là có ít nhất một dấu dương và một dấu âm giữa NB/Median/EW sau khi bỏ qua vùng gần 0 theo cấu hình. Với Quiet, NB/EW/Median gần 0 là **tín hiệu xác nhận**, theo bảng 4.2 của tài liệu, không được biến thành điều kiện bắt buộc bổ sung. Nếu Quiet thỏa điều kiện chính nhưng biến hướng không trung tính, kết quả ghi tín hiệu mâu thuẫn để người đọc thấy rõ.

Mỗi quy tắc có ba trạng thái `MATCH`, `NO_MATCH`, `NOT_EVALUABLE`. Nếu một quy tắc ưu tiên trước chưa đánh giá được, không tự cho nó là sai để chọn nhãn ưu tiên sau; kết quả là UNCLASSIFIED cùng lý do. Ví dụ thiếu chỉ số khi NB yếu làm Narrow chưa đánh giá được, kể cả Choppy đang khớp. Trường hợp NB dương mạnh và Median dương có thể loại Narrow bằng chính điều kiện độ rộng, nên thiếu chỉ số không chặn Broad Rally một cách không cần thiết.

Điều kiện chất lượng yêu cầu coverage hợp lệ trong [95,100], n_valid ≥ 2 và đủ NB/Median/EW hữu hạn. Thiếu chỉ báo khác được xử lý ở từng quy tắc, không giả bằng 0. UNCLASSIFIED là trạng thái kết quả hợp lệ cho phần chưa đủ điều kiện, không phải ép mọi phiên vào một trong năm nhãn.

## Xác nhận và bằng chứng theo thời gian

- Broad Rally/Sell-off: Up/Down Value, A/D Ratio, dấu MA5, thay đổi A/D Line 5 phiên theo cùng hướng.
- Narrow Rally: EW thấp hơn chỉ số, A/D Ratio ≤ 1, MA5 không dương, A/D Line không tăng. Dispersion cao chỉ là bổ trợ.
- Choppy: AAR cao, Median/EW gần 0; số lần đổi dấu xác nhận tính giằng co theo thời gian. `choppy_temporal_confirmed=false` có nghĩa chưa đủ bằng chứng nhiều phiên, không phủ nhận sự phân hóa trong phiên.
- Quiet: NB/EW/Median/MA5 gần 0 xác nhận tính trầm lắng.

File kết quả giữ riêng các tín hiệu hỗ trợ, không hỗ trợ, mâu thuẫn, chưa đủ dữ liệu, và tín hiệu theo thời gian. Thiếu một xác nhận hoặc gặp giá trị trung tính không tự động được gọi là mâu thuẫn. Số lượng xác nhận **không phải xác suất**, không cộng 9 chỉ báo với trọng số bằng nhau.

## Chạy và đầu ra

```powershell
.venv\Scripts\python.exe -X utf8 scripts/collect_regime_indices.py
.venv\Scripts\python.exe -X utf8 scripts/build_market_regimes.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_regimes.py
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```

Có thể đổi file cấu hình bằng `--config`, đổi file chỉ số bằng `--indices` trên script build. Nếu file chỉ số không tồn tại, pipeline vẫn chạy và đánh dấu dữ liệu chỉ số thiếu.

Các file `data/processed/`:

- `market_index_returns.csv`: tỷ lệ chỉ số của 96 sàn–phiên, không tự tổng hợp ALL.
- `market_regime_features.csv`: đặc trưng và ngưỡng lịch sử từng phiên.
- `market_regimes_daily.csv`: 128 dòng kết quả với điều kiện, lý do và tín hiệu giải thích.
- `market_regime_summary.csv`: tổng hợp số phiên theo nhãn/lý do/sàn.
- `market_regime_methodology.json`: cấu hình, thứ tự ưu tiên, chính sách dữ liệu thiếu.
- `market_regime_validation.json`: kết quả kiểm định và các prefix lịch sử được kiểm tra.

Với 32 phiên, 20 phiên đầu chưa đủ lịch sử cho ngưỡng phân vị và MA20. Narrow Rally có thể nhận diện sớm hơn vì không cần phân vị; đây là khác biệt yêu cầu dữ liệu giữa các quy tắc, không phải lỗi warm-up. Kết quả số nhãn ban đầu cần đọc cùng coverage, lịch sử sẵn có và benchmark. Các mặc định cần được kiểm tra độ nhạy/hiệu chỉnh trên giai đoạn dài hơn trước khi diễn giải như chế độ thị trường ổn định.
