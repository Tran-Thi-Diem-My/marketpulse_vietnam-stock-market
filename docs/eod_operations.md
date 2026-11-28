# Cloud Deployment, Recovery and Known Limitations

Google Drive API is the selected primary private object store. Use the existing personal
400 GB account through OAuth (`GDRIVE_FOLDER_ID`, `GDRIVE_CLIENT_ID`,
`GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`). Empty variable names are in
`.env.example`; real values stay in local `.env` or GitHub Actions Secrets. Never put
tokens into source, manifests, screenshots or command lines. The configured OAuth Drive
scope is broader than one folder; folder confinement in this application is not an
account-level security boundary.

A service account needs a Shared Drive or an appropriate delegated human identity;
merely sharing a personal My Drive folder as Editor does not provide its own storage
quota. See [Google's storage quota guidance](https://developers.google.com/workspace/drive/api/guides/handle-errors#storagequotaexceeded).
No additional paid storage provider was created in Stage F.

GitHub uses `.github/workflows/daily_eod.yml` and locked EOD/storage/WebSocket dependencies.
Its selected regression suite is smaller than the full local Stage F suite. Follow the
[Actions guide](github_actions_daily_eod.md) for setup. Keep workflow execution success,
Provisional publication success and Verified publication success separate. A successful
run can legitimately withhold Verified publication.

Read-only local refresh:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/sync_cloud_to_dashboard.py --help
.venv\Scripts\python.exe -X utf8 scripts/verify_stage_f_real_data.py --cloud-readonly
```

The second command restores into `.tmp/` and verifies actual cloud bytes. It performs
no SSI request or remote data write. Run before deleting local caches. A same-ID cache
is rechecked; corrupt existing files fail closed. Missing bootstrap outputs may be
hydrated from immutable channel bundles. Quarantine evidence may only be recovered
from a producer output with the exact expected SHA. No active pointer is advanced until
its channel contract passes. Channel errors are independent and reported as partial
sync if another channel succeeds. Last successful releases remain available on failure.

Rollback uses immutable channel revisions and ETag compare-and-swap; first inspect the
target revision, hashes and producer contract in an isolated runtime. Production
rollback is an operational change, not a regression test. Stage F tests rollback using
isolated stores and did not roll back production channel heads. Preserve raw,
checkpoint, ledger and quality evidence when investigating a failure.

Known limitations and evidence boundaries:

- Historical remains 17/11/2026 with the legacy BNW disclosure. Provisional through
  27/11 has incomplete coverage; official Market Regime is blocked. No all-market
  realtime claim is made from the 20-stock trial.
- Actual production cloud publication is evidenced by the Stage E run. Stage F now has
  409/409 Python tests, three live SSI smoke requests and read-only real-cloud restore
  on Linux at commit `44e80157c88e71cbed436215edc29721e25e6f50`,
  [run 46103353244](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/46103353244).
  This is an isolated acceptance branch; `main` and production schedules are unchanged.
- The cloud runner lease is 3,600 seconds versus a 45-minute job timeout. There is no
  lease heartbeat or cross-channel atomic transaction. Drive initial-create contention
  has no live multi-publisher stress-test evidence; CAS/lease tests use isolated stores.
- GitHub schedule execution can be delayed and requires the workflow on the default
  branch. [GitHub schedule semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
  do not guarantee an exact 07:30 start.
- The Linux runner has no dependency on a laptop drive letter. A physical laptop-off
  trial was not performed in Stage F. A local Dashboard still needs its local server.
- Existing Windows collector and backup schedules are preserved. Publication needs a
  coordinated single-writer rollout; Stage F did not toggle scheduled tasks.
- Retention is not a quota cap. Monitor Drive capacity, refresh-token validity,
  restore duration, failed/cooldown sessions and three publication-success flags.
- `requirements-eod-lock.txt` includes version ranges for dotenv/tzdata. It is not a
  hash-locked environment. The production frontend build has a >500 kB chunk warning.

Test commands, unique counts, before/after defects and real/fixture evidence are in the
[Stage F technical acceptance report](../report/eod_stageF_acceptance_20261127/report.md).
TASK-F04 (end-term presentation and video) is excluded.

## Kiểm thử khi laptop tắt: thao tác và bằng chứng

Chỉ thực hiện sau khi nghiệm thu Linux của commit F cần thử đã PASS. Nhánh nghiệm thu
là `stage-f/linux-acceptance-20261128`; nhánh `main` và lịch production chưa được thay
bằng nhánh này. Muốn kiểm thử đúng mã F khi chưa merge, dùng **Daily EOD Market Analytics
Pipeline** có sẵn, chạy tay từ điện thoại và chọn nhánh F. Không dùng lượt fixture
**Stage F Linux Acceptance** để chứng minh công bố EOD production khi máy tắt.

1. Trước khi tắt, đăng nhập GitHub và Google Drive trên điện thoại. Mở
   [workflow Daily EOD](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/workflows/daily_eod.yml).
   Kiểm tra `Run workflow` có nhánh F và input `mode`. Ghi lại Historical/Provisional
   release ID hiện tại. Chọn một ngày giao dịch có phiên mới cần thu.
2. Sau mốc sẵn sàng 16:30, ví dụ tắt máy lúc 16:50 và chạy tay lúc 17:00, trước lịch
   17:30. Tránh phiên đã được một run khác thu xong. Windows chọn **Shut down**, không
   Sleep/đóng nắp; giữ máy tắt tới sau khi GitHub báo run kết thúc.
3. Trên điện thoại: Actions → Daily EOD Market Analytics Pipeline → Run workflow →
   Branch `stage-f/linux-acceptance-20261128` → mode `cloud-run` → Run workflow.
   Mở run vừa tạo, kiểm tra commit SHA đúng bản đã PASS Linux. Chụp màn hình lúc chạy
   và lúc hoàn tất, sao chép URL run. Có thể dùng trình duyệt chế độ desktop nếu menu
   mobile không hiện đầy đủ. [Hướng dẫn chạy tay chính thức](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).
4. Trong Summary/log/artifact `eod-execution-evidence-<run_id>`, kiểm tra:
   `runner_environment=github-hosted`, `runner_os=Linux`, `workflow_execution_success=true`,
   đúng `expected_trading_date`, `api_request_count>0`, và có release mới được công bố.
   `provisional_publication_success=true` là hợp lệ; `verified_publication_success=false`
   không phải lỗi khi gate giữ Historical. Nếu NO_OP/NOT_DUE, không có gọi SSI hoặc
   không công bố được release mới, ghi đúng kết quả và chưa đánh dấu đạt toàn chu trình.
5. Bật lại laptop sau giờ kết thúc run, mở Dashboard như thường dùng. Từ PowerShell ở
   root dự án chạy:

   ```powershell
   .venv\Scripts\python.exe -X utf8 scripts/sync_cloud_to_dashboard.py
   ```

   Kết quả cần `SYNCED` hoặc `UP_TO_DATE`, `connected=true`, `channel_errors={}` và
   release ID khớp run. Nếu `CLOUD_ERROR_RETAINED_LOCAL`, Dashboard có thể vẫn mở được
   nhưng lượt đồng bộ chưa đạt. Không chạy `sync_daily_ohlcv.py` để che việc cloud chưa
   thu xong. Consumer kiểm tra checksum trước khi chấp nhận release.
6. Refresh Dashboard: kiểm tra ngày Provisional, phạm vi HOSE/HNX/UPCOM/ALL, release ID,
   coverage và các giá trị BLOCKED vẫn null. Historical chỉ đổi nếu run thật vượt gate;
   không yêu cầu ngày Historical phải trùng Provisional. Lưu ảnh màn hình và JSON run.
7. Để bổ sung mốc tắt/bật máy, xuất sự kiện Windows từ PowerShell sau khi bật lại:

   ```powershell
   Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-General'; Id=12,13; StartTime=(Get-Date).AddDays(-2)} |
     Select-Object TimeCreated, Id, ProviderName |
     Export-Csv -LiteralPath report/eod_stageF_acceptance_20261127/laptop_power_events.csv -NoTypeInformation -Encoding UTF8
   ```

   Đây là bằng chứng hỗ trợ; nếu log không khả dụng, giữ ảnh điện thoại và ghi nhận
   thời điểm thao tác thực, không tự tạo log. Khoảng tắt/bật phải bao trùm toàn bộ run.

Gửi lại URL run, giờ tắt/bật và ảnh Dashboard; người nghiệm thu đối chiếu receipt,
producer SHA, channel heads và local pointers rồi mới đổi điều kiện laptop-off thành
PASS. Chỉ nhìn dấu tick xanh của workflow chưa đủ. Dashboard local không truy cập được
khi laptop tắt là hành vi bình thường; trong khoảng đó kiểm tra trên GitHub/Drive.
