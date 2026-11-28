# Coverage threshold — nghiên cứu đã chạy, chưa đặt ngưỡng production

Thống kê lịch sử theo sàn: historical_coverage_by_board_session.csv và historical_coverage_distribution.csv. Mẫu expected lấy từ same-date MasterData/current+legacy stock identities; eligibility chưa xác minh, nên không gọi đây là phân phối coverage của eligible universe hoàn chỉnh.

Đã chạy 20 experiments trên 20 phiên lịch sử cuối đến 17/11, 1600 cặp sàn–phiên–experiment. Chỉ bỏ các hàng thực khỏi observed valid subset, không tạo giá/return/value. Giữ toàn bộ warm-up và origin trước đó, tính lại indicators và Market Regime bằng engine/config hiện có.

Các retention setting 99%,95%,90%,80% chỉ là cấu hình thí nghiệm, không phải đề xuất publish. Random có hai seed, so sánh missingness tập trung thanh khoản thấp, absolute return cực đoan, và nhóm ICB lớn nhất. Missingness theo sector có thể không đạt đúng số lượng mục tiêu; CSV lưu actual retention. Không mặc định missingness ngẫu nhiên đại diện thiếu dữ liệu thực.

Có 101 thay đổi research labels trong 1.600 phép so sánh. Xem threshold_missingness_trials.csv và threshold_sensitivity_summary.csv để đối chiếu từng sàn/phương án. Đây là nhãn trên pseudo-baseline quan sát được, không phải kiểm định accuracy nhãn toàn thị trường. Việc BNW không đổi label không chứng minh missingness khác là vô hại.

Chưa đủ PIT universe, true missing returns, mục tiêu sai số hoặc tiêu chí ổn định được duyệt để khuyến nghị threshold mới. Giữ ngưỡng engine hiện tại, không dùng tỷ lệ cao của một sàn che sàn khác. AC-CQ10 được ghi DEFERRED cho khuyến nghị threshold số; phương pháp và finite experiment đã hoàn tất.
