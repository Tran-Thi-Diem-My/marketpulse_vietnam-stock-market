# Danh sách VN30 tham chiếu

Nguồn do người dùng cung cấp: https://banggia.vietstock.vn/bang-gia/vn30. Thu thập một lần bằng `scripts/collect_vn30_reference.py`; không gọi lại Vietstock khi mở dashboard.

`data/reference/vn30/snapshot.json` chứa 30 mã, URL nguồn, thời điểm quan sát UTC+7, SHA-256 của HTML gốc và trạng thái `VERIFIED_PAGE_SNAPSHOT`. HTML và JSON từng lần được lưu riêng; cập nhật bản trỏ snapshot không ghi đè các bản lưu lịch sử. Parser chỉ đọc các hàng trong bảng `price-board-body`, yêu cầu đúng 30 mã duy nhất. Adapter chỉ nhận snapshot có nguồn đúng, bằng chứng HTML khớp checksum và danh sách khớp dữ liệu gốc.

Đây là xác minh danh sách đang hiển thị tại Vietstock, chưa phải xác minh ngày hiệu lực theo quyết định HOSE. `effectiveFrom/effectiveTo` để null. Không suy diễn đây là danh sách của mọi ngày trong lịch sử 250 phiên.

Bộ lọc heatmap dùng danh sách quan sát này để lọc dữ liệu SSI của phiên/phạm vi EOD người dùng chọn, ghi rõ ngày danh sách và số mã có dữ liệu trong phạm vi đó. Chỉ hiển thị tối đa 18 mã theo giá trị giao dịch khớp lệnh. Không bổ sung giá từ Vietstock, không tính chỉ số VN30, không thay đổi Market Breadth/Market Regime toàn thị trường. Các mã thiếu dữ liệu SSI không được tự tạo giá hoặc lợi suất.

Chạy cập nhật thủ công từ root: `.venv\Scripts\python.exe -X utf8 scripts/collect_vn30_reference.py`. Cần kiểm tra nguồn khi cập nhật; không tự áp dụng các lần cập nhật như lịch sử cơ cấu chỉ số.
