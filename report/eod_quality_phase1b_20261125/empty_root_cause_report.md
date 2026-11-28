# EMPTY_UNRESOLVED — chẩn đoán, không thay production

Đã kiểm tra đủ 3248 stock-days thuộc 868 mã, replay native khớp audit đã lưu. Tất cả có MasterData trong universe mục tiêu; presence này không chứng minh quyền giao dịch. [empty_stock_days.csv](empty_stock_days.csv) có mã/sàn/ngày, raw refs, last valid pair trước từng ngày, nhóm và availability.

- A: 394 mã rỗng cả năm phiên (1.970 stock-days).
- B: 474 mã có cả phiên VALID và phiên rỗng (1.278 stock-days).
- C: 339 mã có lịch sử pair hợp lệ nhưng rỗng cả năm phiên; là tập con A. A không có pair lịch sử trong cửa sổ đã lưu: 55 mã; không đồng nghĩa chưa từng giao dịch.
- D: không có mã thay đổi universe trong 868 mã rỗng theo các tín hiệu hiện có; AMY/BMJ mới nằm ngoài nhóm rỗng. Không có tín hiệu không có nghĩa đã xác minh lifecycle toàn bộ.
- E: cả 868 mã cần xác minh nguyên nhân ít nhất một phiên. Nhóm thống kê không phải nguyên nhân chính thức.

| board | stock_days | valid_stock_days | empty_stock_days | empty_rate_pct |
|---|---|---|---|---|
| HNX | 1495 | 941 | 554 | 37.06 |
| HOSE | 2056 | 1892 | 164 | 7.98 |
| UPCOM | 4040 | 1510 | 2530 | 62.62 |
| ALL | 7591 | 4343 | 3248 | 42.79 |

Chuỗi thiếu được tính trên năm phiên 18,19,20,23,25/11, không theo ngày lịch, không nén ngày ngoài universe thành chuỗi liên tiếp; chỉ là chuỗi trong cửa sổ mục tiêu. Lịch sử kiểm tra bắt đầu 14/11/2025. Không dùng bản ghi tương lai để xác định last valid trước stock-day; BNW invalid không được tính là pair lịch sử hợp lệ.

Thử mới: ALT HNX 25/11 có pair VALID sau thời điểm checkpoint cũ; raw mới tách biệt, chưa merge. 17/18 stock-days rỗng được lấy mẫu vẫn rỗng sau truy vấn hợp lệ. Đây là mẫu có chủ đích, không suy rộng tỷ lệ 1/18 ra 3.248 stock-days.

DRH có quyết định đình chỉ bắt đầu 12/10, đã đọc trang scan 1–2; chưa có chuỗi hiệu lực/khôi phục đầy đủ để áp cho từng ngày tháng 11. ECI/GKM chỉ tìm thấy đầu mối thông báo; capture HTTPS thất bại kiểm tra chứng thư. Không dùng các trường hợp này để đổi EMPTY thành no-trade/ineligible. [official_status_review.csv](official_status_review.csv), [official_source_manifest.json](official_source_manifest.json).

Không tìm được tài liệu SSI quy định rằng HTTP 200/data rỗng là một chứng nhận no-trade cuối phiên. Không suy diễn từ thiếu record trong Parquet, catalog, ngày thứ Sáu hoặc giá tham chiếu tồn tại. Các nguồn thống kê hiện có chưa cung cấp đầy đủ event lifecycle theo mã/ngày.
