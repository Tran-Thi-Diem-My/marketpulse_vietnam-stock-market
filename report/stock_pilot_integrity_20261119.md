# Đối soát dữ liệu 5 cổ phiếu — phiên 19/11/2026

Kết luận: chưa phát hiện hụt khối lượng trade trong chuỗi đã lưu; khối lượng từng phút và OHLCV cả ngày khớp dữ liệu nến lịch sử SSI. Chưa chứng minh đầy đủ từng bản tin WebSocket, đặc biệt quote/market. Có hai sai khác close nến phút cần giữ lại để review.

## Bằng chứng dữ liệu thật

Đọc toàn bộ `data/intraday/stock_pilot/2026-11-19/websocket_raw.jsonl`: 160.922 record journal, trong đó 49.774 trade và 108.962 quote. SHA-256 journal: `22244bdad9e09a7bec136db9473bfb020ab87581799a6f18d90b006b7f7efae4`.

Với từng mã theo thứ tự nhận, kiểm tra `v_mới - v_trước = q`, khởi đầu `v_trước = 0`. Tất cả trade đều có q dương, đúng ngày, không có lần vi phạm đẳng thức này. Tổng q bằng v cuối cùng. Đây là kiểm tra dựa trên nghĩa q/v do SSI tài liệu hóa, không thay cho sequence sự kiện.

| Mã | Bản tin trade | Tổng q = v cuối = tổng volume REST 1m | Phút có giao dịch | Phút lệch volume | Phút lệch close |
| --- | ---: | ---: | ---: | ---: | ---: |
| FPT | 21.142 | 18.437.700 | 226 | 0 | 1 |
| HPG | 9.709 | 15.354.200 | 226 | 0 | 0 |
| SSI | 8.415 | 13.494.800 | 226 | 0 | 0 |
| TCB | 4.615 | 8.559.900 | 225 | 0 | 0 |
| VNM | 5.893 | 3.079.600 | 226 | 0 | 1 |

Các nến REST được lấy thật từ `/api/v3/data/ohlc`, `timeFrame=1m`, đúng mã/ngày, lưu raw response và thời điểm lấy riêng trong `data/intraday/stock_pilot/audits/2026-11-19/rest/`. So sánh dùng nguyên số SSI trả về, không nhân/chia đơn vị. Từng phút được dựng từ timestamp nguồn của trade, OHLC theo thứ tự nhận. Open/high/low/volume của toàn bộ phút khớp; close khác ở hai phút dưới đây. OHLCV tổng hợp cả ngày khớp cho cả 5 mã.

## Hai sai khác nến phút

| Mã | Phút UTC+7 | Close từ trade theo thứ tự nhận | Close REST | Volume hai bên |
| --- | --- | ---: | ---: | ---: |
| FPT | 13:57 | 46.600 | 46.500 | 360.000 |
| VNM | 13:27 | 51.200 | 51.300 | 10.600 |

FPT có các trade cùng timestamp cuối `13:57:59.627`, gồm giá 46.500 và 46.600; trade cuối journal giá 46.600, q 800, v 13.992.600, raw_id `b00f5211505340fa92705bc44478adf2`.

VNM có hai trade cuối cùng timestamp `13:27:59.943`, giá 51.300 rồi 51.200. Trade cuối q 100, v 2.205.700, raw_id `649cf3d8c1fc47e4b7a57989e12c9391`.

Khác cách sắp xếp/chọn trade cùng timestamp khi dựng nến là một giả thuyết phù hợp với quan sát, chưa được SSI xác nhận. Không tự sửa raw hoặc thay close bằng REST; không kết luận hai sai khác này là mất bản tin.

## Sequence, replay và giới hạn

Các trang SSI đã kiểm tra:

- [Market Data topics và schema](https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData): q là khối lượng khớp, v là tổng khối lượng khớp trong ngày; p theo VND. Schema trade và quote không mô tả source sequence/event ID.
- [Connect WebSocket](https://developers.ssi.com.vn/en/docs/api-reference/connectWebSocket), [WebSocket FAQ](https://developers.ssi.com.vn/en/docs/faq/websocket): reconnect và subscribe lại; chưa tìm thấy cơ chế DATA replay/resume từ số thứ tự.
- [OHLC](https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc): dữ liệu nến lịch sử, không phải danh sách đầy đủ từng trade.
- [Market File](https://developers.ssi.com.vn/en/docs/api-reference/data-marketFile): tệp lịch sử 1m/15m/1d, không phải bản lưu đầy đủ các frame trade/quote/market.

Payload thật chỉ có các trường trade `a,h,l,o,p,q,s,si,t,v`; envelope nhận cũng không có source sequence/event ID. raw_id do collector tạo là ID nội bộ. Kết luận chỉ là chưa tìm thấy contract sequence/replay trong các nguồn đã kiểm tra, không khẳng định mọi dịch vụ SSI đều không có.

Collector ghi nhận một kết nối, không reconnect/lỗi/unclean run; khoảng cách lớn nhất giữa hai frame nhận từ server là 22,801108 giây, bao gồm heartbeat. Đây là bằng chứng kết nối, không phải độ đầy đủ sự kiện. Không có frame market trong journal; chưa đủ bằng chứng giải thích nguyên nhân. Quote không có q/v lũy kế để áp dụng phép kiểm tra trade.

REST và WebSocket cùng nguồn SSI nên đối soát này cũng không loại trừ thiếu dữ liệu ở thượng nguồn. Chứng minh đầy đủ từng sự kiện cần contract sequence/event ID và replay hoặc một nguồn lịch sử từng sự kiện tương ứng.

## Chạy lại

` .venv\Scripts\python.exe -X utf8 scripts/audit_stock_pilot_session.py --date 2026-11-19 `

Thêm `--fetch` để lấy lại nến SSI. Mặc định chỉ đọc journal và snapshot REST đã lưu. Kết quả máy đọc: `data/intraday/stock_pilot/audits/2026-11-19/audit.json`. Không thay đổi collector, báo cáo production, EOD hoặc tác vụ lịch.

Ba kiểm thử có kiểm tra chuỗi đầy đủ, hụt đầu/giữa/cuối, bản tin lặp, reset khối lượng và nến lệch phút/close. Fixtures chỉ dùng thư mục tạm.
