# Giá tham chiếu và kiểm tra biến động giá

## Phương pháp chính thức — current_reference_fallback

Được chốt ngày 16/11/2026 sau [đối chiếu close và so sánh 8 chỉ báo](close_fallback_audit.md). Ưu tiên `priceChangePercentage` hữu hạn của SSI. Chỉ khi tỷ lệ thiếu/không hữu hạn mới bù bằng `priceChange/refPrice * 100`, với priceChange hữu hạn, refPrice chính thức cùng sàn–mã–ngày hữu hạn và dương, kết quả tính hữu hạn. Không bù bằng close/previous_close hoặc close/refPrice.

Các trường hợp không đủ điều kiện giữ `MISSING`/`UNKNOWN`, không xếp thành đứng giá. Bộ 32 phiên ban đầu có 71 bản ghi chưa xác định (HNX 10, UPCOM 61). Bộ 250 phiên hiện hành có 2.272 bản ghi chưa xác định (HNX 547, UPCOM 1.725); số thiếu phụ thuộc phạm vi dữ liệu, không phải hằng số áp đặt. Chỉ báo tiếp tục báo coverage theo phiên; `market_return_coverage.csv` báo coverage theo số bản ghi toàn kỳ. `market_indicator_methodology.json` lưu phương pháp và quy tắc điền thiếu của lần build.

`return_pct` là tỷ lệ thay đổi giá theo dữ liệu SSI hoặc phép khôi phục đủ điều kiện nêu trên, không mặc nhiên là tổng lợi suất đầu tư đã điều chỉnh cổ tức/sự kiện doanh nghiệp.

**Giới hạn dữ liệu tiếp tục theo dõi:** sáu mẫu có close dạng ngày khớp phản hồi SSI gốc nhưng khác close nến phút cuối; không thấy bước chuẩn hóa làm đổi giá trong các mẫu đó. Chưa xác nhận chính thức cơ chế điều chỉnh của close ngày. Giữ các phép đối chiếu close như chẩn đoán riêng; không tự sửa close hoặc dùng nó để bù thiếu.

## Nguồn và quy tắc

- [SSI: Quy định giao dịch cổ phiếu](https://www.ssi.com.vn/khach-hang-ca-nhan/quy-dinh-giao-dich/quy-dinh-giao-dich-co-phieu): HOSE/HNX thông thường dùng giá đóng cửa ngày giao dịch gần nhất trước đó; UPCOM dùng bình quân gia quyền giá khớp lệnh liên tục lô chẵn của ngày giao dịch gần nhất trước đó.
- [SSI: Master Data](https://developers.ssi.com.vn/en/docs/api-reference/data-masterData): cung cấp `refPrice` theo mã và ngày. Dùng giá chính thức thay vì tự dựng tham chiếu từ OHLCV. Giá tham chiếu có thể được điều chỉnh do sự kiện quyền hoặc trường hợp đặc biệt; không mặc định close trước đó là tham chiếu của mọi phiên.
- [SSI: Securities Summary](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary): có `priceChange`, `priceChangePercentage`, `close` nhưng không có `refPrice`.

Ghép `data/raw/masterdata.csv` theo khóa `(board, symbol, tradingDate)`, kiểm tra khóa trùng và chuẩn hóa ngày. Không dùng giá tham chiếu của mã khác, ngày khác, không forward-fill tham chiếu và không suy ngược tham chiếu từ chính tỷ lệ cần kiểm tra.

## Ba phép đối chiếu riêng biệt

1. `reference_return_pct = priceChange / refPrice * 100`: kiểm tra nhất quán tỷ lệ SSI với mức thay đổi giá và tham chiếu chính thức. Ngưỡng hiện tại: 0,1 **điểm phần trăm**. Đây là kiểm tra nội bộ giữa các trường của SSI, chưa chứng minh độc lập giá tham chiếu hoặc giá giao dịch đúng.
2. `close_reference_return_pct = (close / refPrice - 1) * 100`: chẩn đoán cơ sở giá. Chỉ diễn giải như lợi suất theo tham chiếu khi close là giá giao dịch chưa điều chỉnh, cùng đơn vị/cơ sở với refPrice. Chênh lệch cần điều tra; không tự động sửa close hoặc refPrice.
3. `close_to_close_return_pct = (close / previous_observed_close - 1) * 100`: thay đổi giữa hai giá đóng cửa quan sát. Có thể cách nhiều phiên; không coi đây là công thức kiểm định priceChangePercentage trên tất cả các sàn.

Trong dữ liệu hiện tại có các bản ghi `close - refPrice != priceChange`, dù `priceChange / refPrice * 100` khớp tỷ lệ SSI. Đây là dấu hiệu cơ sở giá chưa đồng nhất; giá điều chỉnh là một giả thuyết cần xác minh thêm, chưa phải nguyên nhân được chứng minh.

## Biến động giá dùng cho 9 chỉ báo Tầng 1

Tầng 1 gồm 8 chỉ báo ban đầu và Return Dispersion (`return_dispersion_pct`). Công thức, mẫu số và cách xử lý thiếu xem [methodology.md](methodology.md). Phương pháp nguồn giá `current_reference_fallback` được giữ nguyên khi bổ sung chỉ báo.

- `return_pct` biểu diễn biến động so với tham chiếu, phục vụ xác định nhóm tăng/giảm/đứng giá; không phải total return hay mặc định là lợi suất đầu tư close-to-close.
- Ưu tiên `priceChangePercentage` hữu hạn từ SSI (`return_source=SSI`).
- Nếu tỷ lệ thiếu, chỉ bù bằng `priceChange / refPrice * 100` khi có mức thay đổi hữu hạn và tham chiếu hữu hạn, dương (`SSI_CHANGE_REFERENCE`).
- Nếu thiếu cả mức thay đổi và tỷ lệ, giữ `MISSING`/`UNKNOWN`. Không dùng close trước đó hoặc close/refPrice để tự điền trong khi cơ sở close chưa được xác minh.
- Bản ghi có tỷ lệ SSI nhưng thiếu tham chiếu vẫn có thể tính chỉ báo; báo cáo riêng `MISSING_REFERENCE`, không coi là đã kiểm định. Bản ghi `MISMATCH` cũng được giữ tỷ lệ SSI để điều tra, không tự ghi đè.

## Chạy lại

```powershell
.venv\Scripts\python.exe -X utf8 scripts/build_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_indicators.py
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_reference_returns.py
```

Các file kiểm tra trong `data/processed`:

- `return_reference_validation.csv`: toàn bộ bản ghi và trạng thái kiểm tra, bao gồm các trường hợp chưa đủ dữ liệu.
- `return_discrepancies.csv`: chỉ các trường hợp sai lệch giữa tỷ lệ SSI và priceChange/refPrice vượt ngưỡng.
- `return_price_basis_diagnostics.csv`: chênh lệch của các phép so sánh dùng close, cần điều tra cơ sở giá riêng.

Không diễn giải file sai lệch rỗng là toàn bộ dữ liệu đã được xác minh; luôn xem số bản ghi chưa kiểm tra và độ bao phủ lợi suất.

## Kết quả chạy trên dữ liệu hiện tại (16/11/2026)

| Sàn | Chênh lệch SSI với close-to-close > 0,1 pp | Chênh lệch SSI với close/refPrice > 0,1 pp | Đủ dữ liệu kiểm tra priceChange/refPrice | Không khớp priceChange/refPrice > 0,1 pp |
| --- | ---: | ---: | ---: | ---: |
| HOSE | 318 | 891 | 11.799 | 0 |
| HNX | 5 | 237 | 6.245 | 0 |
| UPCOM | 4.034 | 518 | 10.064 | 0 |

Tổng 28.236 bản ghi: 28.108 đối chiếu được, 57 bản ghi HOSE thiếu tham chiếu và 71 bản ghi thiếu mức thay đổi/tỷ lệ (HNX 10, UPCOM 61). Chênh lệch lớn nhất trong phép đối chiếu priceChange/refPrice là khoảng 0,0055 pp. Sau khi bỏ fallback close trước đó, số lợi suất chưa xác định tăng từ 39 lên 71; giữ nguyên phần chưa biết thay vì coi 32 bản ghi bù trước đây là đã được xác minh.

Ví dụ NNT, UPCOM ngày 12/10/2026: close=26.174,70; refPrice=59.800; priceChange=8.900; SSI=14,88%. priceChange/refPrice cho khoảng +14,883%, còn close/refPrice cho khoảng -56,230%. Không thể tự dùng close/refPrice để sửa tỷ lệ hoặc kết luận cổ phiếu giảm mà chưa xác nhận cơ sở giá close.
