# Audit Repository & SSI trên GitHub Actions — 25/11/2026

Phạm vi: giai đoạn audit và phép thử kết nối, chưa triển khai lại pipeline EOD, chưa sửa mã nguồn ứng dụng, chưa thay công thức hoặc can thiệp collector WebSocket. Bản workflow chẩn đoán được chuẩn bị riêng, không checkout ứng dụng và không công bố dữ liệu.

## Kết quả rà soát

| Thành phần | Có thể tái sử dụng | Bằng chứng |
|---|---|---|
| Xác thực / REST | `DailySSI` dùng CachedSSI, token lock, throttle, retry/backoff, xử lý 401/429/5xx, log HTTP loại bỏ payload | `src/eod_sync/client.py`, `src/eod_history.py` |
| Thu thập | Catalog 3 sàn, MasterData, OHLC, SecuritiesSummary và chỉ số; checkpoint từng request/per-symbol | `src/eod_sync/collect.py` |
| Điều phối | CLI, collect-only, replay, refresh lịch sử tường minh, run bất biến và status | `scripts/sync_daily_ohlcv.py` |
| Calendar / lock | UTC+7, cutoff 15:05, bounded calendar, lock Windows và Linux | `src/eod_sync/core.py` |
| Kiểm định | Cặp OHLC/Summary, giá/volume/value, duplicate/conflict, ngày/sàn, universe, lịch chỉ số | `src/eod_sync/pipeline.py` |
| Chỉ báo | Tám chỉ báo trong yêu cầu và Return Dispersion hiện có; giữ MA5 và A/D toàn chuỗi | `src/market_indicators.py` |
| Phân loại | Giữ config, kiểm tra lịch sử MA20/phân vị, ALL benchmark VN-Index tham chiếu HOSE | `src/market_regime_classifier.py`, `configs/market_regime.json` |
| Công bố | Candidate → release, một active pointer atomic, giữ lịch sử và raw manifest | `src/eod_sync/pipeline.py`, `src/eod_active.py` |
| Dashboard | Đọc release cục bộ qua Python subprocess; signature cache chứa active pointer; sync-status polling | `Dashboard/localData.ts`, `Dashboard/server.ts` |
| Lịch hiện hành | Windows Task Scheduler 16:30, cần máy bật và tài khoản đăng nhập | `scripts/run_daily_ohlcv_sync.ps1`, `docs/daily_ohlcv_sync.md` |

Endpoint đang dùng: `/api/v3/auth/token`, `/api/v3/data/securitiesByBoard`, `/api/v3/data/masterdata`, `/api/v3/data/ohlc`, `/api/v3/data/securitiesSummary`. Token Market Data không dùng OTP hoặc API đặt lệnh. Client cũ `src/ssi_api.py` có in response lỗi và chưa có retry tương đương DailySSI; không chọn client này làm client cloud mặc định.

## Những điểm cần xử lý trước triển khai cloud

1. **Chưa có workflow/Secrets/run:** kiểm tra GitHub API xác nhận Actions bật, 0 workflow, 0 repository secret, 0 run trước phép thử. Repository private, default branch `main`.
2. **Bootstrap/lưu bền:** Git chỉ theo dõi `data/.gitkeep`; `.gitignore` loại dữ liệu. Checkout runner mới không có historical panel, stock_universe, raw master hoặc active release mà pipeline cần. Actions artifact/cache đơn lẻ chưa phải kho dữ liệu dài hạn/dashboard distribution. Cần thiết kế private object storage hoặc cơ sở dữ liệu, restore bootstrap, version manifest và cơ chế dashboard tải bản công bố. Không mặc định commit raw vào Git.
3. **Backfill lỗ giữa chuỗi:** CLI đang suy start bằng `max(tradingDate)+1`, không quét mọi phiên/sàn/trạng thái giữa chuỗi đã có. Điều này chưa đáp ứng đầy đủ FR-02/04 và AC-EOD-06; cần session ledger/manifest của từng phiên trước khi nâng cấp điều phối.
4. **Tính khả chuyển Linux:** active pointer hiện lưu đường dẫn với dấu `\\` từ Windows. `Path` trên Linux không coi dấu này là separator. Khi phục hồi cloud cần chuẩn hóa đường dẫn/manifest tương thích, kiểm tra cả reference tới raw và tránh phụ thuộc absolute path ổ D:. Chưa sửa file hiện hành.
5. **Lịch giao dịch hữu hạn:** calendar chỉ 16–30/11/2026 và fail closed ngoài phạm vi. Không được giả lập toàn bộ weekdays hoặc tự suy nghỉ từ API rỗng. Ngày 24/11 được khai báo nghỉ, có thông báo HNX được search xác nhận; không coi 24/11 là lỗ dữ liệu phải backfill chỉ vì ví dụ đề bài. Cần thêm lịch đã xác minh sau 30/11.
6. **Khung chạy:** `--scheduled` từ chối chạy trước 16:30 Việt Nam. Dùng nguyên lệnh này cho cron 07:30 sẽ chỉ NOT_DUE. Cần tách scheduler/cloud invocation khỏi guard giờ thu hiện tại. Cron UTC dự kiến: 10:30, 13:30, 00:30; chưa cài lịch tự động trong audit.
7. **Đồng thời đa máy:** local flock/msvcrt chỉ bảo vệ một filesystem. Workflow concurrency cần thêm; nếu cả Windows task và cloud được quyền publish cùng kho, phải có lock/lease hoặc conditional manifest update tại kho lưu trữ, không chỉ Actions concurrency.
8. **Trạng thái:** hiện có SYNCING/ERROR thay vì UPDATING/FAILED và chưa có PENDING công bố nguồn riêng. Cần adapter trạng thái tương thích dashboard; không thay ngưỡng chất lượng để ép UP_TO_DATE.
9. **Dữ liệu chưa đạt:** active release vẫn xác nhận đến 17/11; có các candidate/run về sau chưa công bố. Một lần chạy Windows EOD đang SYNCING khi audit bắt đầu, không bị dừng hoặc chạy chồng để kiểm tra. Các blocker lịch sử như invalid retained candle/empty unresolved phải được xử lý bằng bằng chứng, không sửa giá suy đoán hoặc hạ gate.
10. **Phiên bản nguồn:** working tree có các sửa đổi/untracked từ công việc trước. Không push cả workspace lên main. CI cần chốt commit có kiểm thử, phân biệt source đã ở GitHub với source mới chỉ ở máy.
11. **Dependencies:** requirements Python chính chưa pin đầy đủ; dashboard có package lock. Cloud cần lock/constraints phù hợp. Linux paths, timezone và bootstrap cần kiểm thử trên runner thực.
12. **Quyền dùng dữ liệu:** repo private không tự thay thế điều khoản SSI. Chọn phạm vi lưu và quyền truy cập storage trước khi phân phối dữ liệu; phép thử chỉ xuất status/count/date, không upload payload giá hoặc credentials.

## Phép thử SSI trên runner

Workflow chuẩn bị: `ssi-connectivity-audit.yml`, nhánh dự kiến `audit/ssi-connectivity-20261125`, `ubuntu-24.04`, timeout 8 phút, `contents: read`, concurrency riêng. Chỉ stdlib Python; không checkout, không action bên thứ ba, không EOD build/publish, không giao dịch hoặc WebSocket. Kiểm tra DNS/TLS, auth và sample các endpoint nêu trên, có mẫu lịch sử 17/11 và mẫu ngày 25/11. Current-date empty không được suy thành đầy đủ EOD. Lấy 1 page/sample để kiểm tra quyền, không chứng nhận completeness toàn thị trường.

Kết quả cần tách: runner thực có chạy hay không; DNS/TLS; auth; HTTP permission từng endpoint; sample lịch sử; khả dụng sample hiện tại; IP policy cho các lần chạy sau. Không kết luận 403 chắc chắn do IP nếu chưa có bằng chứng từ SSI. IP runner động có thể thay đổi; một lần PASS chỉ chứng minh runner đó tại thời điểm đó.

**Trạng thái Secrets:** ban đầu automatic approval review chặn yêu cầu gửi hai giá trị từ `.env` vào GitHub vì cần sự cho phép trực tiếp. Người dùng sau đó đã phê duyệt đúng `SSI_API_KEY`, `SSI_API_SECRET` và repository nhận. Hai Secrets đã được mã hóa bằng public key sealed box của GitHub và tạo thành công (HTTP 201); không đưa credential vào workflow hoặc log. Kiểm tra log đã tải về không tìm thấy hai giá trị thực.

## Kết quả runner thực: PASS_CONNECTIVITY_ONLY

- [Run 45588090265](https://github.com/Tran-Thi-Diem-My/marketpulse_vietnam-stock-market/actions/runs/45588090265), kết luận `success`, ngày 25/11 lúc 16:43 giờ Việt Nam.
- Runner GitHub-hosted, Ubuntu 24.04.5, Azure Central US; không phải laptop hoặc self-hosted runner.
- Commit chẩn đoán: `21e59bbe54784da417863daf3097898c4921bc10`, nhánh `audit/ssi-connectivity-20261125`.
- Chỉ thêm `.github/workflows/ssi-connectivity-audit.yml` trên nhánh đó. Main vẫn `b474c7a3e17259eeb94079371da8ada34bc8d8aa`.
- 15 kiểm tra đều PASS; auth và 11 GET dữ liệu đều HTTP 200. TLS 1.3.

| Kiểm tra | Bằng chứng quan sát |
|---|---|
| Catalog HOSE/HNX/UPCOM | 942 / 421 / 846 instrument rows; không coi toàn bộ là cổ phiếu Stock |
| MasterData 25/11 | 10 row trong một page sample |
| OHLC FPT 17/11 và 25/11 | Mỗi ngày 1 row |
| Summary FPT 17/11 và 25/11 | Mỗi ngày 1 row |
| Summary VNINDEX/HNXINDEX/UPCOMINDEX 17/11 | Mỗi chỉ số 1 row |

Không ghi payload giá. Những row/count này chỉ chứng minh sample đọc được, không xác nhận đủ toàn thị trường. Runner hiện tại không bị chặn truy cập SSI trong phép thử; không suy diễn mọi IP động của các runner sau đều được cho phép.

Kết quả local: 81/81 test EOD/history/preview/Market Regime/dashboard-data đạt. 273 file nguồn ứng dụng được hash trước/sau không thay đổi, không sửa công thức hay WebSocket. EOD data hiện chiếm khoảng 2,87 GB trong `data/eod_sync`, thêm khoảng 290 MB processed legacy và 32 MB raw legacy: cần cơ chế lưu bền phù hợp, không đẩy toàn bộ vào repository theo mặc định.

File bằng chứng: `cloud_probe_result.json`, `cloud_run_final.json`, `cloud_job.log`, `cloud_setup.json`, `integrity_and_security.json`, `existing_tests.json`, `repository_inventory.json`.

Nguồn tham khảo:

- [SSI — Tổng quan API](https://developers.ssi.com.vn/docs/getting-started/overview)
- [GitHub — Actions Secrets API](https://docs.github.com/en/rest/actions/secrets)
- [GitHub — Hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
- [HNX — nghỉ giao dịch 24/11/2026](https://knowledge.hnx.vn/vi-vn/chi-tiet-lich-nghi-gd-60023839.html?_page=1) — kết quả search primary xác nhận ngày nghỉ; open trang bị timeout trong phiên audit.

## Phạm vi nghiệm thu của giai đoạn này

Audit không đánh dấu AC-EOD-01…20 của toàn hệ thống là PASS. Các unit test hiện có chỉ chứng minh các phần đã kiểm thử; phần phát hiện lỗ giữa chuỗi, lưu cloud bền vững, tự động hóa khi laptop tắt và đồng bộ cloud→dashboard chưa triển khai. Kết quả cloud probe có runner/run URL và log riêng mới được coi là bằng chứng kết nối từ GitHub; thành công SSI trên laptop không thay thế bằng chứng này.

Đề xuất tái sử dụng các module hiện có; bổ sung session ledger, storage adapter, normalized manifests và workflow điều phối sau khi chốt kết quả probe. Giữ nguyên công thức/threshold và collector VN-Index.

## Cấu trúc dự kiến cho các giai đoạn tiếp theo, chưa triển khai

- Mở rộng `src/eod_sync/core.py` và `scripts/sync_daily_ohlcv.py`: session ledger, phát hiện missing/incomplete giữa chuỗi, no-op đúng nghĩa, bỏ phụ thuộc guard lịch Windows khi chạy cron cloud.
- Giữ `src/eod_sync/client.py`, `collect.py`, `pipeline.py` làm luồng chính; thêm kế hoạch incremental và metadata, không tạo lại một bộ client/compute_indicators khác.
- Thêm một adapter lưu trữ riêng sau khi chọn kho private, hỗ trợ restore bootstrap/raw/checkpoints, upload release bất biến và conditional active-manifest update. Lưu object key POSIX, hỗ trợ đọc path Windows cũ an toàn.
- Thêm `.github/workflows/daily_eod.yml` ở giai đoạn triển khai, với schedule/dispatch, concurrency và quyền tối thiểu; không nâng workflow probe hiện tại thành EOD publish ngoài phạm vi audit.
- Mở rộng bộ `tests/test_daily_ohlcv_sync.py` hiện có với lỗ giữa chuỗi, restore runner sạch Linux, retry cloud, distributed publication và no-op API count. Thêm test adapter storage khi adapter tồn tại.
- Dashboard tiếp tục đọc cùng schema; triển khai delivery/poll manifest và invalidation sau khi xác định hosting/storage, không tự giả định Actions có thể ghi vào ổ D: của máy đang chạy dashboard.

Đây là đề xuất file, không phải bản chỉnh sửa ứng dụng. Chưa chạy EOD update/publish trên GitHub, chưa thiết lập cron production, chưa nghiệm thu laptop tắt hoặc AC-EOD-01…20 ở mức end-to-end cloud.
