# Scoped Quality Gate — triển khai nghiên cứu, chưa kích hoạt production

1. Raw integrity: candidate/source manifest, identity, đường dẫn và checksum phải đạt; lỗi chặn tất cả scope phụ thuộc.
2. Stock-day/field: phân loại availability, giữ nguyên invalid và contradiction; field quarantine không miễn lỗi toàn stock-day khi chưa có xác minh riêng.
3. Board/session: kiểm tra HOSE/HNX/UPCOM theo ngày; unknown eligibility và unresolved không được che bằng coverage ALL. Expected session vắng phải xuất BLOCKED, không nén calendar.
4. Indicator: required field và numerator theo dependency map. Return cần hữu hạn, value cần cùng return và matched value không âm. Sidecar độc lập, không đổi mẫu số của engine. Ratio mẫu số bằng 0 vẫn undefined.
5. History/Regime: MA5 cần năm expected sessions đủ điều kiện; A/D Line cần toàn origin; Regime kiểm tra benchmark, MA20 previous, lagged Q25/Q75/history counts và các dependency. Chưa đủ bằng chứng → official label null, result INDETERMINATE/BLOCKED. Một label observed tính ra không được coi là VERIFIED.
6. Scoped publication: VERIFIED chỉ khi mọi gate áp dụng đạt. ALL cần cả ba sàn; HOSE tốt không làm ALL verified. PROVISIONAL chỉ dành cho observed single-session analytics có sidecar và hạn chế rõ ràng. Missing/invalid history không tự được nối vào verified history.

Publication status (VERIFIED/PROVISIONAL/BLOCKED) độc lập operational status (UPDATING/FAILED/STALE/UP_TO_DATE). Production flag luôn false trong giai đoạn này. Gate code không chọn một threshold coverage mới để candidate vượt kiểm định.

Expected count = stock candidates từ MasterData đúng ngày và catalog/legacy stock, union retained rows. Đây không phải PIT listed/eligible đã xác nhận. listed_count/eligible_count và value benchmark null nếu thiếu bằng chứng; coverage resolution không tự coi là 100%. Quarantine luôn còn trong completeness ledger và expected denominator; valid/indicator counts tách riêng, không làm completeness tăng giả.
