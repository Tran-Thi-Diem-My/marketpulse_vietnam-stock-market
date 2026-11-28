# Đề xuất coverage — DRAFT_NOT_APPROVED

Không sửa công thức, threshold hoặc mẫu số production trong giai đoạn này.

| Tập/đại lượng | Định nghĩa đề xuất | Khi thiếu bằng chứng |
|---|---|---|
| Listed universe | Các mã có hiệu lực niêm yết/đăng ký giao dịch theo ngày, loại instrument có nguồn | Không gọi catalog hiện tại là PIT listed universe đầy đủ |
| Eligible universe | Listed và được phép giao dịch theo phiên, có effective interval và supersession chain | UNKNOWN riêng; không tự loại mã rỗng |
| Verified no-trade | Eligible, nguồn chính thức xác nhận 0 giao dịch đúng ngày/phạm vi | Không biến thành FLAT/return=0 |
| Valid observations | Dữ liệu phục vụ chỉ báo vượt gate tương ứng | Giữ provenance và cơ sở giá |
| Unresolved | Chưa biết eligibility hoặc availability | Không che khuất bằng mẫu số nhỏ hơn |
| Excluded | Loại theo lifecycle/instrument hoặc quarantine được phê duyệt | Quarantine không đồng nghĩa INELIGIBLE |

Eligibility resolution rate chỉ có nghĩa khi có listed denominator đủ tin cậy và trạng thái theo ngày đã xác minh; hiện chưa thể công bố tỷ lệ đó như số liệu chính thức. Data availability rate đề xuất = (VALID + VERIFIED_NO_TRADE) / eligible, chỉ tính khi eligible đã được giải quyết, kèm UNKNOWN/INELIGIBLE riêng. Nguồn no-trade không đương nhiên đủ để tính return.

Hiện báo cáo `valid native pairs / same-date MasterData candidate stock-days`, không gắn nhãn availability của eligible universe. Stock-days VALID trong năm phiên là 4.343/7.591 = 57,21%; HOSE/HNX/UPCOM phải hiện riêng. Engine hiện tính return coverage trong panel quan sát được; tỷ lệ 100% trong panel không chứng minh đầy đủ listed/eligible universe. Gate UNRESOLVED hiện vẫn chặn publication; chưa thay gate.

Indicator-specific coverage cần phân biệt: breadth/median/EW/A-D/AAR/dispersion cần return hợp lệ; Up/Down Value cần cả return và totalMatchValue đúng phạm vi/cơ sở; MA5 cần năm phiên readiness; A/D Line cần chuỗi nguồn/origin nhất quán. VERIFIED_NO_TRADE không tự động thêm vào mẫu số quan sát hoặc UNCHANGED. INELIGIBLE chỉ tác động eligible denominator sau khi chính sách phê duyệt, vẫn giữ listed ledger.

Trading value coverage so với thị trường cần aggregate độc lập cùng sàn, instrument, match/deal, ngày và đơn vị. Hiện chỉ có mức đầy đủ trong panel, không có mẫu số thị trường độc lập đáng tin cậy; market value coverage phải UNKNOWN, không tự chia tổng quan sát cho chính nó.

Chưa đề xuất một threshold số mới. Trước khi áp dụng cần nghiên cứu sensitivity missingness theo từng sàn, tính ổn định label, lịch sử/quarantine và khả năng kiểm chứng universe; không chọn ngưỡng theo candidate đang bị chặn.
