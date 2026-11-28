# BNW và quarantine — phương án chờ phê duyệt

Ưu tiên A: nguồn adjusted được SSI sửa/xác nhận chính thức, versioned correction có đủ OHLC/volume/value/reference/summary, sau đó replay và kiểm tra lịch sử. Không sửa Open/High bằng suy đoán; không ghép unadjusted riêng một ngày.

B: whole stock-day quarantine là lựa chọn thận trọng để đánh giá tiếp nếu chưa đủ chứng cứ trường nào dùng được. Bản sao nghiên cứu đã bỏ đúng BNW UPCOM 14/04/2026; production không bị loại dòng. Nếu áp thật phải giữ immutable raw/history và sidecar quarantine record, ngày/sàn/mã, fields, original values, nguồn/checksum, rule/reason, impact scope, allowed usage, resolution, first_detected/last_checked và approval. Dữ liệu cách ly vẫn phải hiện trong completeness ledger; không dùng việc bỏ dòng để làm coverage tăng giả.

C: field-level quarantine Open/High làm panel chỉ báo hiện tại không đổi trong phép thử, nhưng không chứng minh Close/return/value đã đúng độc lập. Chỉ có đối chiếu cùng SSI, đồng thời Close/reference và Summary return thuộc khác chẩn đoán cơ sở giá. Chưa đủ cơ sở phê duyệt C; candle không thể được đánh dấu hợp lệ khi Open/High lỗi.

D: chuyển cơ sở giá phải thống nhất trên chuỗi và phạm vi đã duyệt, đối soát corporate actions, giá/giá trị/reference/returns; chưa thực hiện.

Khôi phục sau quarantine chỉ bằng correction evidence được pin, quyết định superseding có người/phê duyệt, replay toàn bộ dependency, regression và publication gate. Không xóa record quarantine cũ. Chưa triển khai module quarantine production; research omission không phải trạng thái chính thức hay quyết định miễn trừ.
