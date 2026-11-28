# Availability policy — EOD_QUALITY_1C_V1

Theo policy_decision.txt, classification và coverage được phê duyệt triển khai; production publication vẫn không được phép. `resolve_stock_day` tách availability khỏi eligibility, lưu policy version, source hash, effective_at, observed_at, event IDs và supersession. Decision observed_at là thời điểm đánh giá; không trình bày nó như thời điểm dữ liệu đã biết trong lịch sử.

VALID dùng gate native OHLC/Summary hiện có; không suy từ Close đơn lẻ. INVALID_OHLCV/Summary/schema/close/volume mismatch → INVALID_DATA. Một nguồn thiếu hoặc xung đột → UNPAIRED_OR_CONFLICTING. Hai nguồn rỗng → EMPTY_UNRESOLVED. MISSING_DATA chỉ khi có chứng cứ expected activity mà record không có. Request lỗi không tự chứng minh đã có giao dịch.

VERIFIED_NO_TRADE yêu cầu eligible evidence, zero matched quantity/value có finality và đúng phạm vi, thời gian/identity/checksum. EXPLICIT_NO_TRADE sentinel từ gate hiện tại được giữ tương thích, reason code riêng; không tạo return 0, không thêm UNCHANGED và không sửa công thức. INELIGIBLE cần lifecycle interval đã rà supersession, không có trading-data contradiction. Cả phiên phải được bao phủ; sự kiện đình chỉ giữa ngày không tự loại toàn stock-day. Evidence có observed_at tương lai không được dùng trong replay as-of.

Tất cả bằng chứng status mới trong corpus hiện tại còn thiếu chuỗi hiệu lực đầy đủ, nên không import DRH/ECI/GKM thành eligibility tự động. Trong năm phiên mục tiêu, eligibility vẫn UNKNOWN và không có bulk no-trade/ineligible promotion.

Bounded fallback opt-in dùng client DailySSI có sẵn, tối đa hai transient attempts, max_pairs mặc định 3 (trần 10), technical hypothesis rõ ràng. Negative và RESERVED checkpoint được persist trước request; replay không phát sinh mạng cho cùng hypothesis. Crash không có kết quả chắc chắn → review, không retry vô hạn. Checksum sai → chặn. Giai đoạn 1C không gọi API fallback; chỉ dùng raw ALT đã có.
