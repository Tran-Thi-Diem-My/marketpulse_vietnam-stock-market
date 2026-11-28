# Giải thích & Kiểm chứng Market Regime

Chức năng chỉ đọc dữ liệu xác nhận, giải thích theo từng phiên và giữ nguyên năm trạng thái. Mở Dashboard, nhấn **Ctrl+F5**, chọn **Giải thích & Kiểm chứng** trên thanh bên hoặc nhấn **Chi tiết** ở ô trạng thái. Chọn phạm vi/phiên ở đầu trang; bấm một trong sáu phiên mẫu để đi đúng ngày đã kiểm chứng.

## Bằng chứng trên Dashboard

- **Điều kiện chính:** giá trị thực, ngưỡng thực, AND/OR, kết quả TRUE/FALSE/NOT_EVALUABLE và thứ tự ưu tiên. Nhãn đã công bố được đánh dấu; UNCLASSIFIED hiển thị các điều kiện chưa khớp/chưa đánh giá được.
- **Xác nhận bổ trợ:** các tín hiệu thực sự được bộ phân loại ghi nhận. Xác nhận FALSE được tách khỏi tín hiệu trái chiều; không tự coi mọi FALSE là mâu thuẫn.
- **Tín hiệu trái chiều:** giữ nguyên bằng chứng phản biện, kể cả khi điều kiện chính đã khớp. Số lượng/tỷ lệ tín hiệu không phải xác suất nhãn đúng.
- **Biểu đồ:** benchmark return/EW return và thanh khoản/Net Breadth trong tối đa 30 phiên đến phiên được chọn; không nhìn trước dữ liệu.
- **Kết luận:** tính đúng phép tính, tính nhất quán quy tắc và giới hạn diễn giải tài chính là ba tiêu chí riêng. Phép tính độc lập chỉ ghi PASS cho sáu trường hợp đã chạy bộ kiểm chứng; phiên khác ghi chưa chạy, không tự nhận PASS.

Ô trạng thái trên Tổng quan tiếp tục lấy phiên **xác nhận mới nhất**, có một câu giải thích động và nút mở chi tiết. Trang giải thích dùng **đúng ngày đang chọn**, không tự lùi ngày nếu ngày đó chưa được xác nhận. Chế độ giá xem trước 18–19/11 không được dùng làm nhãn xác nhận.

## Narrow Rally và Quiet

Narrow Rally chỉ rõ quy tắc kích hoạt bởi breadth yếu, Median không dương hay cả hai. Hiển thị benchmark return, Net Breadth, Median, EW và chênh lệch benchmark−EW theo điểm phần trăm. Chênh lệch chỉ là chỉ tiêu giải thích; không thêm điều kiện chính mới. ALL dùng VN-Index của **HOSE** đối chiếu chỉ báo **HOSE+HNX+UPCOM**; phân kỳ chưa chứng minh nhóm vốn hóa lớn dẫn dắt hoặc nguyên nhân dòng tiền.

Quiet được mô tả là **biến động tương đối thấp và thanh khoản suy yếu**. Biến động, thanh khoản và hướng giá được hiển thị riêng. Hướng giá dựa trên breadth/Median/EW với ngưỡng trung tính đã cấu hình; có thể tăng, giảm, trung tính, phân hóa hoặc chưa xác định. Đây là mô tả bổ sung, không phải điều kiện bắt buộc mới của Quiet. ALL ngày 17/11 là Quiet với hướng giảm và hai tín hiệu trái chiều.

## Nguồn quy tắc và cấu hình

`primary_rule_evidence` trong `src/market_regime_classifier.py` là nguồn dùng chung cho phép tính ứng viên và cấu trúc bằng chứng. Bộ phân loại không có một bản điều kiện tách riêng với lời giải thích. Ngưỡng số lấy từ `RegimeConfig`; API dùng cấu hình đã đóng băng trong `market_regime_methodology.json` của phiên bản dữ liệu đang hoạt động, tương ứng cấu hình được dùng khi phân loại. Không tự thêm xác nhận phụ vào các điều kiện chính.

`src/regime_explainability.py` tạo câu giải thích động, kiểm tra nhãn/lý do/trạng thái ứng viên và các tín hiệu so với kết quả đã lưu. Nếu lệch, trả `ruleConsistency=FAIL` và không xác nhận lời giải thích. Tên Q thấp/cao phản ánh cấu hình, không cố định Q25 nếu cấu hình được thay đổi trong một phiên bản sau.

`src/regime_case_studies.py` chọn sáu trường hợp theo tiêu chí xác định, tái tính trực tiếp từ panel cổ phiếu: breadth, EW, Median, AAR, dispersion, A/D, MA5, A/D tích lũy, tỷ lệ giá trị tăng/giảm, coverage, tổng giá trị; kiểm tra benchmark cùng ngày, phân vị trước phiên, MA20 và liquidity ratio. Không chọn ngẫu nhiên hoặc chỉ chọn các phiên thuận lợi.

## Sáu trường hợp thực tế

| Nhãn | Phạm vi | Phiên |
|---|---|---|
| Broad Rally | ALL | 16/12/2025 |
| Broad Sell-off | HOSE | 02/02/2026 |
| Narrow Rally | ALL | 19/12/2025 |
| Choppy | UPCOM | 19/03/2026 |
| Quiet | ALL | 17/11/2026 |
| UNCLASSIFIED | UPCOM | 12/12/2025 |

Các nhãn có cửa sổ lịch sử đầy đủ được ưu tiên chọn phiên sớm nhất có tín hiệu trái chiều nếu có; Narrow ưu tiên ALL để làm rõ hai phạm vi. Quiet là phiên cụ thể được yêu cầu. UNCLASSIFIED chọn trường hợp NO_RULE_MATCH, không dựng ngày hay kết quả. Chính sách chọn từng trường hợp được lưu cùng JSON.

## API và xuất bằng chứng

```text
GET /api/market/regime/explain?board=ALL&date=2026-11-17
GET /api/market/regime/cases
```

Chỉ chấp nhận HOSE/HNX/UPCOM/ALL và ngày ISO hợp lệ. Ngày chưa xác nhận trả lỗi rõ ràng, không lấy ngầm nhãn của phiên khác. API không gọi SSI và không ghi dữ liệu tài chính. Cache tách theo sàn/ngày, vô hiệu hóa khi active pointer hoặc mã giải thích thay đổi.

**Sao chép khung kiểm chứng** sao chép điều kiện, giá trị, trạng thái quy tắc, tín hiệu và nguồn. **Tải bằng chứng JSON** tải dữ liệu có thể đối chiếu, gồm phiên bản nguồn và SHA256 bảng Regime. Không gửi thông tin tới dịch vụ bên ngoài.

## Tái lập kiểm chứng

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/validate_regime_explainability.py
.\.venv\Scripts\python.exe -X utf8 -m unittest tests.test_regime_explainability -v
```

[Bộ sáu hồ sơ chi tiết](../report/regime_explainability_20261119/cases.md), [JSON toàn bộ](../report/regime_explainability_20261119/cases.json), [dữ liệu biểu đồ](../report/regime_explainability_20261119/case_charts.csv).

Không có nhãn chuyên gia độc lập hoặc kiểm định dự báo ngoài mẫu trong giai đoạn này. Kết quả PASS về phép tính/quy tắc **không chứng minh** một trạng thái kinh tế độc lập, giá trị đầu tư hoặc khả năng dự báo. Các hạn chế nguồn lịch sử và universe của bộ EOD được giữ nguyên; không che tín hiệu trái chiều hay sửa ngưỡng để làm báo cáo đẹp hơn.

Đã chuẩn bị [mẫu nhập nhãn chuyên gia trống](../report/regime_explainability_20261119/expert_label_template.csv), không điền nhãn máy vào cột chuyên gia và không tự dùng mẫu này làm dữ liệu chuẩn. Mã kiểm chứng không ghi đè mẫu nếu đã có, để bảo vệ ghi chú người đánh giá. Cần chốt định nghĩa nhãn trước, lưu người/ngày/nguồn đánh giá, cho phép chưa xác định và tách giai đoạn ngoài mẫu theo thời gian. Sáu phiên được chọn có chủ đích để minh họa nên không dùng riêng chúng để ước lượng độ chính xác trên toàn thị trường.
