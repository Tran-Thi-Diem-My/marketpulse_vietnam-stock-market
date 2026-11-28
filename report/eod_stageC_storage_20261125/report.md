# Nghiệm thu Giai đoạn C — Cloud Storage

Kết quả: **PARTIAL_PENDING_CLOUD_APPROVAL**. Implementation/local: **PASS**.
Chưa nghiệm thu production cloud: cần xác nhận provider/tài khoản/chi phí và quyền
lưu SSI ngoài máy theo TASK-C02/C05. Chưa tạo bucket, upload SSI hoặc đổi scheduler.

## Bằng chứng thực nghiệm

- Kiểm kê **48.331 file / 7.530.027.038 byte**, không dùng số audit cũ 2,87 GB.
- Bootstrap **6.321 file / 774.263.686 byte**; **4.941 blob / 553.558.668 byte**
  sau dedup byte SHA-256. `data_inventory.csv`, `duplicate_inventory.json` và
  `bootstrap_plan.json` ghi từng file, hash và vai trò; không xóa bản trùng.
- Restore vào `.tmp\eodC-a2d7f08a`: checksum mismatch **0**.
- Python **195 tests**, failures 0, errors 0,
  skipped 0; Node **26/26**. Có test CAS hai writer, stale token,
  rollback ancestry/ABA, lỗi upload/checksum, mất phản hồi, hai channel, quyền S3,
  hợp đồng SDK If-Match/If-None-Match và restore/restart.
- Đối chiếu replay tài chính với nguồn Provisional: **True**.
  Pipeline giữ gate **PARTIAL**, không nâng dữ liệu lỗi lên Historical.
  `local_migration_result.json` ghi đầy đủ status và lineage.
- **244 file nguồn có trước** và **6321 input đã chọn** được kiểm tra SHA-256 lại:
  preservation **PASS**; hai pointer gốc giữ nguyên.

## Ma trận AC-S01–08

| Tiêu chí | Local/SDK | Cloud thực |
|---|---|---|
| AC-S01 | PASS | PENDING_APPROVAL_AND_ACCOUNT |
| AC-S02 | PASS | NOT_RUN |
| AC-S03 | PASS | NOT_RUN |
| AC-S04 | PASS | NOT_RUN |
| AC-S05 | PASS | NOT_RUN |
| AC-S06 | PASS | NOT_RUN |
| AC-S07 | PASS | NOT_RUN |
| AC-S08 | PASS | NO_UPLOAD_PERFORMED_RIGHTS_CONFIRMATION_PENDING |

Không dùng kết quả local/Stubber để tuyên bố S3 live đã PASS. Clean runtime hiện
tại chạy trên Windows bằng source checkout hiện có; runner GitHub Linux thuộc D.
Dashboard production vẫn dùng release local đã có, chưa đọc cloud trực tiếp.

## Thay đổi và xử lý phát hiện

Adapter ở `src/eod_sync/object_storage.py`, immutable bundles/CAS/rollback ở
`src/eod_sync/storage_artifacts.py`; công cụ inventory và migration ở
`scripts/prepare_eod_storage.py`, `scripts/eod_storage.py`. Dependency cloud riêng,
config mặc định local và template IAM/bucket chưa triển khai. Không sửa module
financial, dashboard, collector 20 mã hoặc VN-Index trong Giai đoạn C.

Lần restore đầu phát hiện staging Windows dài; đã đổi sang tên staging ngắn và
thêm kiểm thử hồi quy. Raw-only checkpoint cũ thiếu hash bốn root input so với
hợp đồng pipeline hiện tại; raw gốc khớp toàn bộ hash. Bản replay dẫn xuất được
tạo trong runtime mới, ghi hash trước/sau và giữ nguyên checkpoint nguồn. Không
tắt kiểm tra integrity. Log ban đầu được giữ lại trong `replay_debug.txt`.

Báo cáo test ban đầu chạy 185 ca đều OK nhưng đối chiếu danh sách phát hiện thiếu
8 test technical so với log lịch sử; đã bổ sung nhóm đó và hai ca derivation,
chạy lại toàn bộ. Kết quả cuối căn cứ `python_tests.json`, không dùng tỷ lệ cũ.

## Đề xuất storage cần xác nhận

**AWS S3 Standard private, us-east-1**, versioning/AES256/BucketOwnerEnforced/public
access block. Bucket dành riêng cho Market Pulse; TLS và conditional PUT bắt buộc.
Policy không cho xóa/admin/public ACL. S3 ListBucket cần để object chưa tồn tại trả
404 thay vì 403; xem [AWS GetObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html).

Giá tính từ AWS price list công khai tại ngày kiểm tra: $0,023/GiB-tháng;
PUT $0,005/1.000; GET $0,0004/1.000; internet egress $0,09/GiB bậc đầu, chưa trừ
free tier/credit. Nguồn và SKU: `provider_pricing_reference.json`,
`provider_transfer_pricing.json`; [AWS pricing](https://aws.amazon.com/s3/pricing/).
Không dùng dòng egress $0 placeholder của offer S3; phí truyền lấy từ AWSDataTransfer.

Giả định 90 cold restore/tháng, giữ mọi snapshot, toàn bộ blob đổi khi publish,
4 lượt đọc toàn payload tương đương để verify mỗi publish và 4 lượt khởi tạo:

| Publish/tháng | Dung lượng cuối tháng đầu (GiB) | Dự toán tháng đầu |
|---|---|---|
| 22 | 11.86 | $9.51 |
| 44 | 23.20 | $14.45 |
| 90 | 46.91 | $24.76 |

Xem `cost_model.json` để tách storage/PUT/GET/egress. Đây là dự toán, không là
cam kết hay hard cap; tháng sau tăng theo snapshot giữ lại. Đề nghị cảnh báo
**$30/tháng**, chưa tạo budget. Chưa gồm SSI/Actions/thuế/dịch vụ ngoài S3.

R2 có egress miễn phí và giá storage thấp hơn nhưng chưa đáp ứng cùng hợp đồng
native versioning/SDK của adapter này; không coi là thay trực tiếp:
[R2 pricing](https://developers.cloudflare.com/r2/pricing/),
[S3 compatibility](https://developers.cloudflare.com/r2/api/s3/api/).

Hướng dẫn layout, lệnh vận hành, retention và các bước sau phê duyệt:
[`docs/eod_cloud_storage.md`](../../docs/eod_cloud_storage.md).
Sau xác nhận mới cấu hình tài khoản/bucket, upload baseline, kiểm tra live
restore/checksum/CAS/rollback; không tự chuyển sang D hoặc bật lịch production.
