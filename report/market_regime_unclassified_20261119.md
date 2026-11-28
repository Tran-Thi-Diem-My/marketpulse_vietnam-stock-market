# Kiểm tra UNCLASSIFIED — 19/11/2026

Đây là ảnh chụp **trước khi cập nhật benchmark vào pipeline**. Kết quả xử lý mới, phiên bản được công bố và đánh giá bốn ưu tiên nằm trong [báo cáo tiếp theo](market_regime_review_20261119.md). Các số liệu bên dưới được giữ nguyên để truy vết.

Nguồn xác nhận: `data/processed/market_regimes_daily.csv`, `market_regime_features.csv`, `market_indicators_daily.csv`, `market_index_returns.csv`; quy tắc trong `configs/market_regime.json`. Có 250 phiên từ 14/11/2025 đến 17/11/2026 × bốn phạm vi = 1.000 bản ghi phạm vi–phiên.

Đã chạy lại `classify_one` cho cả 1.000 bản ghi: nhãn và lý do khớp 100%. SHA256 trước/sau xác nhận không thay đổi CSV nguồn, bộ phân loại hoặc cấu hình. Các phép bổ sung benchmark bên dưới là chẩn đoán trong bộ nhớ, không công bố hoặc ghi đè nhãn.

## 1. Đầu vào tám chỉ báo

Trong **459 bản ghi UNCLASSIFIED**, **449 đủ tám chỉ báo hữu hạn**; 10 thiếu `net_breadth_ma5` ở giai đoạn khởi tạo. Các cột còn lại không thiếu và không có Infinity trong nhóm này. 449 bản ghi đó cũng đủ Return Dispersion, chỉ báo thứ chín đang được hệ thống dùng.

Tám cột kiểm tra: Net Breadth, MA5 của Net Breadth, A/D Ratio, Cumulative A/D Line, Median Return, EW Return, Average Absolute Return, Up/Down Trading Value Ratio. Bộ phân loại còn cần benchmark, Return Dispersion và ngưỡng/MA20 từ lịch sử. Do đó đủ tám chỉ báo chưa đồng nghĩa đánh giá được mọi quy tắc.

Hai bản ghi chất lượng thấp: HNX 23/06/2026 coverage 94,7368%; UPCOM 02/07/2026 coverage 88,2184%, dưới ngưỡng 95%. Đây là coverage return trong các bản ghi quan sát. Ngưỡng lịch sử cũng có thể thiếu do không đủ 20 phiên trước đạt chất lượng.

## 2. Benchmark ALL

**Cả 250 phiên ALL thiếu `index_return_pct` trong đầu vào Regime đã lưu**; ba phạm vi sàn có đủ return chỉ số. Thay đổi trước đây mới ghép VN-Index vào biểu đồ Dashboard, chưa đưa nó vào bảng features/phân loại ALL.

Narrow Rally có ưu tiên cao nhất. Khi không đánh giá được quy tắc này, bộ phân loại không tự bỏ qua để lấy một trạng thái ưu tiên thấp hơn. ALL có 65 bản ghi `EARLIER_RULE_NOT_EVALUABLE` và 164 bản ghi `INSUFFICIENT_FEATURES_OR_HISTORY`.

Thử thêm đúng return VN-Index cùng ngày cho ALL, giữ nguyên chỉ báo ba sàn và tất cả quy tắc: **149/250 nhãn thay đổi**, số UNCLASSIFIED giảm từ **229 còn 80**. Chưa công bố các nhãn chẩn đoán này.

## 3. Dữ liệu hợp lệ nhưng không khớp quy tắc

**175 bản ghi đủ tám chỉ báo có lý do `NO_RULE_MATCH`**: HOSE 52, HNX 73, UPCOM 50. Năm trạng thái hiện tại không bao phủ mọi tổ hợp chỉ báo; không được tự ép một nhãn vào các trường hợp này.

| Phạm vi | UNCLASSIFIED | Không khớp quy tắc | Thiếu feature/lịch sử | Quy tắc ưu tiên chưa đánh giá được | Chất lượng thấp |
|---|---:|---:|---:|---:|---:|
| ALL | 229 | 0 | 164 | 65 | 0 |
| HOSE | 62 | 52 | 10 | 0 | 0 |
| HNX | 98 | 73 | 24 | 0 | 1 |
| UPCOM | 70 | 50 | 19 | 0 | 1 |
| Tổng | 459 | 175 | 217 | 65 | 2 |

## Phiên xác nhận mới nhất: 17/11/2026

| Phạm vi | Nhãn đang lưu | Giải thích |
|---|---|---|
| HOSE | UNCLASSIFIED | NO_RULE_MATCH. Net Breadth −25,3298% chưa thấp hơn Q25 −27,0141%, nên chưa đạt Broad Sell-off; các quy tắc khác không khớp. |
| HNX | UNCLASSIFIED | NO_RULE_MATCH. Median Return = 0 chưa đáp ứng điều kiện âm của Broad Sell-off; Liquidity Ratio 0,8357 chưa dưới 0,8 nên không đạt Quiet. |
| UPCOM | NARROW_RALLY | Index +0,29% trong khi breadth −2,0619%; quy tắc đầu khớp. |
| ALL | UNCLASSIFIED | Quiet đã MATCH, nhưng Narrow Rally NOT_EVALUABLE vì thiếu return chỉ số; thứ tự ưu tiên chặn chọn Quiet. |

Chẩn đoán ALL với VN-Index −0,59% ngày 17/11 ra **QUIET**: AAR 2,0985 < Q25 2,1837; Dispersion 3,7106 < Q25 3,9247; Liquidity Ratio 0,7896 < 0,8. Vẫn có hai tín hiệu xác nhận trái chiều: breadth và EW không trung tính. Đây là kết quả theo điều kiện chính hiện có, không phải kết luận mọi chiều thị trường đều yên ắng.

## Ô trạng thái và bằng chứng

Theo yêu cầu trước, ô “Trạng thái thị trường” lấy bản ghi mới nhất đã xác nhận của chính phạm vi đang chọn, độc lập ngày biểu đồ và nguồn preview; ghi rõ ngày/phạm vi và lý do UNCLASSIFIED. Không lùi về ngày cũ chỉ để tìm một nhãn khác UNCLASSIFIED. Timeline lịch sử vẫn theo ngày đang xem. Nhãn nguồn không thay đổi, nên ALL vẫn UNCLASSIFIED ngày 17/11 cho đến khi đồng bộ benchmark vào quy trình phân loại.

Đã chạy 24 kiểm thử Python cho adapter/preview, 24 kiểm thử Node, TypeScript và build. Tái lập kiểm tra dữ liệu bằng:

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/audit_market_regime.py
```

- [Tổng hợp JSON và hash nguồn](market_regime_audit_20261119/summary.json).
- [Từng bản ghi UNCLASSIFIED và các đầu vào thiếu](market_regime_audit_20261119/unclassified_sessions.csv).
- [Đầu vào và năm kết quả quy tắc của phiên mới nhất](market_regime_audit_20261119/latest_confirmed_states.csv).
- [Chẩn đoán ALL dùng VN-Index — chưa công bố](market_regime_audit_20261119/all_vnindex_diagnostic.csv).
