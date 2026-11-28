# Nghiệm thu Market Regime Explainability & Validation — 19/11/2026

Đã triển khai giải thích theo dữ liệu từng phiên và bộ sáu trường hợp thực tế. **Không đổi năm trạng thái, ngưỡng, thứ tự ưu tiên, chỉ báo hoặc nhãn đã công bố.** Phần bổ sung giải thích/truy vết không phải mô hình Machine Learning.

## Kết quả chức năng

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| P0 — Điều kiện thực sự kích hoạt | Đạt | Điều kiện chính dùng chung `primary_rule_evidence` với bộ phân loại, có AND/OR, giá trị/ngưỡng, TRUE/FALSE/NOT_EVALUABLE; dùng cấu hình đóng băng của bản công bố. |
| P0 — Sáu phiên thực tế | Đạt về phép tính/quy tắc | 138 kiểm tra số học độc lập, sáu nhãn tính lại khớp và 1.000 bản ghi lịch sử đối chiếu đúng. |
| P1 — Dashboard động | Đã tích hợp | Tab “Giải thích & Kiểm chứng”, chọn đúng phạm vi/ngày; câu giải thích ngắn ở Tổng quan; biểu đồ, sao chép khung và tải JSON. |
| P1 — Thống kê trái chiều | Đã tích hợp | Tỷ lệ từng trạng thái trên dữ liệu xác nhận; không dùng làm xác suất đúng. |
| P2 — Nhãn chuyên gia/ngoài mẫu | Chưa có | API và UI ghi rõ NOT_AVAILABLE/chưa xác nhận kinh tế độc lập. Không tạo nhãn giả để báo PASS. |

## Sáu phiên được chọn từ CSV xác nhận

| Trường hợp | Phạm vi | Ngày | Phép tính | Quy tắc | Diễn giải tài chính |
|---|---|---|---|---|---|
| Broad Rally | ALL | 16/12/2025 | PASS | PASS | Phù hợp điều kiện tăng lan tỏa; giữ xác nhận trái chiều |
| Broad Sell-off | HOSE | 02/02/2026 | PASS | PASS | Phù hợp điều kiện giảm lan tỏa; không bỏ tín hiệu thời gian đối nghịch |
| Narrow Rally | ALL | 19/12/2025 | PASS | PASS | Phân kỳ tham chiếu HOSE/ba sàn; không suy nguyên nhân vốn hóa lớn |
| Choppy | UPCOM | 19/03/2026 | PASS | PASS | Dispersion và điều kiện hướng được kiểm tra riêng |
| Quiet | ALL | 17/11/2026 | PASS | PASS | Biến động/thanh khoản thấp; hướng giảm, hai tín hiệu trái chiều |
| UNCLASSIFIED | UPCOM | 12/12/2025 | PASS | PASS | Đủ cửa sổ nhưng không khớp quy tắc; không ép nhãn |

Chính sách chọn mẫu được ghi trước trong mã và lưu cùng hồ sơ: ưu tiên phiên sớm nhất sau khởi tạo có tín hiệu trái chiều nếu có; Narrow ưu tiên ALL; Quiet cố định phiên được yêu cầu; UNCLASSIFIED chọn NO_RULE_MATCH. Không chọn ngẫu nhiên hoặc chỉ lấy phiên thuận lợi.

Mỗi trường hợp có **23 kiểm tra**: tái tính từ panel cổ phiếu các chỉ báo và coverage/giá trị, benchmark cùng ngày, các Q thấp/cao từ lịch sử đủ chất lượng, MA20 trước phiên, liquidity ratio và giới hạn thời gian của biểu đồ. Kết luận tài chính không được ghi như một xác nhận kinh tế độc lập: phép tính và quy tắc đúng trên nguồn SSI không chứng minh taxonomy là chân lý thị trường hay có sức dự báo.

## Hai trọng tâm diễn giải

**Narrow Rally:** phân biệt nhánh breadth yếu, Median không dương hoặc cả hai; hiển thị benchmark return, Net Breadth, Median, EW, benchmark−EW theo điểm phần trăm và hai phạm vi. Gap chỉ giải thích bổ sung, không trở thành điều kiện chính mới. ALL dùng VN-Index tham chiếu HOSE, giữ tập cổ phiếu ba sàn.

**Quiet:** mô tả “Biến động tương đối thấp và thanh khoản suy yếu”. Tách trạng thái biến động, thanh khoản và hướng. Phiên ALL 17/11 có AAR 2,0985 < Q25 2,1837; Dispersion 3,7106 < Q25 3,9247; Liquidity Ratio 0,7896 < 0,8. Hướng theo breadth/Median/EW là giảm; có hai xác nhận trái chiều. Không gọi đây là thị trường chắc chắn đi ngang.

Thống kê giữ nguyên: Narrow Rally **259/441**, Quiet **32/33** có ít nhất một tín hiệu trái chiều. Các xác nhận FALSE chưa đủ để gọi là trái chiều được hiển thị riêng; NOT_EVALUABLE không được đổi thành 0 hoặc FALSE.

## Luồng sử dụng

Nhấn Ctrl+F5 ở Dashboard → chọn **Giải thích & Kiểm chứng**, hoặc nhấn **Chi tiết** ở thẻ trạng thái. Chọn phạm vi và phiên xác nhận. Các nút sáu trường hợp đưa đến đúng phạm vi/ngày. Tab không dùng giá xem trước để giải thích một nhãn xác nhận; chọn ngày chưa xác nhận qua API trả lỗi, không lùi ngầm về ngày khác.

Thẻ trạng thái ở Tổng quan vẫn dùng phiên xác nhận mới nhất. Tab lịch sử dùng đúng phiên được chọn và ghi rõ khác biệt này. Câu giải thích lấy từ điều kiện và giá trị thực, không chỉ là mô tả cố định theo tên nhãn.

## Tệp và tái lập

- [Hồ sơ sáu trường hợp, giá trị và kết quả từng điều kiện](regime_explainability_20261119/cases.md).
- [JSON đầy đủ](regime_explainability_20261119/cases.json), [dữ liệu biểu đồ](regime_explainability_20261119/case_charts.csv).
- [Đối chiếu toàn bộ lịch sử sau refactor — không đổi nhãn](regime_explainability_20261119/history_no_label_changes.json).
- [Kiểm thử Python](regime_explainability_20261119/python_tests.json), log cùng thư mục.
- Đạt **92/92 Python**, **25/25 Node**, **6/6 Edge**; TypeScript và production build đạt. Edge kiểm tra sáu hồ sơ, nhánh Narrow, Quiet có hướng giảm, UNCLASSIFIED, sao chép/tải JSON, ngày chưa xác nhận, giao diện điện thoại và hồi quy benchmark/preview/biểu đồ kỹ thuật.
- [API thực tại cổng 3000](regime_explainability_20261119/live_api.json), [ảnh Quiet](../Dashboard/test-results/regime-evidence-quiet.png), [ảnh điện thoại](../Dashboard/test-results/regime-evidence-mobile.png).
- [Kiểm tra dữ liệu/config giữ nguyên](regime_explainability_20261119/integrity.json), [mẫu nhãn chuyên gia để trống](regime_explainability_20261119/expert_label_template.csv).
- [Hướng dẫn kiến trúc, API và giới hạn](../docs/market_regime_explainability.md).

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/validate_regime_explainability.py
.\.venv\Scripts\python.exe -X utf8 scripts/validate_market_regimes.py --report report/regime_explainability_20261119/history_no_label_changes.json
```

Các hạn chế OHLCV lịch sử, survivorship của universe và completeness nguồn SSI vẫn giữ nguyên. Không dùng kết quả kiểm chứng này để nâng trạng thái giá 18–19/11 từ PARTIAL thành đã xác nhận. Không xây dựng nhãn chuyên gia giả, tối ưu ngưỡng theo tỷ lệ phân loại hoặc kết luận nguyên nhân dòng tiền khi chưa có dữ liệu độc lập.
