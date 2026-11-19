# Market News — RSS CafeF và Vietstock

Module bổ trợ tin tức, độc lập với SSI, Market Breadth và Market Regime. Không cần API key hoặc dịch vụ AI. Không thay đổi dữ liệu giao dịch, pipeline EOD hoặc collector WebSocket.

Giao diện có tin nổi bật, điểm tin và thẻ bài viết. Ảnh thật lấy từ RSS hoặc Open Graph của đúng bài, kèm nguồn; thiếu ảnh sẽ dùng SVG mặc định VietPulse. Giữ màu đỏ trầm, đỏ pastel, vàng nhạt và nền kem. Ảnh chính có vùng 16:9, `object-fit: cover`; có skeleton, lazy loading, alt và fallback. Nhấn ảnh hoặc tiêu đề mở bài gốc; nút “Xem trích đoạn” mở cửa sổ nội bộ. Không thay đổi cách xếp hạng.

## Chạy và kiểm tra

Khi khởi động `Dashboard` bằng `npm.cmd run dev`, server chạy collector nền ngay sau khi mở cổng thành công, sau đó kiểm tra mỗi 15 phút. Collector dùng báo cáo lần chạy trước để tránh thu lại trước hạn. Giao diện đọc kho mỗi 60 giây; mở trang hoặc bấm làm mới không tải RSS trực tiếp.

Server phải tiếp tục chạy, máy phải có mạng và không sleep. Khi server dừng, lịch này cũng dừng; chưa tạo Windows Scheduled Task. Có thể chạy riêng từ root repository:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/collect_market_news.py
.venv\Scripts\python.exe -X utf8 scripts/collect_market_news.py --if-due
.venv\Scripts\python.exe -X utf8 scripts/enrich_news_images.py
```

Phụ thuộc ảnh: `.venv\Scripts\python.exe -m pip install -r requirements-news.txt`. Môi trường hiện tại đã có Pillow. Sau mỗi lượt kiểm tra RSS, server chạy tác vụ ảnh riêng; RSS được commit trước. Lỗi ảnh không làm mất tin. Chạy `enrich_news_images.py --backfill-rss` một lần để lấy ứng viên ảnh từ raw RSS đã lưu, không tải lại feed hoặc sửa nội dung bài.

Đặt biến môi trường `VIETPULSE_NEWS_AUTOCOLLECT=false` cho tiến trình Node nếu chỉ muốn đọc kho. Thời gian 15 phút là chu kỳ kiểm tra nguồn, không cam kết độ trễ xuất bản. Cấu hình tại `configs/market_news.json`.

`GET /api/market/news?date=2026-11-18&category=Cổ%20phiếu&symbol=FPT` đọc SQLite. Không truyền ngày nghĩa là hôm nay UTC+7; ngày không có tin trả danh sách trống, không lấy ngày khác thay thế. Tin RSS không dùng ngày EOD làm mặc định.

## Lưu trữ và xử lý

- `data/news/market_news.sqlite`: bài viết, quan hệ feed và trạng thái nguồn. Khóa theo URL chuẩn hóa; cùng bài ở hai feed Vietstock chỉ lưu một bài. Giao diện còn gộp tiêu đề trùng trong cùng nhà đăng/ngày; dữ liệu lưu không bị xóa.
- `data/news/raw/<feed>/<sha256>.xml`: phản hồi RSS nguyên bản theo nội dung. Chỉ dùng đoạn trích tối đa 30 từ và URL ảnh của đúng item; không lưu bản sao tệp ảnh hoặc toàn văn bài báo.
- `data/news/reports/latest.json` và báo cáo từng lượt: thời gian, tình trạng mỗi feed, số bài, lỗi và đường dẫn raw. Lỗi một nguồn không xóa tin đã lưu; trạng thái PARTIAL/ERROR hiển thị trên dashboard.
- Dùng ETag/Last-Modified, timeout, giới hạn phản hồi 2 MB, khóa collector riêng. Không sử dụng khóa của collector VN-Index.

Thời gian xuất bản phải có múi giờ; thiếu/sai ngày hoặc quá tương lai được loại. SQLite lưu UTC, bộ lọc ngày và giao diện dùng UTC+7. Lượt thu sau không đổi thời gian xuất bản thành thời gian thu.

Gắn mã từ danh mục SSI khi mã xuất hiện rõ trong tiêu đề; mã dễ nhầm như CEO cần ngữ cảnh cổ phiếu. Đây là nhận diện từ khóa, có thể bỏ sót tên doanh nghiệp hoặc gắn sai từ viết tắt. Chủ đề và mức liên quan dùng quy tắc minh bạch trong `news_processor.py`, chưa phải mô hình NLP đã đánh giá độ chính xác.

## Trích xuất và kiểm tra ảnh

`src/news/article_images.py::extract_article_image()` ưu tiên `media:content`, `media:thumbnail`, enclosure ảnh rồi `<img>` trong mô tả/content RSS. Không có ứng viên hợp lệ mới đọc HTML của chính URL bài và thử `og:image:secure_url`, `og:image`, `twitter:image`, `twitter:image:src`. URL tương đối được ghép với URL bài/phản hồi. Chưa dùng selector ảnh nội dung vì chưa xác minh selector đủ tin cậy; thiếu metadata sẽ dùng placeholder, không lấy ảnh bất kỳ trong trang.

Hostname ảnh cho phép: `cafefcdn.com`, `image.vietstock.vn`; hostname bài: `cafef.vn`, `www.cafef.vn`, `vietstock.vn`, `www.vietstock.vn`. Không mở rộng tự động cho CDN chưa xác minh. Bộ HTTP dùng DNS công khai và kết nối tới IP đã kiểm tra, giữ xác minh TLS hostname; chặn IP nội bộ, localhost, multicast, cổng lạ, userinfo, giao thức khác và đích chuyển hướng không hợp lệ. Tối đa hai chuyển hướng, timeout mỗi yêu cầu, deadline mỗi bài 15 giây và mỗi lô 45 giây. Tuần tự từng yêu cầu, không có tải đồng thời tới một website.

Đọc HEAD trước; ảnh tối đa 2 MB, HTML tối đa 1 MB, robots tối đa 64 KB. Chỉ chấp nhận Content-Type ảnh được hỗ trợ và định dạng tệp thực là JPEG/PNG/WebP, kích thước ít nhất 320×180, tối đa 20 triệu pixel. CDN có thể khai báo PNG nhưng trả JPEG: chỉ chấp nhận nếu cả MIME lẫn định dạng thực đều nằm trong ba loại này. Loại logo/banner/tracking theo URL và kiểm tra kích thước thực, không dựa riêng vào kích thước thumbnail ghi trong RSS. Bytes ảnh chỉ tồn tại trong bộ nhớ để xác minh, không được lưu, proxy hoặc xuất cho client.

Kiểm tra robots trước khi đọc HTML/ảnh, cache robots trong mỗi lô. Robots 404/410 được xử lý là chưa có quy tắc; 403/401, lỗi hoặc không đọc được thì không crawl host đó. Ngày 18/11/2026 robots của Vietstock trả 403 nên không đọc HTML ở host này; ảnh RSS ở `image.vietstock.vn` được xét theo robots riêng của CDN. RSS công bố chính thức được đọc theo cấu hình feed hiện có, tách khỏi bước crawl HTML. Không thực thi JavaScript hoặc vượt CAPTCHA/403/hotlink protection. Khi nhúng ảnh thất bại trên trình duyệt, chỉ hiện SVG mặc định, không đổi referrer hoặc chuyển sang proxy để vượt chặn.

Migration dùng `ALTER TABLE`, giữ nguyên các cột cũ và sao lưu bằng SQLite backup thành `market_news.before_images.sqlite` trước lần nâng cấp đầu có dữ liệu. Thêm `image_url`, `image_source`, `image_status`, `image_checked_at`, `image_candidates`, `image_attempts`, `image_width`, `image_height`, `image_error`. Trạng thái NOT_CHECKED/VALID/UNAVAILABLE; nguồn RSS/OPEN_GRAPH. API chỉ xuất `imageUrl` khi VALID cùng status/source/kích thước/thời điểm kiểm tra.

Ảnh VALID được cache bảy ngày; mỗi lô tối đa 10 bài. Lỗi thử lại sau ít nhất sáu giờ, tối đa ba lần thất bại liên tiếp. Thu lại bài không tạo bản ghi mới, không xóa ảnh đã xác minh hoặc đổi ngày xuất bản. URL ảnh đã gắn với bài khác bị từ chối; quy tắc bảo thủ này cũng có thể làm một bản đăng lại hợp lệ dùng placeholder. Không bảo đảm ngữ nghĩa ảnh bằng thị giác máy tính: sự liên quan được xác định qua RSS/metadata của chính bài, không qua ảnh tìm kiếm hoặc phỏng đoán.

Log ảnh tại `data/news/reports/images_latest.json` và báo cáo từng lô `images_<thời điểm>.json`, gồm ID bài, trạng thái, nguồn và lý do thất bại. Lỗi tải ảnh phát sinh riêng trong browser được xử lý tại component; trạng thái VALID trong DB là kết quả kiểm tra backend tại thời điểm ghi, không phải cam kết URL luôn truy cập được. Các bài mới vượt giới hạn lô sẽ chờ lượt kiểm tra kế tiếp, có placeholder trong thời gian chờ.

## Điểm nổi bật thử nghiệm

`S = 0.35R + 0.30I + 0.20T + 0.15C`, mỗi thành phần 0–100.

- R: 100 nếu tiêu đề có mã hoặc từ khóa thị trường; 70 nếu có từ khóa vĩ mô. Tin dưới 70 được bỏ.
- I: chính sách 95, vĩ mô 90, kết quả kinh doanh 80, cổ tức 75, thị trường 70, bình luận 40; quy tắc ưu tiên theo thứ tự trong mã nguồn.
- T: `100 × 2^(-tuổi_tin_giờ / 8)`, tính lại khi đọc kho.
- C: **0 khi chưa xác minh tính độc lập của nguồn**. Hai feed Vietstock không phải hai nguồn độc lập. Hai nhà đăng cùng tiêu đề chỉ được ghi nhận là trùng tiêu đề, không tự coi là xác nhận sự kiện.

Vì C đang bằng 0, điểm tối đa hiện tại là 85. Không phân bổ lại trọng số. Điểm không phải tác động giá, xác suất hoặc kết luận nhân quả. Không tự gán tin hiện tại để giải thích một Market Regime lịch sử.

## Nguồn và phạm vi sử dụng

Nguồn cấu hình: [CafeF chứng khoán](https://cafef.vn/thi-truong-chung-khoan.rss), [Vietstock chứng khoán](https://vietstock.vn/144/chung-khoan.rss), [Vietstock cổ phiếu](https://vietstock.vn/830/chung-khoan/co-phieu.rss). Chưa bật VnExpress.

[CafeF công bố RSS](https://cafef.vn/index.rss) yêu cầu ghi nguồn; giao diện dùng “Theo cafef”. [Vietstock công bố RSS](https://vietstock.vn/rss) mô tả việc đọc RSS. Phạm vi triển khai hiện tại là trình đọc cục bộ, tiêu đề/đoạn trích ngắn/liên kết bài gốc, không sao chép toàn văn. Việc có endpoint RSS không mặc nhiên cấp quyền tái xuất bản thương mại; chưa xác minh quyền cho việc phát hành công khai.

Ảnh được nhúng bằng URL nhà xuất bản cung cấp trong RSS/metadata, ghi nguồn và dẫn bài gốc; chưa có giấy phép tái sử dụng ảnh độc lập để phát hành công khai. Không lưu bản sao ảnh của bên thứ ba. Robots cho phép truy cập không được xem là giấy phép bản quyền.

## Kiểm thử

`tests/test_market_news.py` kiểm tra URL, HTML, múi giờ, lọc tin, gắn mã, điểm, loại trùng, HTTP 304, lỗi nguồn, lịch 15 phút và đọc kho không tự tạo dữ liệu. Fixtures chỉ phục vụ kiểm thử. Playwright kiểm tra API và giao diện bằng kho RSS thật đã thu, bộ lọc và liên kết bài gốc; tự động thu RSS bị tắt trong tiến trình kiểm thử.

`tests/test_news_images.py` kiểm tra ảnh RSS/OG, URL tương đối, thiếu metadata, 403/404/timeout, ảnh quá nhỏ, định dạng, metadata dung lượng, trùng ảnh, migration, cache/retry và DNS/chuyển hướng nội bộ. `Dashboard/tests/browser/newsImages.spec.ts` dùng ảnh fixture riêng và chặn request trong browser để kiểm tra skeleton, tải thành công, fallback 403, kích thước media và responsive; không ghi fixture vào kho tin thật.
