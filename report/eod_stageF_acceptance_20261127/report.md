# Nghiệm thu kỹ thuật Giai đoạn F — F01, F02, F03

Phạm vi theo yêu cầu: tiếp tục sau D/E; **không thực hiện TASK-F04** (báo cáo cuối kỳ/video).
Đây là hồ sơ kiểm thử kỹ thuật F01/F03. Thư mục giữ ngày bắt đầu 27/11; thời gian máy
và UTC thực của từng lần chạy nằm trong các JSON/log, không chỉnh lại ngày bằng chứng.

| Task | Kết quả | Bằng chứng |
|---|---|---|
| F01 — Regression | **PASS Windows; Python PASS trên Linux** | [python.json](python.json), [Linux](linux/python.json), [node.log](node.log), [browser.json](browser.json), [lint.log](lint.log), [build.log](build.log) |
| F02 — End-to-end | **PARTIAL** | [ma trận](e2e_matrix.json), [chu kỳ cô lập](e2e_cycles.json), [cloud thực chỉ đọc](real_data_evidence.json) |
| F03 — Tài liệu | **PASS** | README, env example, dependency constraints và bộ tài liệu liên kết bên dưới |
| F04 | **EXCLUDED** | Không tạo báo cáo cuối kỳ/video |

F02 hiện chỉ còn **kiểm thử tắt laptop vật lý**. Theo yêu cầu tiếp theo ngày 28/11,
bản F đã được đẩy lên nhánh nghiệm thu riêng và chạy Linux thành công. Không merge
`main`, không công bố/rollback dữ liệu production hoặc đổi lịch Windows.

## Bổ sung Linux ngày 28/11/2026

- Commit **`44e80157c88e71cbed436215edc29721e25e6f50`**, nhánh
  `stage-f/linux-acceptance-20261128`, [run 46103353244](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/46103353244),
  job `140850534064`: **success**.
- **409 test ID riêng biệt PASS**, 0 failure/error/skip, fixture multi-cycle PASS;
  ba request SSI smoke thực và restore Google Drive thực **9.499 file** PASS.
  Công bố/rollback trong test dùng store cô lập; cloud production chỉ đọc.
- [Receipt ràng buộc SHA/run](linux/linux_receipt.json), [Python](linux/python.json),
  [E2E](linux/linux_e2e_cycles.json), [Drive thực](linux/real_data_evidence.json),
  [đối chiếu source](linux_source_comparison.json), [job steps](linux_github_job.json).
  Hash source khớp bản local sau chuẩn hóa CRLF→LF; không chuẩn hóa bytes dữ liệu giá.
- Run đầu `46103039564` lỗi vì một test cũ đọc acceptance.json trong raw journal
  riêng trên laptop. Đã sửa test dùng fixture hợp đồng và kiểm tra lần lượt cả tám
  tiêu chí PARTIAL phải bị chặn; không sửa production gate hoặc tải journal lên GitHub.
  Run sau đạt toàn bộ 409 test. Artifact thất bại được giữ riêng để truy vết.
- Snapshot nhánh gồm source F và các phụ thuộc local đã kiểm thử trước đó chưa có trên
  `main`; [danh sách chuẩn bị](linux_source_snapshot.json). Không có `.env` hoặc raw,
  đã quét credential thực trước khi đẩy. Một file danh sách VN100 phục vụ test được
  đưa vào; collector 20 mã trên laptop và cấu hình kích hoạt vẫn giữ nguyên.
- Nhánh `main` vẫn ở `3a7900ae765a8c660744ede8c41942ef938077ba`. Để thử đúng F khi
  laptop tắt, chạy tay **Daily EOD Market Analytics Pipeline**, chọn nhánh F và mode
  `cloud-run` trên điện thoại; xem [quy trình](../../docs/eod_operations.md#kiểm-thử-khi-laptop-tắt-thao-tác-và-bằng-chứng)
  và [mẫu ghi nhận chưa chạy](laptop_off_template.json).

## 1. Kiểm thử cuối cùng

- Python: **409 test ID riêng biệt**, 0 failure, 0 error, 0 skip; 441,59 giây.
  Bao gồm collection/replay, ledger, calendar/backfill, chuẩn hóa Windows/Linux,
  availability, coverage, quarantine, scoped gates, indicators/regime, Provisional,
  storage/consumer, dynamic subscription và VN-Index. Danh sách ID/module nằm trong
  [python.json](python.json). Không cộng lại các lần chạy trước hoặc các subcase.
- Node: **26/26 PASS**, 0 skip. Playwright/Edge: **13/13 PASS**, 0 flaky, 0 skip;
  kiểm tra Historical/Provisional, preview 18–19/11, bốn phạm vi, benchmark ALL,
  giải thích regime, biểu đồ kỹ thuật và mobile.
- TypeScript lint PASS; Vite production build PASS. Còn cảnh báo chunk JS **507,27 kB**;
  chưa tối ưu bundle trong giai đoạn này.
- Ảnh kiểm chứng: [mobile](screenshots/mobile-eod.png),
  [preview 19/11](screenshots/eod-preview-desktop.png),
  [Provisional](screenshots/provisional-analytics.png).
- Bộ Python chặn kết nối mạng ngoài loopback và chặn ghi vào `data/` thật trong tiến
  trình kiểm thử. Fixture nằm trong thư mục tạm; guard không được tuyên bố bao phủ mọi
  subprocess. Browser chạy cổng 3317, `reuseExistingServer=false`, tắt tự thu RSS và
  cloud autosync. Không dùng server Dashboard đang vận hành để chạy test.

Lệnh tái lập từ root (PowerShell):

```powershell
.venv\Scripts\python.exe -X utf8 scripts/run_stage_f_acceptance.py python
Push-Location Dashboard
npm.cmd test
npm.cmd run lint
npm.cmd run build
$env:VIETPULSE_TEST_PORT='3317'
npm.cmd run test:e2e -- --reporter=json
Pop-Location
```

Để đối chiếu cloud thực mà không publish:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/verify_stage_f_real_data.py --cloud-readonly
```

`scripts/finalize_stage_f_acceptance.py` tổng hợp các file bằng chứng đã lưu, kiểm tra
baseline bảo toàn và sinh [verification.json](verification.json). Không chạy lại
`snapshot` để ghi đè `before.json` của lượt kiểm tra này.

## 2. Lỗi tìm thấy và bản sửa

1. Consumer từng tin release ID không đổi mà bỏ qua checksum; chưa ràng buộc đầy đủ
   channel/producer SHA và có thể nhận release ID không an toàn. Nay kiểm tra lại
   metadata, mọi file đã lưu và producer contract trước khi báo UP_TO_DATE/chuyển kênh.
2. Lỗi một kênh có thể ngăn kênh còn lại hoặc báo sai rằng không có lần chuyển nào.
   Nay xử lý độc lập, báo `PARTIAL_SYNC_RETAINED_LOCAL`, giữ kết quả thành công và không
   đưa nội dung exception có thể chứa credential vào thông báo công khai.
3. Cold bootstrap thực thiếu **10 artifact biểu đồ** mà Historical manifest vẫn khai
   báo; thiếu thêm file candidate làm bằng chứng quarantine. Nay đóng gói PNG/SVG/HTML
   và evidence closure; runtime mới có thể bổ sung file thiếu từ bundle bất biến.
   File đã tồn tại nhưng sai hash bị từ chối. Candidate evidence chỉ được phục hồi từ
   output có **đúng SHA nguồn**, không tính lại hay tự tạo giá.
4. Cloud runner chưa thực sự overlay active channels sau bootstrap. Đã bổ sung bước
   hydrate/validate trước khi lập kế hoạch. Lease cloud tăng 1.800 → **3.600 giây** để
   dài hơn job timeout 45 phút; không đổi retry tài chính, ngưỡng hay công thức.
5. Windows có PermissionError nhất thời khi rename thư mục restore. Bổ sung retry có
   giới hạn; không ghi đè thư mục đích. Đã kiểm thử lỗi được tiêm và khôi phục thực.
6. Preview chọn candidate mới nhất dù người dùng yêu cầu phiên 19/11. Đã chọn candidate
   theo phiên yêu cầu và tổng hợp danh sách phiên có thể xem. UNKNOWN vẫn có giá null;
   không kéo dữ liệu tương lai vào biểu đồ. Sửa tràn chiều ngang panel Provisional trên
   mobile; cập nhật test bám release hiện hành thay vì ngày Provisional cũ cố định.

Kiểm thử mới: 10 consumer safety cases trong
`tests/test_cloud_consumer_safety.py`, hai regression preview bổ sung. Bằng chứng trước
bản sửa: [consumer](consumer_before_fixes.log), [browser](browser_before_fixes.json).
`python_before_final.*` ghi lần chạy gặp ImportError do sửa module khi tiến trình đã
load phiên bản cũ; lần đầy đủ cuối 409 test đã thay thế kết quả đó. File
`real_data_before_fix_error.json` là lỗi cold restore trước khi sửa evidence closure,
không phải kết quả hiện hành.

## 3. Ma trận end-to-end và cấp bằng chứng

| Tiêu chí | Đã kiểm chứng | Cấp bằng chứng |
|---|---|---|
| Phiên thiếu mới nhất/giữa chuỗi | Phát hiện và backfill, downstream MA5/A-D/regime được tính lại | Fixture; test ID trong ma trận |
| Ngày nghỉ/07:30 | Phân biệt ngày nghỉ, cutoff buổi sáng chỉ tới phiên đã đóng | Fixture timing + backfill integration test |
| NO_OP/retry | 0 cuộc gọi SSI khi không cần; cooldown và budget ngăn retry vô hạn | Fixture multi-cycle + ledger tests |
| Hai kênh độc lập | Provisional có thể thành công khi Historical bị giữ; failure không ghi đè Historical | Fixture + pointer thực không đổi |
| Restore | Bootstrap thực 9.499 file, **1.194.562.125 byte**, SHA-256 được kiểm tra; hydrate đủ output | Google Drive thực, read-only |
| Publication | Nhiều chu kỳ runner tạm, dữ liệu còn sau khi xóa runtime fixture | LocalObjectStore cô lập |
| Publication cloud thực | Run Linux E thành công; Provisional đến 27/11, Verified false | Bằng chứng E có sẵn, kiểm tra GitHub chỉ đọc |
| Rollback/CAS | Ancestry, stale writer, ABA, upload failure, response loss | Store cô lập/SDK mocks; không rollback production |
| Dashboard sync | Checksum/policy, lỗi từng kênh, cache hỏng, bốn phạm vi, preview và mobile | Fixture consumer + browser dữ liệu lưu thực |
| Laptop tắt | Hosted runner không dùng G:; cloud restore chạy runtime sạch | Kiến trúc + run E; chưa thử tắt máy vật lý ở F |
| Credentials | Không echo token trong lỗi; factory đóng ghi remote khi chưa được cho phép | Fault injection + kiểm tra source; không phải pentest |
| VN-Index | Protocol/reconnect/journal/restart/lock tests đạt, code collector giữ hash | Full suite + preservation |

[e2e_cycles.json](e2e_cycles.json) ghi rõ OS **Windows**, dù tên CLI là
`linux-acceptance`; cờ `ac_l04_linux_full_pipeline_verified` ở lượt này là **false**.
Fixture và mock phục vụ kiểm thử; không được dùng làm dữ liệu giá xuất bản.

Run E [46029289868](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/46029289868)
đã có 204 selected tests trên Linux, 3.060 request SSI. Đây là mốc trước F, không cộng
vào 409 test hiện tại. Workflow hiện diện trên `main`; job E success được kiểm tra lại
chỉ đọc trong [github_readonly_evidence.json](github_readonly_evidence.json).

## 4. Đối chiếu dữ liệu thực

Historical: `all_vnindex_confirmed_ea470857f4`, qua 17/11; producer SHA
`ef67a6ce950957cc54d40947a901af42272db9f4736b9096aac68f898fd4b9ee`.
Legacy migration không xóa cảnh báo BNW 14/04/2026.

Provisional: `prov_2026-11-18_2026-11-27_a7d1838f2b_e775254f`, producer SHA
`60eed364503208916f45d83f530a563fc0c3cb8e6e860fe351894c5a27c384e4`.
Các phiên 18, 19, 20, 23, 25, 26, 27/11 được giữ độc lập với Historical.

- Kiểm tra **1.028 dòng indicator**, invariant A+D+U và tính lại Net Breadth: PASS.
- Bảy phiên × bốn phạm vi × mười gate: **196 PROVISIONAL / 84 BLOCKED**.
  Không nhầm với tổng gate toàn bảng lịch sử 7.182/3.098.
- Quality artifact checksums và quarantine source references: PASS sau phục hồi
  file candidate dẫn xuất bằng bytes trùng SHA.
- Official Market Regime vẫn **null / INDETERMINATE (BLOCKED)**; MA5 và A/D Line null.
- Lượt Windows ban đầu: **0 request SSI mới, 0 ghi dữ liệu cloud, 0 thay active pointer production**.
  Lượt Linux bổ sung có ba request SSI smoke; cloud production vẫn chỉ đọc.

## 5. Bảo toàn và tài liệu

[preservation.json](preservation.json): 46.229 file dữ liệu thu thập không đổi
**kích thước/mtime**, không thêm/xóa trong các gốc đã theo dõi. Đây không phải phép hash
toàn bộ raw. Module indicators/classifier, toàn bộ `src/intraday`, cấu hình lịch/thu thập
và hai active pointer không đổi SHA so với baseline đầu F. Bộ kiểm tra không xóa các
thay đổi A–E có sẵn trong workspace. Một file candidate evidence dẫn xuất bị thiếu đã
được phục hồi từ output cùng SHA; không sửa raw nguồn.

Tài liệu cập nhật: [README](../../README.md), [env example](../../.env.example),
[dependency constraints](../../requirements-eod-lock.txt),
[architecture/data flow](../../docs/system_architecture.md),
[dictionary/ledger schema](../../docs/data_dictionary.md),
[coverage/publication](../../docs/eod_quality_policies.md),
[cloud deployment và known limitations](../../docs/eod_operations.md),
[GitHub Actions](../../docs/github_actions_daily_eod.md).

Điều kiện còn thiếu để đóng F02 đầy đủ: lưu và đối chiếu bằng chứng kiểm thử laptop
tắt bao trùm toàn run thu thập/công bố, sau đó Dashboard đồng bộ đúng release và SHA.
Không coi F02 là PASS toàn phần trước khi có bằng chứng này. Phần Windows ở các mục
trên mô tả lượt ban đầu; ba request SSI mới nằm trong lượt Linux bổ sung.
