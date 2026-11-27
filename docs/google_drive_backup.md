# Sao lưu chính trên Google Drive

Google Drive được chọn làm nơi sao lưu chính theo yêu cầu người dùng. Máy local
tiếp tục thu thập, tính toán và phục vụ dashboard. Việc này thay thế đề xuất dùng
S3 cho nhu cầu **sao lưu**, không chứng minh đã nghiệm thu object storage S3 hoặc
publication đồng thời trên cloud.

Tài khoản được người dùng khai báo có 400 GB. Chưa xác minh tài khoản, dung lượng
trống hay dữ liệu đã lên Google. Không cần tạo dịch vụ S3/R2 trả phí.

## Kết nối cần hoàn thành trên máy

Người dùng đã chỉ định `G:\Drive của tôi`; ổ G và Google Drive Desktop đã được
phát hiện đang hoạt động. Thư mục sao lưu là
`G:\Drive của tôi\MarketPulseVietnam_Backup`. Khi chuyển máy, cài và đăng nhập đúng
tài khoản tại [trang Google chính thức](https://www.google.com/drive/download/).
Không gửi mật khẩu/token
vào cuộc trò chuyện. Google Drive trong ChatGPT là một kết nối riêng; nó không tự
đăng nhập ứng dụng Windows hoặc cung cấp quyền cho lịch sao lưu local.

Điền `drive_root` trong `configs/google_drive_backup.json` bằng đường dẫn đã xác
nhận. Công cụ chỉ ghi vào thư mục con `MarketPulseVietnam_Backup`. Không tạo link
chia sẻ công khai hoặc thay quyền các file Google khác. Quyền kế thừa của thư mục
Drive cần được kiểm tra khi kết nối; mã local chưa xác minh quyền bằng Google API.

## Phạm vi và lưu phiên bản

Sao lưu `data`, `src`, `scripts`, `configs`, `docs`, `tests`, `Dashboard`, `infra`,
`report` và các file hướng dẫn/dependency ở gốc. Có cả raw, lịch sử, checkpoint,
coverage, quarantine, active pointers và source chưa commit. Bỏ `.git`, `.venv`,
`node_modules`, `.tmp`, build cache, lock, file tạm và các tên credential/secret.
Không đọc `.env`; không sao lưu tài liệu cá nhân ngoài dự án.

```text
MarketPulseVietnam_Backup/
  archives/
    <UTC-time_unique-id>.zip            # dữ liệu + manifest SHA256 từng file
    <UTC-time_unique-id>.complete.json  # SHA256 cả ZIP + manifest, ghi sau verify
  source_root/<UTC-time>/               # 5 file root bổ sung cho phiên đầu
```

Mỗi phiên bản là gói ZIP64 đầy đủ, nén ở mức thấp để giảm thời gian CPU và số file
nhỏ phải đồng bộ qua Drive. Tạo và kiểm tra từng entry trên local trước khi copy,
đọc lại SHA256 toàn ZIP tại Drive trước khi ghi complete receipt. Đây là backup
đầy đủ theo phiên bản, không phải incremental theo dòng hay theo file trên cloud.
Không xóa file nguồn hay snapshot cũ. Chưa bật retention. Các blob dang dở từ lần
thử format nhiều file nhỏ được giữ lại, không được xem là backup hoàn chỉnh.
Drive Desktop có thể cần dung lượng cache trên ổ hệ thống để sync. Gói staging
local trong `.tmp/google_drive_backup/archives` cũng đang được giữ nguyên.

`app.py`, `config.py` và các requirements dashboard/news/WebSocket đã được bổ sung
vào danh sách root. Chúng cũng có bản copy riêng trong `source_root/20261125T165044Z`
với SHA256 trong `complete.json`. Lượt hoàn tất sau khi resume sẽ gộp các file root
vào ZIP chính; bản `source_root` được giữ như bản bổ sung, không cần ghép vào ZIP.

File thay đổi trong lúc copy hoặc active pointer đổi trong lúc backup làm lượt
sao lưu thất bại; snapshot trước vẫn dùng được. Đây là các bản file ổn định trong
một khoảng thời gian, không phải global point-in-time snapshot. Nên chạy sau khi
collector và EOD đã đóng; replay đang ghi dữ liệu có thể cần chờ rồi chạy lại.

## Chạy và khôi phục

```powershell
.venv\Scripts\python.exe scripts/backup_google_drive.py plan
.venv\Scripts\python.exe scripts/backup_google_drive.py run
.venv\Scripts\python.exe scripts/backup_google_drive.py restore --backup-id <ID> --destination D:\MarketPulse_Restore
```

Restore chỉ vào đường dẫn mới, kiểm tra manifest và mọi blob SHA-256/size trước
khi hiện thư mục kết quả. Không ghi đè dự án. Nếu Drive đồng bộ receipt trước gói
ZIP, restore sẽ báo thiếu/chưa sync, không coi snapshot đó dùng được. ID và file
count được ghi trong `.tmp/google_drive_backup/status.json`; snapshot cũ không bị
ghi đè bởi lần chạy mới. Trạng thái `LOCAL_BACKUP_VERIFIED_DRIVE_SYNC_PENDING`
chỉ xác nhận bytes đọc lại từ filesystem local, kể cả ổ Drive có cache; không phải
biên nhận Google đã lưu xong trên máy chủ.

Sau lượt đầu cần đợi Drive báo đồng bộ xong, xác minh đúng thư mục/tài khoản trên
drive.google.com, rồi tải và restore một bản từ cloud vào nơi mới. Chỉ khi đó mới
nghiệm thu sao lưu cloud. Không tự sửa `cloud_verified=true` từ kết quả local.

ZIP dở đã đóng hợp lệ nhưng chưa có manifest có thể tiếp tục bằng
`run --resume-local-archive <project>\.tmp\google_drive_backup\archives\<ID>.zip`.
Chỉ dùng cho staging của chính dự án. Từng entry phải đọc được CRC và SHA256 khớp
nguồn; ZIP bị kill/truncated không được tự sửa để nhận PASS. Có thể dùng thêm
`--source-hash-index <index.json>` với SHA256 đã đo trước: chỉ tái dùng khi size và
mtime nguồn còn khớp, nếu không sẽ hash lại nguồn. Lượt đầu dùng bằng chứng kiểm
kê Giai đoạn C; index và nguồn tham chiếu có hash provenance trong báo cáo.
Resume giữ phần đã chụp, bổ sung phần thiếu và kiểm tra lại toàn ZIP trước khi
copy Drive. Snapshot vẫn là tập file chụp trong một khoảng thời gian, không phải
trạng thái nguyên tử của cả thư mục tại một thời điểm. Lịch hằng ngày luôn chạy
mới, không tự chọn một partial cũ để tiếp tục.

## Lịch dự kiến

Đã tạo task riêng `MarketPulseVietnam_GoogleDrive_Backup`, lúc 19:00 hằng ngày;
Windows đã xác nhận múi giờ `SE Asia Standard Time` (UTC+07:00). Task chạy bằng
pythonw dưới người dùng Windows hiện tại để không mở cửa sổ console. Các lệnh
sao lưu lỗi sẽ được thử lại tối đa 3 lần, mỗi lần cách 15 phút. Các lệnh
sau phục vụ kiểm tra/cài lại trên máy khác; script từ chối ghi đè task đã có:

```powershell
# Xem XML trước, chưa cài task
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/register_google_drive_backup.ps1
# Cài task riêng sau khi cấu hình hợp lệ
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/register_google_drive_backup.ps1 -Install
```

Task không thay collector 20 mã, VN-Index hoặc lịch EOD. Đăng nhập Windows và Drive
Desktop cần hoạt động để sync. Máy tắt không thể tạo bản sao mới. Script không tự
cài ứng dụng hoặc đăng nhập hộ người dùng.

Kiểm thử offline: `python -m unittest tests.test_drive_backup -v`. Chạy thử bản
thật vào kho local tách biệt: `backup_google_drive.py run --local-test-store
.tmp/google_drive_backup/rehearsal`; đây không phải upload Google.
