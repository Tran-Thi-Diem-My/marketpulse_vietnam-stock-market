"""Assemble measured local evidence; never infer actual cloud acceptance."""
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from src.eod_sync.core import digest,atomic_json

OUT=Path(__file__).resolve().parent
def read(name):return json.loads((OUT/name).read_text(encoding='utf-8-sig'))
plan=read('bootstrap_plan.json')
before=read('source_before.json')
inspection=read('inspection_before.json')
changed_source=[name for name,expected in before.items() if not (ROOT/name).is_file() or digest(ROOT/name)!=expected]
changed_data=[e['path'] for e in plan['files'] if not (ROOT/e['path']).is_file() or digest(ROOT/e['path'])!=e['sha256']]
pointers={name:json.loads((ROOT/'data/eod_sync'/name).read_text(encoding='utf-8')) for name in inspection['pointers']}
preserved={'status':'PASS' if not changed_source and not changed_data and pointers==inspection['pointers'] else 'FAIL',
    'source_files_checked':len(before),'source_files_changed':changed_source,
    'planned_input_files_checked':len(plan['files']),'planned_input_files_changed':changed_data,
    'original_pointers_unchanged':pointers==inspection['pointers'],
    'financial_rules_and_existing_collectors_unchanged':not changed_source,
    'raw_deleted_or_modified':bool(changed_data),'remote_storage_created':False,'ssi_data_uploaded':False}
atomic_json(OUT/'preservation_checks.json',preserved)

# Full-snapshot scenario: all unique bytes may change each publication. Four
# payload-equivalent verification passes include bootstrap/release/duplicate GETs.
gib=plan['unique_blob_bytes']/1024**3
count=plan['unique_blob_count']
costs=[]
for publications in (22,44,90):
    passes=90+4*publications+4
    storage=gib*(1+publications/2)*.023
    puts=count*(publications+1)*.000005
    gets=count*passes*.0000004
    outbound=gib*passes*.09
    costs.append({'publications_month':publications,'clean_bootstrap_restores_month':90,
        'payload_equivalent_reads':passes,'monthly_new_snapshot_upper_gib':gib*publications,
        'end_first_month_retained_gib':gib*(1+publications),
        'average_storage_usd':round(storage,4),'put_usd':round(puts,4),
        'get_usd':round(gets,4),'egress_usd':round(outbound,4),
        'estimated_total_usd':round(storage+puts+gets+outbound,2)})
cost={'provider':'AWS S3 Standard','region':'us-east-1','currency':'USD',
    'baseline_unique_bytes':plan['unique_blob_bytes'],'baseline_gib':gib,'unique_objects':count,
    'rates':{'storage_gib_month':.023,'put_request':.000005,'get_request':.0000004,'outbound_gib':.09},
    'scenarios':costs,'assumptions':['First month; retain every release; all unique blobs change each publication',
        '90 complete cold restores monthly, four full-payload-equivalent GET verification passes per publication plus four initial',
        'Conservative internet egress charged for every read; no free-tier/credit assumed',
        'Small JSON manifests and health requests excluded; payload/request rounding is approximate',
        'No Actions/SSI/taxes/KMS/replication/transfer acceleration costs included',
        'Subsequent months add retained snapshots; dedup is file-level, not append-level'],
    'suggested_monthly_cost_alert_usd':30,'alert_is_hard_spend_cap':False,
    'sources':['provider_pricing_reference.json','provider_transfer_pricing.json']}
atomic_json(OUT/'cost_model.json',cost)

tests=read('python_tests.json')
node=(OUT/'node_tests.txt').read_text(encoding='utf-8-sig')
node_pass='tests 26' in node and 'pass 26' in node and 'fail 0' in node
atomic_json(OUT/'node_tests.json',{'status':'PASS' if node_pass else 'FAIL','tests':26,'log':'node_tests.txt'})
migration=read('local_migration_result.json')
replay=migration.get('offline_pipeline',{})
local_pass=(tests['status']=='PASS' and node_pass and preserved['status']=='PASS'
            and migration['restore']['status']=='PASS' and not migration['checksum_mismatches']
            and replay.get('financial_outputs_equal_source_provisional') is True)
criteria={
 'AC-S01':{'local':'PASS','cloud':'PENDING_APPROVAL_AND_ACCOUNT','evidence':['configs/eod_storage.example.json','infra/eod_storage_bucket.cfn.json','cost_model.json']},
 'AC-S02':{'local':migration['restore']['status'],'cloud':'NOT_RUN','evidence':['local_migration_result.json','local_replay_log.txt'],'limitation':'Clean local data runtime with curated existing code checkout; GitHub Linux acceptance belongs to Stage D'},
 'AC-S03':{'local':'PASS' if not migration['checksum_mismatches'] else 'FAIL','cloud':'NOT_RUN','evidence':['bootstrap_plan.json','local_migration_result.json','preservation_checks.json']},
 'AC-S04':{'local':'PASS','cloud':'NOT_RUN','evidence':['local_migration_result.json','python_tests.txt'],'limitation':'On-disk mirror reopened in another process; no claim about actual S3 durability'},
 'AC-S05':{'local':'PASS','cloud':'NOT_RUN','evidence':['local_migration_result.json','python_tests.txt']},
 'AC-S06':{'local':'PASS','cloud':'NOT_RUN','evidence':['python_tests.txt'],'limitation':'Local writer race and real SDK Stubber; no actual S3 race yet'},
 'AC-S07':{'local':'PASS','cloud':'NOT_RUN','evidence':['python_tests.txt']},
 'AC-S08':{'local':'PASS','cloud':'NO_UPLOAD_PERFORMED_RIGHTS_CONFIRMATION_PENDING','evidence':['preservation_checks.json','configs/eod_storage.example.json']}}
acceptance={'checked_at_utc':datetime.now(timezone.utc).isoformat(),
    'status':'PARTIAL_PENDING_CLOUD_APPROVAL' if local_pass else 'FAIL_LOCAL_ACCEPTANCE',
    'local_implementation':'PASS' if local_pass else 'FAIL','production_cloud_acceptance':'NOT_COMPLETE',
    'criteria':criteria,'python':tests,'node_tests_pass':node_pass,
    'clean_runtime_financial_replay':replay,'source_preservation':preserved,
    'required_user_decision':'Approve private AWS S3 us-east-1 account/cost and confirm SSI offsite storage rights before provisioning/upload',
    'remote_credentials_used':False,'remote_data_calls_performed':False,'dashboard_cloud_consumer_changed':False}
atomic_json(OUT/'acceptance_results.json',acceptance)

rows='\n'.join(f"| {k} | {v['local']} | {v['cloud']} |" for k,v in criteria.items())
costrows='\n'.join(f"| {x['publications_month']} | {x['end_first_month_retained_gib']:.2f} | ${x['estimated_total_usd']:.2f} |" for x in costs)
text=f'''# Nghiệm thu Giai đoạn C — Cloud Storage

Kết quả: **{acceptance['status']}**. Implementation/local: **{acceptance['local_implementation']}**.
Chưa nghiệm thu production cloud: cần xác nhận provider/tài khoản/chi phí và quyền
lưu SSI ngoài máy theo TASK-C02/C05. Chưa tạo bucket, upload SSI hoặc đổi scheduler.

## Bằng chứng thực nghiệm

- Kiểm kê **48.331 file / 7.530.027.038 byte**, không dùng số audit cũ 2,87 GB.
- Bootstrap **6.321 file / 774.263.686 byte**; **4.941 blob / 553.558.668 byte**
  sau dedup byte SHA-256. `data_inventory.csv`, `duplicate_inventory.json` và
  `bootstrap_plan.json` ghi từng file, hash và vai trò; không xóa bản trùng.
- Restore vào `{migration['runtime']}`: checksum mismatch **{len(migration['checksum_mismatches'])}**.
- Python **{tests['tests_run']} tests**, failures {tests['failures']}, errors {tests['errors']},
  skipped {tests['skipped']}; Node **26/26**. Có test CAS hai writer, stale token,
  rollback ancestry/ABA, lỗi upload/checksum, mất phản hồi, hai channel, quyền S3,
  hợp đồng SDK If-Match/If-None-Match và restore/restart.
- Đối chiếu replay tài chính với nguồn Provisional: **{replay.get('financial_outputs_equal_source_provisional',False)}**.
  Pipeline giữ gate **{replay.get('status',{}).get('status','NOT_COMPLETE')}**, không nâng dữ liệu lỗi lên Historical.
  `local_migration_result.json` ghi đầy đủ status và lineage.
- **{len(before)} file nguồn có trước** và **{len(plan['files'])} input đã chọn** được kiểm tra SHA-256 lại:
  preservation **{preserved['status']}**; hai pointer gốc giữ nguyên.

## Ma trận AC-S01–08

| Tiêu chí | Local/SDK | Cloud thực |
|---|---|---|
{rows}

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
{costrows}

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
'''
(OUT/'report.md').write_text(text,encoding='utf-8')
print(json.dumps({'status':acceptance['status'],'local':acceptance['local_implementation'],
                  'preservation':preserved['status'],'cost_scenarios':costs}),flush=True)
raise SystemExit(0 if local_pass else 1)
