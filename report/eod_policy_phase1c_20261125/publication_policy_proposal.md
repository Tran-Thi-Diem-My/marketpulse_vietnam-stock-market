# Publication policy proposal — kết quả cần xem xét trước production

Hai lớp đã được stage tách biệt trong C5/layers của research environment, mỗi lớp có active_manifest.json, manifest, analytics long format và coverage sidecar riêng. Verified hiện không có scope mới đủ điều kiện. Provisional không được seed/append verified history và không có official Market Regime label bị chặn.

Các phiên 18,19,20,23,25/11: bảy chỉ báo đơn phiên trên HOSE/HNX/UPCOM/ALL có thể trình bày trong một chế độ nghiên cứu/provisional rõ ràng: Net Breadth, Median Return, EW Return, A/D Ratio, AAR, Up/Down Matched Value Ratio và Return Dispersion. Phải ghi đây là tập quan sát hợp lệ, ngày dữ liệu, số expected/valid/unresolved, eligibility UNKNOWN, return/value basis và denominator. Không gọi đây là độ rộng đầy đủ thị trường hay kết quả Verified.

Net Breadth MA5, Cumulative A/D Line và Market Regime của các phiên mục tiêu vẫn BLOCKED bởi dependency lịch sử/eligibility chưa xác minh. Lớp Verified active hiện tại đến 17/11 được giữ nguyên; đó là baseline được kế thừa, không phải chứng nhận lại toàn lịch sử dưới policy 1C.

Các quyết định đã phê duyệt (classification, sidecar, fallback có giới hạn, scoped-gate nghiên cứu, BNW whole-day nghiên cứu) không cần xin lại. Còn cần xem xét trước activation: triển khai giao diện/consumer cho Provisional, approval riêng áp quarantine production và quy tắc revision verified history, scoped publication production contract, source lifecycle/PIT coverage và cutoff/finality. Chưa chọn threshold số mới. Không có quyết định nào ở đây tự cho phép cập nhật active pointer.

BNW ưu tiên correction adjusted chính thức nếu có. Whole-day quarantine là phương án thử nghiệm đã được cho phép, provenance và source history giữ nguyên; field-level không phải lựa chọn production mặc định. Khi có correction phải kiểm tra authority/price basis/checksum/identity/pair, append superseding registry event, tính lại dependency rồi gate; không restore/publish tự động chỉ vì một endpoint trở lại HTTP 200.

Hạ tầng có thể tiếp tục ngay trong test: Session Ledger, gap giữa chuỗi, bounded backfill, calendar có nguồn/hiệu lực, trigger tách cutoff, path normalization và Storage Adapter. Không upload SSI, tạo dịch vụ có phí hoặc kích hoạt scheduler. Thay đổi đồng thời trong workspace được ghi riêng trong preservation_and_replay.json; không coi kiểm thử 1C là nghiệm thu toàn bộ Giai đoạn 2/cloud.
