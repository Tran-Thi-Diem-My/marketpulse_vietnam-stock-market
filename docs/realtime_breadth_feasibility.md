# Realtime Net Breadth — kiểm tra SSI trước khi triển khai

Cập nhật sau audit: đã nâng cấp và cài lịch [collector pilot chạy toàn phiên](stock_pilot_collector.md) cho 5 mã, bắt đầu 19/11/2026. Kết quả audit ban đầu bên dưới được giữ nguyên làm bằng chứng; chưa xác minh Net Breadth trên giá cổ phiếu thực.

## Kết luận tại 21:28 ngày 18/11/2026, UTC+7

**Mới xác minh một phần tính khả thi. Chưa nghiệm thu Realtime Net Breadth.** Kết nối thử thật ngoài phiên đã được SSI xác nhận 15 topic cho 5 mã HOSE. Có tham chiếu REST đúng ngày cho toàn bộ universe Stock hiện tại. Không có bản tin giá cổ phiếu trong 45 giây quan sát, nên chưa kiểm tra được schema giá thực, đơn vị giá streaming, snapshot khởi tạo và chuyển trạng thái tăng/giảm/đứng giá. Không công bố Net Breadth bằng 0 để thay phần chưa biết.

Theo thứ tự người dùng yêu cầu, chưa mở rộng subscription toàn thị trường, chưa xây engine vận hành hoặc tích hợp biểu đồ Intraday vào dashboard. Không lấy số liệu trong ảnh thiết kế làm dữ liệu thật.

## Rà soát repository

| Thành phần | Hiện trạng và phần có thể tái sử dụng |
| --- | --- |
| `src/intraday/collector.py` | Chỉ đăng ký `trade.index.VNINDEX`. Có auth, heartbeat, reconnect, đăng ký lại, refresh token khi kết nối mới, giới hạn phiên và checkpoint. Không chứng minh đã nhận giá cổ phiếu. |
| `src/intraday/protocol.py` | Chỉ chuẩn hóa giá chỉ số. Tái sử dụng `now_vn`, timezone và parser thời gian; không đưa bản tin cổ phiếu vào `normalize_index`. |
| `src/intraday/storage.py` | Raw journal bền vững, phục hồi CSV chỉ số, `atomic_json`. Tái sử dụng helper ghi file; `DailyStore` gắn chặt VNINDEX nên không dùng để ghi cổ phiếu. |
| `src/intraday/operations.py` | Lịch phiên, lock và kiểm tra sức khỏe. Lock/báo cáo VNINDEX không dùng chung với thử nghiệm breadth. |
| `src/data_collector.py`, `src/ssi_api.py` | Xác thực REST và lấy danh mục; universe lọc `stockType=Stock`. Không gọi hàm ghi đè universe đang vận hành khi audit. |
| `data/processed/stock_universe.csv` | Danh mục đang dùng cho EOD. Audit lấy lại danh mục SSI vào thư mục riêng, không cập nhật file này. |
| `src/market_indicators.py` | EOD dùng `current_reference_fallback`; không sửa phương pháp hoặc tham chiếu của dữ liệu EOD. |
| `src/market_regime_classifier.py` | Phân loại theo phiên; không gắn kết quả EOD thành trạng thái realtime. |
| `Dashboard/server.ts`, `localData.ts`, `scripts/export_react_dashboard.py` | Express đọc dữ liệu qua Python, có cache; có thể mở thêm chế độ đọc snapshot breadth khi qua cổng nghiệm thu. Token chỉ ở backend. |
| `Dashboard/src/components/views/IntradayView.tsx` | Đang hiển thị VN-Index nhận từ WebSocket, polling 15 giây; chưa có Net Breadth. Giữ nguyên. |
| `tests/test_vnindex_websocket.py` và các test EOD | Được giữ nguyên; đã chạy hồi quy liên quan. |

## Bằng chứng dữ liệu thực

Lần chạy: `data/intraday/breadth_probes/20261118T212747_03a923cc/`.

- [Báo cáo máy đọc](../data/intraday/breadth_probes/20261118T212747_03a923cc/report.json).
- [Bản tin WebSocket thực](../data/intraday/breadth_probes/20261118T212747_03a923cc/websocket.jsonl), gồm yêu cầu DATA, ACK, LIST_SUBSCRIPTION và heartbeat. Không lưu token; nhóm trading trong phản hồi LIST được che.
- `universe_HOSE.json`, `universe_HNX.json`, `universe_UPCOM.json`: phản hồi REST của từng sàn; `universe.json` là danh mục Stock gắn ngày quan sát và SHA-256, không phải lịch sử thành phần.
- `masterdata_1.json` đến `masterdata_3.json`: ba trang SSI ngày 18/11/2026, 2.120 bản ghi gồm nhiều loại công cụ; sau khi ghép universe Stock có 1.517 tham chiếu hợp lệ. Không có khóa tham chiếu trùng. Không mã Stock có firstTradingDate sau ngày quan sát; lastTradingDate đều thiếu, chưa xác minh được trạng thái đình chỉ từ những trường này.
- `latest_observed_payloads.json` trống vì không nhận bản tin cổ phiếu; đây không phải snapshot giá đầy đủ.

| Sàn | Stock trong danh mục hiện tại | Tham chiếu REST đúng ngày, hữu hạn và dương | Coverage tham chiếu |
| --- | ---: | ---: | ---: |
| HOSE | 410 | 410 | 100% |
| HNX | 299 | 299 | 100% |
| UPCOM | 808 | 808 | 100% |
| Tổng | 1.517 | 1.517 | 100% |

Chỉ số này là **coverage tham chiếu**, không phải coverage giá hoặc độ rộng intraday. Danh mục Stock không cung cấp đủ bằng chứng rằng mọi mã đang được phép giao dịch tại thời điểm thử; cần xác minh trạng thái đặc biệt khi triển khai.

### Nhóm thử nghiệm HOSE

FPT, HPG, SSI, TCB, VNM. Mỗi mã đăng ký ba topic trade/market/quote: tổng 15.

- ACK thực: `Subscribed to 15 topic(s)`.
- LIST thực liệt kê chính xác đủ 15 topic đã yêu cầu: trade 5/5, market 5/5, quote 5/5. Không suy số lượng mã từ ACK chung hoặc quyền wildcard.
- Tham chiếu REST 5/5: FPT 48.500; HPG 21.000; SSI 19.850; TCB 21.150; VNM 53.200. Đây là giá SSI trả về ngày 18/11, không phải close phiên trước.
- Có giá streaming quan sát: **0/5**. Có snapshot đồng bộ đã xác minh: **0/5**. Trạng thái giá đã xác minh: **0/5**, UNKNOWN: **5/5**. Coverage trạng thái giá: **0%**.
- Net Breadth: **chưa xác định / null**, không phải 0 mã. Không có kết quả toàn thị trường để công bố.
- Socket được đóng sau thử nghiệm; không có collector breadth chạy nền.

Chỉ có bằng chứng tài khoản chấp nhận nhóm 5 mã này. **Giới hạn tối đa số mã/topic chưa được xác minh**; không ngoại suy thành hỗ trợ vô hạn hoặc 1.517 mã, không thực hiện stress test khi chưa kiểm chứng nhóm thử.

## Mapping cần kiểm tra trong phiên

[Tài liệu SSI về topic DATA](https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData) mô tả trade cho giá khớp lệnh, market cho tham chiếu và quote cho sổ lệnh. [Tài liệu Master Data](https://developers.ssi.com.vn/en/docs/api-reference/data-masterData) là nguồn tham chiếu theo ngày. Mapping dưới đây mới là dự kiến theo tài liệu, **chưa xác minh trên bản tin giá thực của probe**:

| Chuẩn hóa | Nguồn dự kiến | Trạng thái |
| --- | --- | --- |
| symbol | `data.s` | Chưa nhận DATA cổ phiếu |
| board | Universe theo sàn; đối chiếu market `b` nếu có | Universe REST có dữ liệu |
| reference_price | REST `refPrice`, hoặc market `ref` cùng ngày | REST đã xác minh; market còn chờ |
| last_price | Trade `p` | Chưa nhận, chưa xác minh đơn vị |
| event_timestamp | Trade `t` | Chưa nhận; không thay bằng received time |
| received_timestamp | Đồng hồ nhận UTC+7 | Đã lưu raw control frames |
| trading_date | Ngày tại nguồn; đối chiếu ngày phiên | Chỉ tham chiếu REST đã xác minh |
| trading_status | Cờ phiên/trạng thái nếu nguồn có | Chưa xác minh |

Không dùng bid/ask của quote thay cho last price. Chưa được tự nhân/chia 1.000 theo ví dụ tài liệu: phải đối chiếu trade, market và REST thực của cùng mã/ngày. Thiếu tham chiếu hoặc giá thì UNKNOWN; không coi mã im lặng là đứng giá. Không lấy `securitiesSummary.close` làm snapshot intraday vì cơ sở giá close vẫn là giới hạn dữ liệu đã ghi nhận.

## Cổng nghiệm thu và bước kế tiếp

| Bước | Kết quả hiện tại | Bằng chứng cần thêm |
| --- | --- | --- |
| 1. Kết nối và đăng ký cổ phiếu | PASS cho kết nối và nhóm 5 mã; giới hạn tối đa UNKNOWN | Không suy rộng quyền/giới hạn từ nhóm này |
| 2. Schema, tham chiếu, trạng thái | PARTIAL: tham chiếu REST PASS; dữ liệu giá streaming PENDING | Chạy probe trong phiên; đối chiếu đơn vị, ngày, timestamp, trạng thái và snapshot |
| 3. Net Breadth trên nhóm thử | PENDING | Có giá thực, kiểm tra A/D/U/UNKNOWN và đối chiếu tính lại từ snapshot |
| 4. Mở rộng HOSE/HNX/UPCOM | Chưa thực hiện | Bước 3 đạt rồi mới đăng ký theo lô/nhóm, ghi số đã yêu cầu/được xác nhận/có dữ liệu thực |
| 5. Dashboard realtime | Chưa thực hiện | Dữ liệu ổn định, lưu/phát lại được, các cổng trước đạt |

Trong một phiên giao dịch đang mở, chạy từ root repository:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/probe_ssi_stock_breadth.py --seconds 120
```

Probe dùng endpoint SSI cố định và token trong môi trường/.env; chỉ subscribe channel DATA. Mỗi lần tạo thư mục riêng, không ghi đè kết quả trước và không sửa pipeline đang chạy. Đây là công cụ thu bằng chứng, không phải collector breadth production: chưa tự phân loại giá, reconnect dài hạn, xử lý sửa/hủy giao dịch hoặc khôi phục snapshot.

Khi có raw DATA, phải kiểm tra schema/đơn vị trước khi viết mapping chính thức. Sau đó mới xây trạng thái theo `(board, symbol)`, xử lý duplicate/out-of-order theo ngữ nghĩa đã xác minh, bộ đếm cộng/trừ và đối chiếu snapshot, restart/reconnect, raw/processed riêng và API đọc snapshot. Chưa xác minh được endpoint snapshot cổ phiếu realtime đầy đủ cho trường hợp bắt đầu giữa phiên; REST tham chiếu không thay thế snapshot giá.

## Phân biệt EOD và Intraday

- Net Breadth EOD đang dùng tỷ lệ `(A-D)/N_valid × 100` trong bộ 9 chỉ báo; giữ nguyên để phục vụ Market Regime.
- Yêu cầu Net Breadth Intraday dùng số mã `A-D`; nếu thêm tỷ lệ thì đặt tên riêng `Net Breadth Intraday (%)`, không đổi ngầm đơn vị trên cùng biểu đồ.
- Nhãn LIVE/PARTIAL/STALE/DISCONNECTED/INITIALIZING/CLOSED chỉ được cung cấp từ sức khỏe collector và coverage đã kiểm chứng sau này. Probe đã kết thúc không được gắn LIVE.
- Không dùng giá hoặc Net Breadth EOD để dựng đường realtime. Không so sánh cuối phiên nếu chưa khớp universe, tham chiếu, phiên và quy tắc đếm.

## File mới và kiểm thử

`scripts/probe_ssi_stock_breadth.py`, `tests/test_stock_breadth_probe.py` và tài liệu này; dữ liệu thực nằm riêng trong `data/intraday/breadth_probes`. Không sửa frontend, app.py, EOD, Market Regime hoặc collector VN-Index.

25 kiểm thử probe/VN-Index đã PASS, trong đó 6 kiểm thử mới xác nhận không suy snapshot từ tham chiếu, không suy đăng ký từng mã từ quyền wildcard/ACK, giữ phần chưa biết và che dữ liệu nhạy cảm. Đây là kiểm thử công cụ kiểm tra, **không phải nghiệm thu engine Net Breadth**.
