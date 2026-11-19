# Thanh khoản theo ICB cũ và dòng tiền khối ngoại EOD

**Đính chính:** ICB quốc tế hiện hành có **11 ngành cấp 1**, không phải 10. Kết quả ngành đã tính trong dự án dùng **mã ICB cũ của SSI, gồm 10 ngành**, nên chưa đáp ứng phân nhóm theo chuẩn 11 ngành hiện hành. Hai hệ phải được ghi rõ, không dùng thay thế cho nhau. Xem [FTSE Russell: ICB hiện hành](https://www.lseg.com/en/ftse-russell/industry-classification-benchmark-icb).

Chương trình đã tách danh mục hiện hành vào `icb1_current_taxonomy.csv` với mã `10, 15, 20, 30, 35, 40, 45, 50, 55, 60, 65`. File này chỉ là danh mục 11 ngành, **chưa phải bảng gán ngành hiện hành cho từng cổ phiếu**. Metadata ghi `current_icb_mapping_status = NOT_AVAILABLE`.

Để chuyển bảng dòng tiền sang chuẩn hiện hành cần phân ngành hiện hành theo mã chứng khoán hoặc bảng chuyển đổi có nguồn và đã xác minh. Không chỉ tách bất động sản: ví dụ mã cũ `9578` nằm ở Công nghệ nhưng thiết bị viễn thông nằm trong Viễn thông của cấu trúc mới; than và dịch vụ xử lý chất thải cũng thay đổi nhóm. Các nhóm hàng tiêu dùng cũ không tương ứng trực tiếp với thiết yếu/không thiết yếu. Chưa có nguồn này thì không tự suy diễn nhãn chuẩn mới. Nguồn đối chiếu: [cấu trúc ICB của FTSE Russell](https://www.lseg.com/content/dam/ftse-russell/en_us/documents/other/icb-taxonomy-overview-cut-sheet.pdf).

Phạm vi được chọn: chỉ thanh khoản theo ngành và khối ngoại. Không bổ sung mua/bán chủ động, tự doanh hay phân loại tổ chức/cá nhân. Đây là dữ liệu theo phiên, không đại diện cho tình hình tại một thời điểm Intraday.

## Kết quả lịch sử 250 phiên

Đã xử lý **14/11/2025–17/11/2026**: 229.914 mã–phiên, 1.461 mã có quan sát, đủ 10 ngành cấp 1 **theo hệ ICB cũ** và không có dòng ngành cũ chưa xác định. Thanh khoản hợp lệ đạt 100% trên các mã–phiên quan sát được. Bảng ngành cũ có 9.551 dòng theo ngành/sàn/ngày; bảng sàn và ALL có 1.000 dòng. Chỉ xuất nhóm có quan sát, không tự tạo hàng 0 cho nhóm vắng mặt.

Khối ngoại có đủ bốn trường mua/bán theo khối lượng và giá trị ở **80.982 mã–phiên (35,22%)**; **148.932 mã–phiên bị thiếu từ nguồn**. Không phát hiện số âm, vô hạn hay chuỗi số sai trong bốn trường này. Coverage theo sàn xấp xỉ HOSE 65%, HNX 25,11%, UPCOM 9,04%.

Chưa có phiên nào đủ dữ liệu khối ngoại của toàn bộ mã quan sát trong một sàn hoặc ALL. Do đó, các cột tổng đầy đủ ở bảng thị trường được để trống; chỉ `observed_foreign_*` có thể dùng với nhãn **tổng trên các mã có dữ liệu**. Không gọi chúng là tổng mua/bán ròng đầy đủ của sàn. Trong mẫu nguồn, các dòng có dữ liệu không có cặp mua và bán cùng bằng 0; điều này chưa đủ để kết luận `null` đồng nghĩa không giao dịch. Cần xác nhận quy ước `null` với SSI trước khi cân nhắc thay đổi chính sách.

Đã gộp 20 bản sao giống nhau, kiểm tra cả trường khối ngoại và trạng thái chất lượng. Tổng ngành/sàn/ALL đối chiếu PASS. Có 7 kiểm thử mới; tổng 40 kiểm thử liên quan dòng tiền, lợi suất tham chiếu, phân loại và dispersion đã PASS. Các tệp chỉ báo và Market Regime hiện tại không bị ghi lại.

## Nguồn và cách chạy

Đọc lại các phản hồi `securitiesSummary` đã lưu trong `data/eod_runs/<run>/raw/summary`, gồm tất cả trang. Không gọi API, đăng nhập lại hoặc thay đổi collector WebSocket. Các trường khối ngoại có sẵn trong raw nhưng trước đây chưa được trích xuất vào bảng phân tích.

```powershell
.venv\Scripts\python.exe -X utf8 scripts/build_money_flow.py
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_money_flow -v
```

Mặc định lấy run đang ACTIVE trong `configs/eod_history.json`. Sau khi cập nhật lịch sử bằng `expand_eod_history.py`, chạy lại lệnh trên để tái lập phần dòng tiền từ run mới. Có thể dùng `--run-dir <run>` và `--output-dir <folder>` để nghiên cứu một run riêng. Script này không tự lên lịch và không tự thêm biểu đồ dashboard.

Kiểm tra endpoint, mã, thứ tự/số trang, ngày, khóa và sự khớp chính xác của `totalMatchValue` với bảng summary trong cùng run. Bản ghi trùng chỉ được gộp nếu các trường tài chính và trạng thái chất lượng dùng trong phân tích giống nhau; xung đột sẽ dừng xử lý. Raw không thay đổi. Manifest lưu SHA-256 các trang nguồn, snapshot ngành và đầu ra.

## Phân ngành cấp 1 theo mã SSI cũ

Mã SSI hiện có dạng bốn chữ số, ví dụ `0533`, `8355`, `8633`, phù hợp hệ ICB cũ gồm 10 ngành cấp 1. Giữ mã dạng chuỗi để bảo toàn số 0 đầu. Không áp dụng hệ mã ICB mới lên các mã này.

Khi đọc CSV bằng pandas, dùng `dtype={"icbCode": "string", "icb_level1_code": "string"}` để giữ `0001`; khi nhập Excel, chọn kiểu Text cho hai cột mã này.

| Mã cấp 1 | Ngành |
| --- | --- |
| 0001 | Dầu khí |
| 1000 | Nguyên vật liệu |
| 2000 | Công nghiệp |
| 3000 | Hàng tiêu dùng |
| 4000 | Y tế |
| 5000 | Dịch vụ tiêu dùng |
| 6000 | Viễn thông |
| 7000 | Tiện ích cộng đồng |
| 8000 | Tài chính |
| 9000 | Công nghệ thông tin |

Theo hệ này, ngân hàng và bất động sản đều nằm trong ngành Tài chính ở cấp 1. Mã thiếu hoặc sai định dạng được đưa vào `UNKNOWN`, giữ trong mẫu số và báo cáo chất lượng, không tự đoán ngành. Nguồn cấu trúc: [FTSE Russell, ICB bốn chữ số](https://research.ftserussell.com/products/downloads/icbstructure-eng.pdf).

Ánh xạ từ `raw/stock_universe.csv` của từng run được áp dụng lên toàn bộ kỳ. Đây là **phân ngành theo snapshot**, chưa phải lịch sử phân ngành tại từng phiên. Sàn giao dịch lấy từ summary đã được đối chiếu masterdata từng ngày; không thay bằng sàn hiện tại. Danh mục hiện tại chưa bao gồm đầy đủ cổ phiếu đã hủy niêm yết trong quá khứ, nên vẫn có survivorship bias.

## Công thức và dữ liệu thiếu

- `matched_value`: tổng `totalMatchValue` trong nhóm ngành/sàn/ngày. Đây là **thanh khoản khớp lệnh**, không phải tiền vào ròng và không bao gồm `totalDealValue`.
- `turnover_share_pct`: giá trị khớp lệnh ngành / tổng giá trị khớp lệnh cùng sàn/ngày × 100. Phạm vi `ALL` dùng cả ba sàn. Bao gồm `UNKNOWN` trong mẫu số; mẫu số thiếu hoặc bằng 0 thì tỷ trọng để trống.
- `foreign_net_value = totalForeignBuyValue − totalForeignSellValue`.
- `foreign_net_volume = totalForeignBuy − totalForeignSell`.

Nguồn: [SSI securitiesSummary](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary). Giữ nguyên đơn vị số do SSI trả về, không nhân/chia hệ số. Quy ước tiền kỳ vọng là VND nhưng chưa đối chiếu độc lập với báo cáo sàn; chưa khẳng định riêng giá trị khối ngoại này gồm hay không gồm thỏa thuận. Không dùng giá `close` để tính hay sửa các trường giá trị giao dịch.

Số 0 thực từ nguồn là hợp lệ. Giá trị thiếu, không phải số, vô hạn hoặc âm là không hợp lệ; khối lượng còn phải nguyên. Trạng thái từng trường tách `VALID`, `MISSING`, `INVALID`. Net cần đủ cả hai phía; không suy ra phía thiếu bằng 0.

Trong bảng tổng hợp, `foreign_*` chỉ có giá trị nếu toàn bộ quan sát trong nhóm có đủ cặp mua/bán tương ứng. Nếu chưa đủ thì để trống; `observed_foreign_*` vẫn báo tổng trên các cặp hợp lệ cùng số lượng và coverage. Khối lượng và giá trị có coverage riêng. `observed_matched_value` tương tự cho thanh khoản. Coverage dùng số mã–phiên quan sát được, không khẳng định bao phủ mọi cổ phiếu từng tồn tại trên thị trường.

## Đầu ra

Tại `data/processed/money_flow/`:

| File | Nội dung |
| --- | --- |
| `stock_foreign_flow_daily.csv` | Mua, bán, ròng theo mã–phiên; ngành và trạng thái từng trường |
| `market_foreign_flow_daily.csv` | Tổng khối ngoại, thanh khoản và coverage theo HOSE/HNX/UPCOM/ALL |
| `industry_icb1_legacy_flow_daily.csv` | Thanh khoản, tỷ trọng và khối ngoại theo ngành cấp 1 **hệ cũ**, sàn, ngày |
| `icb1_current_taxonomy.csv` | Danh mục 11 ngành cấp 1 hiện hành; chưa có phân ngành theo cổ phiếu |
| `data_quality_issues.csv` | Quan sát có trường thiếu/sai hoặc ngành chưa xác định |
| `duplicate_copies.csv` | Các bản sao đã được gộp có kiểm tra |
| `manifest.json` | Phạm vi, coverage, giới hạn, đối chiếu và hash nguồn/đầu ra |

Trước khi ghi đầu ra, kiểm tra tổng các ngành bằng tổng sàn và tổng ba sàn bằng `ALL` cho thanh khoản và mua/bán/ròng khối ngoại quan sát được. Các kiểm thử còn kiểm tra dấu mua/bán ròng, số 0, phía bị thiếu, số âm/vô hạn, mã ngành đầu 0, nhóm `UNKNOWN`, tỷ trọng và khóa trùng.
