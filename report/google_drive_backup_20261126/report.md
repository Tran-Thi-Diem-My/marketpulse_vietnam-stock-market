# Sao lưu chính Google Drive

Đã cấu hình `G:\Drive của tôi\MarketPulseVietnam_Backup\archives\20261125T163216Z_f1d16cebbf.zip` và tạo task riêng
`MarketPulseVietnam_GoogleDrive_Backup` lúc **19:00 hằng ngày giờ Việt Nam**.
Đã xác nhận ổ G có sẵn và Google Drive Desktop đang chạy. Task chạy dưới người
dùng Windows đang đăng nhập bằng pythonw, thử lại tối đa 3 lần cách 15 phút khi lỗi.

Kết quả đầu tiên: **48,982 file**, **8.174 GB** dữ liệu/mã nguồn,
gói ZIP64 **1.459 GB**. Đã kiểm tra SHA-256 từng entry trước khi copy,
SHA-256 toàn ZIP đọc lại tại Drive, khớp với gói đã kiểm tra trên local.
Chỉ ghi receipt complete khi copy/verify thành công. Các phiên bản cũ được giữ lại.

Năm file root (`app.py`, `config.py` và requirements dashboard/news/WebSocket)
có bản sao bổ sung tại `G:\Drive của tôi\MarketPulseVietnam_Backup\source_root\20261125T165044Z`; đã kiểm tra SHA256 từng file.
Đã có đủ năm file trong ZIP chính: **True**.

Lượt đầu dừng do các chỉnh sửa công cụ trong quá trình triển khai làm thay đổi
kích thước nguồn so với inventory. Đã tiếp tục ZIP đóng hợp lệ, xác minh lại
**48329 entry**, gồm **22862**
đối chiếu SHA256 đã đo ở kiểm kê C khi size/mtime còn khớp; các entry khác được
hash lại nguồn. Không sửa CRC hỏng, không bỏ qua SHA, giữ kiểm tra pointer cuối.
Nhật ký provenance ghi hash các bằng chứng đầu vào. Sau hoàn tất đã khôi phục
action của task về backup mới mỗi ngày, không tự resume partial cũ.

**Chưa có biên nhận Google API/server**: việc đọc lại ổ Drive có thể dùng cache
local. Trạng thái trung thực là `LOCAL_AND_DRIVE_FOLDER_VERIFIED_CLOUD_SYNC_UNVERIFIED`. Cần đợi Drive báo sync xong,
kiểm tra trên drive.google.com và tải một bản từ cloud để nghiệm thu server.
Dung lượng tài khoản 400 GB do người dùng khai báo, chưa xác minh quota còn trống.

Kiểm thử **52 PASS**, failures 0, errors 0,
skipped 0. Có khôi phục ZIP thật trên fixture, giữ phiên bản trước,
phát hiện checksum sai, receipt thiếu, nguồn/pointer thay đổi và destination đã có.
Đã kiểm tra lại 9 file/pointer quan trọng: thay đổi `[]`.
Không sửa công thức tài chính, bộ phân loại, pipeline EOD hoặc collector 20 mã.

Thử nghiệm đầu với từng blob nhỏ có độ trễ I/O cao trên Drive Desktop; chuyển
production backup sang ZIP64 theo phiên bản để giảm số thao tác sync. Các blob
và staging thử nghiệm còn được giữ nguyên, không coi là bản backup hoàn chỉnh.
Đây là full backup theo phiên bản, không phải incremental file-level trên cloud.
Không xóa raw, `.env` không được đọc/sao lưu, không tạo link chia sẻ công khai.
Quyền kế thừa của thư mục Drive chưa được kiểm tra qua API.

Đây là sao lưu cho vận hành local. Không bật GitHub cloud runner, không coi Drive
Desktop là kho CAS tương đương S3 và không đổi các active manifest tài chính.

Hướng dẫn khôi phục vào thư mục mới: `docs/google_drive_backup.md`.
Config: `configs/google_drive_backup.json`. Trạng thái chạy:
`.tmp/google_drive_backup/status.json`. Lịch thực tế: `task_installed.xml`.
