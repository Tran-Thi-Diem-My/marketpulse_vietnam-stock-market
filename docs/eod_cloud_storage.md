# Giai đoạn C: private object storage

> Cập nhật sau D/E/F: phương án được chọn là **Google Drive API với OAuth** trên tài khoản cá nhân, không phải S3. Cloud đã có lần công bố Provisional thực đến 27/11/2026. Nội dung và giá bên dưới là hồ sơ đánh giá phương án ở Giai đoạn C; không phải chỉ dẫn mua hay triển khai AWS hiện tại. Xem [vận hành hiện hành](eod_operations.md), [luồng dữ liệu](system_architecture.md) và [bằng chứng F](../report/eod_stageF_acceptance_20261127/report.md).

Trạng thái triển khai: adapter local/AWS S3 và migration offline. Chưa tạo bucket,
chưa upload dữ liệu SSI, chưa kích hoạt cloud publication. Kết quả thực nghiệm và
ma trận AC-S01–08 nằm trong `report/eod_stageC_storage_20261125/`.

## Phạm vi và lựa chọn đề xuất

Đề xuất bucket **AWS S3 Standard riêng tư, us-east-1**, chỉ dành cho Market Pulse.
S3 hỗ trợ versioning, conditional PUT và SDK Python đã được kiểm thử bằng
botocore Stubber. Template `infra/eod_storage_bucket.cfn.json` chỉ để duyệt.
Không dùng Actions artifact/cache làm nơi lưu production duy nhất.

| Phương án | Giá cơ sở | Khả năng và giới hạn |
|---|---|---|
| AWS S3 Standard us-east-1 | $0,023/GB-tháng; PUT $0,005/1.000; GET $0,0004/1.000 | Versioning, If-Match/If-None-Match, SHA-256, IAM; driver đã có kiểm thử SDK |
| Cloudflare R2 Standard | $0,015/GB-tháng; Class A $4,50/triệu; Class B $0,36/triệu; egress miễn phí | Có conditional write; S3 compatibility không hỗ trợ PutBucketVersioning, cần thiết kế và kiểm thử adapter riêng |
| Giữ local | Không tạo hóa đơn cloud | Đã kiểm chứng restore; chưa giải quyết lưu bền vững cho runner cloud |

Giá tham khảo được kiểm tra ngày 25/11/2026, không bao gồm thuế, SSI, Actions hay
dịch vụ khác. Xem `cost_model.json` và hai file `provider_*pricing*.json` trong
báo cáo để biết giả định, request, truyền dữ liệu và tăng trưởng. Không mặc định
free tier của tài khoản còn trống. Dự toán không phải giới hạn hóa đơn.

Nguồn: [AWS pricing](https://aws.amazon.com/s3/pricing/),
[conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html),
[versioning](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Versioning.html),
[R2 pricing](https://developers.cloudflare.com/r2/pricing/),
[R2 S3 compatibility](https://developers.cloudflare.com/r2/api/s3/api/).

## Sơ đồ lưu trữ

```text
marketpulse/
  objects/sha256/<2 ký tự>/<sha256>       # bytes immutable, dùng chung theo hash
  bootstrap/<baseline-id>/storage-manifest.json
  checkpoints/<checkpoint-id>/storage-manifest.json
  ledgers/<ledger-id>/storage-manifest.json
  quality/<quality-id>/storage-manifest.json
  status/<status-id>/storage-manifest.json
  logs/<log-id>/storage-manifest.json
  historical/releases/<release-id>/storage-manifest.json
  historical/manifests/active.json
  historical/manifests/revisions/<revision-id>.json
  provisional/releases/<release-id>/storage-manifest.json
  provisional/manifests/active.json
  provisional/manifests/revisions/<revision-id>.json
```

Raw, checkpoint, ledger, coverage và quarantine giữ đường dẫn tương đối hiện có
trong manifest bootstrap; bytes nằm ở `objects/sha256`. Không nhân bản toàn bộ raw
vào một prefix khác chỉ để làm đẹp layout. Các namespace checkpoint/ledger/quality
là khả năng adapter cho lần incremental sau; migration hiện tại đóng gói chúng
trong bootstrap, chưa có scheduler incremental. Mỗi manifest ghi version schema,
provenance, hash, size và đường dẫn; producer manifest tài chính được giữ nguyên.

## Kiểm kê và lựa chọn baseline

`scripts/prepare_eod_storage.py --inventory` chỉ đọc nguồn và tạo báo cáo:

- Đo toàn bộ `data`, phân loại từng file, tìm bản trùng byte trong dữ liệu EOD.
- Chọn nguyên hai active release để giữ hợp đồng checksum đang có.
- Chọn một canonical input run, raw manifest, universe, calendar, ledger, trạng
  thái retry, quality artifacts và đúng bằng chứng quarantine đang được tham chiếu.
- Giữ dữ liệu gốc, nghiên cứu, candidate chưa xuất bản và các run khác trên máy.
  Không upload collector WebSocket trong Giai đoạn C.

Baseline tại thời điểm kiểm kê: 6.321 file, 774.263.686 byte logic, 4941 blob độc
lập với tổng 553.558.668 byte. Chỉ gộp file giống hệt SHA-256; một CSV được nối thêm
dòng sẽ tạo object mới cho toàn file. Vì vậy chi phí tăng trưởng phải tính cả
snapshot mới và phiên bản cũ, không giả định dedup theo dòng.

## Chạy local và kiểm thử

```powershell
.venv\Scripts\python.exe scripts/prepare_eod_storage.py --inventory
.venv\Scripts\python.exe scripts/eod_storage.py local-check --offline-pipeline
.venv\Scripts\python.exe -m unittest tests.test_eod_object_storage -v
```

SDK cloud là dependency tùy chọn: `requirements-storage-lock.txt` kế thừa lock
EOD hiện tại, không thay constraints của pipeline. Bộ kiểm thử SDK dùng Stubber,
không gọi AWS, không cần credentials thực. Trong lần kiểm chứng này SDK chỉ cài
ở `.tmp/eod-storage-sdk`; test tự tìm bản SDK đó nếu môi trường chính chưa cài.

Restore luôn vào runtime mới. Tất cả file phải qua checksum trước khi rename
staging; không overlay runtime đang phục vụ dashboard. Các đường dẫn vẫn đi qua
`normalize_manifest_dict`, `resolve_manifest_path`, `posix_relpath` sẵn có.
Windows staging dùng tên ngắn để tránh kéo dài đường dẫn. Các file trùng được
copy thành file vật lý riêng, không hardlink gây sửa chéo khi ghi checkpoint.

Checkpoint hiện có dùng raw-only manifest cũ. Sau khi kiểm tra toàn bộ hash raw,
replay tạo **bản dẫn xuất trong runtime thử nghiệm** có bổ sung hash bốn input
gốc nếu thiếu; lineage ghi hash manifest cũ/mới và các input bổ sung. Không sửa
manifest gốc và không chấp nhận raw sai checksum. Đây là chuyển đổi hợp đồng
input để replay, không phải xác nhận lại chất lượng tài chính.

## Atomic publication và rollback

`upload_bundle` upload immutable blobs và manifest; sau đó đọc lại kiểm tra tất
cả checksum. `commit_channel` kiểm tra hợp đồng producer và dependencies trước
khi ghi revision immutable và CAS active manifest. ETag là token opaque; SHA-256
là kiểm tra nội dung. CAS dùng ETag đã quan sát trước khi publish; 409/412 không
được chuyển thành ghi vô điều kiện. Nếu phản hồi mất sau commit, chỉ coi thành
công khi đọc lại đúng revision vừa ghi.

`rollback_channel(store, channel, revision_id, expected_etag=...)` chỉ cho quay
về tổ tiên đã commit và có chuỗi checksum hợp lệ. Rollback tạo revision mới,
tránh lỗi ABA; không dùng revision mồ côi của lần CAS thất bại. Hai channel độc
lập. Restore đọc một manifest đã commit, không lấy file từ thư mục upload dở.

Historical cũ có status `VALIDATED_DERIVED_UPDATE` chỉ được chuyển nguyên trạng
khi chỉ định rõ `legacy_historical=True`. Điều này không nâng nó thành release
mới đã vượt gate hiện tại. PARTIAL không được xuất bản Historical; Provisional
phải giữ đủ quality artifacts/readiness và không được đi vào channel Historical.

## Triển khai cloud sau khi được xác nhận

TASK-C02 yêu cầu xác nhận trước khi tạo dịch vụ có phí hoặc upload SSI;
TASK-C05 yêu cầu xác nhận quyền lưu trữ. Cần duyệt provider/vùng/tài khoản, chi phí
và quyền lưu riêng ngoài máy theo hợp đồng SSI. Điều khoản công khai của SSI không
tự chứng minh quyền theo hợp đồng của người dùng:
[SSI terms](https://developers.ssi.com.vn/en/docs/getting-started/terms-and-environments).

Sau khi được duyệt: triển khai template vào tài khoản/bucket dành riêng, cấp role
đúng quyền, cài dependency SDK trong môi trường riêng và tạo config được duyệt
từ `configs/eod_storage.example.json`. Không ghi secrets vào file config hoặc chat.
Factory sử dụng credential provider chain của SDK; GitHub OIDC thuộc Giai đoạn D.
Các cờ approval chỉ là guard cấu hình, không tự thay thế xác nhận của người dùng.

Bucket bắt buộc private access block, BucketOwnerEnforced, AES256 và versioning.
Policy yêu cầu TLS và điều kiện PUT. Publisher có quyền đọc/ghi prefix sản phẩm,
đọc cấu hình bucket và ListBucket để phân biệt object chưa có (404) với lỗi quyền
(403). Bucket phải dành riêng cho sản phẩm vì ListBucket nhìn thấy tên object.
Không cấp quyền xóa/admin/public ACL. Tham khảo
[GetObject permissions](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html).

`eod_storage.py inspect-cloud --config <approved-config>` chỉ kiểm tra cấu hình.
`upload-bootstrap --config <approved-config>` kiểm tra ba cờ phê duyệt và cấu hình
bucket rồi chuẩn bị immutable bundles; **chưa đổi cloud active manifest**.
Sau upload cần nghiệm thu restore checksum trên runner sạch, thử CAS/race và
rollback trên prefix nghiệm thu, rồi mới duyệt kích hoạt production.

Chưa có kiểm chứng GitHub-hosted Linux trong Giai đoạn C, chưa nối dashboard
production vào cloud, chưa đổi scheduler. Dashboard hiện tại tiếp tục dùng local.
Không tự đặt lifecycle xóa raw/release; retention, theo dõi chi phí và chính sách
vòng đời phải được duyệt trước khi bật lịch chạy. Có thể đặt cảnh báo $30/tháng
cho mức thử nghiệm dự toán; cảnh báo không chặn chi tiêu.
