# Chuẩn bị thử nghiệm 50 mã — mốc 23/11/2026

Đây là giai đoạn chuẩn bị offline, không phải nghiệm thu hoặc kích hoạt 50 mã.
Giữ nguyên collector, cấu hình, lịch chạy và dữ liệu 20 mã làm đối chứng. Không gửi yêu cầu Dynamic Subscription tăng danh sách của collector đối chứng.

## File bổ sung

- `configs/stock_breadth_trial_50_staged.json`: 50 mã, 150 topic, `PREPARED_DISABLED`, `activation_enabled=false`; dữ liệu dự kiến ở `data/intraday/stock_trial_50`, cách ly khỏi đối chứng.
- `configs/stock_breadth_quality_monitor.json`: các chỉ tiêu giám sát và ngưỡng vận hành đề xuất; không đổi ngưỡng tài chính hoặc công thức Market Regime.
- `src/intraday/trial_readiness.py`: kiểm tra cấu hình, securities/reference, snapshot, khoanh vùng volume và gate trước/sau kết nối.
- `scripts/verify_stock50_ssi.py`: chỉ gọi REST, không mở WebSocket.
- `scripts/audit_stock50_offline.py`: replay raw 20 mã vào engine 50; 30 mã chưa có giao dịch luôn UNKNOWN.
- `scripts/validate_stored_indicators.py`: tính lại tám chỉ báo và Dispersion trên lịch sử đã xác nhận; kiểm tra Q25/Q75 từ các quan sát trước phiên.
- `scripts/monitor_stock_trial_quality.py`: đọc một checkpoint, không thay đổi nguồn.
- `scripts/report_stock50_preparation.py`: tổng hợp bằng chứng và gate HOLD.

Thư mục bằng chứng: `report/stock50_preparation_20261120/`. Baseline hash được chụp trước khi sửa mã; `integrity.json` kiểm tra lại các file nguồn, raw, cấu hình và module được bảo vệ.

Cấu hình staging chưa tương thích với loader khóa 20 mã hiện tại; đây là chủ ý cách ly. Trước khi vận hành thật cần một đường chạy 50 mã riêng có gate, lock/stop/data/status riêng. Không truyền file này vào `run_stock_trial.py`, không sửa khóa 20 mã để lách giới hạn và không cài task 50 mã trong giai đoạn này.

## Danh mục SSI và giới hạn dữ liệu

Giữ 20 mã đối chứng; thêm 30 mã từ bản chụp VN100 VNDIRECT theo alphabet, không coi là top vốn hóa/thanh khoản:

ANV, BAF, BMP, BSI, BSR, BVH, BWE, CII, CMG, CTD, CTR, CTS, DBC, DCM, DGW, DIG, DPM, DSE, DXG, EIB, EVF, FRT, FTS, GEE, GEX, GMD, GVR, HAG, HAH, HCM.

Ngày 20/11, 30/30 mã bổ sung có identity Stock/HOSE và tham chiếu đúng ngày, hữu hạn, dương, floor ≤ refPrice ≤ ceiling. Tổng rổ mới chỉ đạt 49/50 kiểm tra kép vì HPG không có trong phản hồi securitiesByBoard lần này, dù có masterdata hợp lệ và identity đã được quan sát trong nguồn đối chứng trước đó. Không suy diễn thành hủy niêm yết và không tự bỏ HPG khỏi đối chứng.

Không dùng tham chiếu 20/11 cho 23/11. Không dùng giá quote làm trade, không điền giá cho 30 mã và không công bố chỉ báo toàn thị trường từ rổ thử nghiệm.

## Khoanh vùng ATC, không xóa cảnh báo

Raw 20/11 có 20 lần delta(v) khác q, đều có source time 14:45:00.024, mỗi mã một lần, quan sát trước đó trước 14:30. Module mới gắn nhãn chẩn đoán `ATC_BATCH_CANDIDATE`, lưu raw_line/raw_id, q, v, volume trước và phần chênh chưa giải thích. Các trường hợp khác vẫn là `VOLUME_DISCONTINUITY`.

[Tài liệu SSI về trade](https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData) mô tả p là VND, q là khối lượng khớp và v là tổng khối lượng khớp trong ngày; phần đã kiểm tra chưa xác nhận cơ chế batch ATC hoặc quy trình replay bù sự kiện. Nhãn ATC chỉ là giả thuyết từ dữ liệu, không phải kết luận nguồn. Không sửa q/v, không bỏ cảnh báo hoặc đánh dấu đã đối soát. Giữ kết quả giá riêng với mức đầy đủ giao dịch/volume.

Khoảng mất kết nối 14:31:33.736701–14:31:57.964906 cần bằng chứng riêng; không đồng nhất với chênh volume xuất hiện sau đó. Khớp giá cuối phiên, tổng volume hoặc replay raw không tự chứng minh không mất tick.

Độ trễ received_at − source_at trên raw: nhóm source trước 14:30 có p95 1,966 giây, p99 27,756 giây, max 51,846 giây; nhóm closing có p95 35,195 giây. Đây là phân nhóm chẩn đoán theo giờ, không phải session flag được nguồn xác nhận. Cần điều tra tail latency/tài nguyên và đồng bộ đồng hồ; không quy nguyên nhân cho mạng hay collector chỉ từ các số này. Chi tiết ở `latency_by_phase.json`.

Điều kiện giải quyết: có mô tả batch SSI áp dụng cho payload thực, hoặc nguồn giao dịch độc lập/replay có cùng phạm vi matched volume, cùng mã/phiên/thời gian. Lưu cả phương pháp, sai khác, lý do chấp nhận và người/phiên đánh giá; không chỉ chuyển nhãn sang PASS.

## Kiểm thử offline có thể chạy lại

```powershell
.venv\Scripts\python.exe -X utf8 scripts/audit_stock50_offline.py
.venv\Scripts\python.exe -X utf8 scripts/validate_stored_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_regimes.py --report report/stock50_preparation_20261120/historical_regime.json
.venv\Scripts\python.exe -X utf8 scripts/monitor_stock_trial_quality.py --date 2026-11-20
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_trial_readiness tests.test_stock_trial tests.test_dynamic_subscription tests.test_stock_breadth_engine tests.test_stock_breadth_replay tests.test_market_regime tests.test_regime_explainability tests.test_stock_technical
```

Lịch sử EOD dùng release xác nhận đến 17/11, 250 phiên × 4 phạm vi, không lấy raw intraday 20 mã giả thành dữ liệu toàn thị trường. MA5 chưa đủ lịch sử giữ NaN. MA20/Q25/Q75 dùng lịch sử trước phiên; không điều chỉnh ngưỡng để giảm UNCLASSIFIED. Replay intraday dùng raw 20/11 và tham chiếu nhận đúng thời điểm. Kiểm thử tổng hợp 50 mã có trong `tests/test_stock_trial.py`; không coi dữ liệu tổng hợp là quan sát thị trường.

## Checklist vận hành ngày 23/11

1. 08:55: dùng task 20 mã hiện tại. Kiểm tra task/lock và chỉ chạy thủ công nếu chắc chắn chưa có collector đang chạy. Không khởi động collector thứ hai vào thư mục đối chứng.
2. Kiểm tra heartbeat/checkpoint tiến lên, exact LIST_SUBSCRIPTION 60 tên topic, tham chiếu đúng 23/11, ngày nguồn và received_at hợp lệ. Theo dõi đầu phiên đến khi 20 mã có trade hợp lệ; không tự đặt thời hạn rồi điền giá thiếu.
3. Lấy lại securities/reference cho toàn bộ 50 mã; kiểm tra HPG và 30 mã bổ sung. Chạy REST trước khi có dữ liệu thì kết quả thiếu phải chờ, không dùng cache 20/11:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/verify_stock50_ssi.py --date 2026-11-23 --output report/stock50_session_20261123/ssi
.venv\Scripts\python.exe -X utf8 scripts/monitor_stock_trial_quality.py --date 2026-11-23
```

Dùng thư mục output mới cho từng lần xác minh, tránh ghi đè bằng chứng cũ. Script REST xác minh nguồn, không seed tham chiếu cho collector.

4. Trước kích hoạt: 20 mã đủ giá/đơn vị, sai lệch invariant/recompute bằng 0, replay/restart đạt; volume và khoảng mất kết nối đã có giải trình; giá đối chiếu độc lập khớp; đo CPU/RSS/disk và lag thực. Lưu bằng chứng cùng phiên cho từng điều kiện. `activation_gate.json` hiện HOLD; không tự dùng PASS của kiểm thử offline để mở gate ngày mới.
5. Chỉ khi các điều kiện mở rộng đều có bằng chứng đạt, chuẩn bị và chạy đường thu 50 mã riêng dưới giám sát. Collector 20 mã vẫn giữ nguyên. Kiểm tra scope/tài nguyên trước khi thêm kết nối. Chưa cài task hoặc runner live 50 mã trong đợt chuẩn bị này.
6. Sau kết nối thử 50: phải xác nhận đúng 150 tên topic. 30 mã mới bắt đầu UNKNOWN và chỉ đổi trạng thái sau trade/tham chiếu hợp lệ. Đây là gate sau kết nối, không yêu cầu có trade 50 mã trước khi kết nối. Không chấp nhận/công bố snapshot thử nghiệm khi còn điều kiện hậu kiểm chưa đạt.
7. Nếu thiếu topic, lỗi schema, sai bất biến, volume chưa giải thích hoặc tài nguyên quá tải: dừng riêng trial50 bằng stop/lock riêng; giữ đối chứng20. Lưu raw, kết quả và nguyên nhân. Sau phiên đối soát cuối phiên, replay/restart và kiểm tra tính ổn định rồi mới cân nhắc bước tiếp.

## Chỉ tiêu giám sát

| Chỉ tiêu | Theo dõi / hành động |
|---|---|
| Topic | 60 đối chứng / 150 thử nghiệm; so sánh đủ tên, không chỉ ACK hoặc số đếm |
| Tham chiếu | 100%, đúng phiên; xác minh identity, đơn vị, giới hạn giá |
| Coverage / UNKNOWN | Báo riêng số mã có trade/đơn vị hợp lệ; UNKNOWN không được coi là đứng giá |
| Bất biến/recompute | 0 sai lệch; kiểm tra mỗi sự kiện và snapshot |
| Schema/ngày nguồn | 0 lỗi chưa giải quyết; raw vẫn được giữ |
| Heartbeat/checkpoint | Cảnh báo trên 45 giây, ngưỡng điều tra/dừng 70 giây khi đang chạy; không áp cho phiên CLOSED |
| Độ trễ | p50/p95/p99/max; cảnh báo p95 >2 giây, điều tra max >10 giây; báo batch ATC riêng, chưa tự coi là đạt |
| Disconnect | Ghi bắt đầu/kết thúc, đăng ký lại và cách đối soát; chưa đối soát thì chặn mở rộng |
| Volume | Ghi delta(v), q, reset, late/duplicate và batch candidate; 0 cảnh báo chưa giải quyết khi mở gate |
| Đối soát giá | 0 sai khác chưa giải thích, cùng ngày/phạm vi/đơn vị |
| Tài nguyên | Ngưỡng đề xuất CPU 80%, RSS 1024 MB, disk trống tối thiểu 5 GB; cần đo khi trial thật |

Các ngưỡng này phục vụ giám sát vận hành, chưa phải ngưỡng SLA đã nghiệm thu. Script checkpoint chỉ đo các trường được lưu trong report; lag/tài nguyên và completeness cần công cụ/bằng chứng riêng, không được báo PASS khi chưa đo. Không tự kích hoạt 50 mã hoặc tự chuyển task ngày 23/11.
