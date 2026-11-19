# Nâng cấp ảnh tin tức — 18/11/2026

## Rà soát và thiết kế

Repository dùng Python RSS (`src/news/rss_collector.py`, `news_processor.py`), SQLite (`storage.py`), Express/Python bridge (`Dashboard/localData.ts`, `scripts/export_react_dashboard.py`) và React (`RssNewsView`, `NewsArticleModal`, `MoversAndNews`). Khóa bài bằng hash URL chuẩn hóa, gộp feed membership; feed lỗi giữ dữ liệu cũ. Server kiểm tra RSS mỗi 15 phút, frontend đọc kho mỗi 60 giây; cache theo mtime/size DB/WAL và cửa sổ 60 giây. Không cần viết lại collector hoặc kiến trúc.

Thiết kế: thêm ứng viên ảnh vào processor và các cột ảnh vào bảng hiện tại; tác vụ enrichment riêng chạy sau khi RSS commit; component media dùng chung với skeleton/fallback và trạng thái theo đúng ID/URL. Bổ sung HTTP dùng chung cho DNS pinning/giới hạn/chuyển hướng thay vì cho URL bên ngoài đi thẳng qua requests. RSS vẫn có ETag/Last-Modified. Không có lịch hoặc dữ liệu ảnh trong pipeline tài chính.

## File thay đổi

- `configs/market_news.json`: allowlist, hạn mức tải và chính sách retry/cache.
- `src/news/news_processor.py`: thu ứng viên ảnh của từng RSS item.
- `src/news/storage.py`: backup/migration cộng thêm cột, giữ dữ liệu cũ; xuất metadata ảnh qua API.
- `src/news/rss_collector.py`: HTTP an toàn, giữ xử lý lỗi nguồn và chống trùng.
- `src/news/article_images.py` (mới): `extract_article_image`, kiểm tra ảnh, cache/retry và xử lý lô.
- `src/news/safe_http.py` (mới): allowlist, DNS pinning, robots, timeout, hạn mức, chuyển hướng.
- `scripts/enrich_news_images.py` (mới): chạy enrichment/backfill ứng viên từ raw RSS, báo cáo từng lô.
- `requirements-news.txt` (mới): Pillow; import Pillow chỉ khi kiểm tra ảnh, không chặn RSS nếu dependency ảnh bị thiếu.
- `Dashboard/localData.ts`: chạy worker ảnh riêng sau RSS; lỗi ảnh không làm lỗi trang thị trường.
- `Dashboard/src/types/market.ts`: metadata ảnh.
- `Dashboard/src/components/NewsImage.tsx` (mới): media chung, skeleton/lazy/fallback, alt, reset theo ID/URL.
- `Dashboard/src/components/NewsArtwork.tsx`: placeholder màu thương hiệu, ghi rõ ảnh mặc định.
- `Dashboard/src/components/views/RssNewsView.tsx`: ảnh bài thật, thumbnail, link gốc và preview riêng; màu đỏ/kem/vàng.
- `Dashboard/src/components/NewsArticleModal.tsx`, `MoversAndNews.tsx`: dùng media chung.
- `tests/test_news_images.py`, `Dashboard/tests/browser/newsImages.spec.ts`, fixture PNG kiểm thử và test RSS browser hiện có: kiểm thử mới/hồi quy.
- `docs/market_news.md`, `Dashboard/README.md`: vận hành, bảo mật, cache và giới hạn.

## Kết quả xác minh

- 52/52 bài trong SQLite có ảnh VALID, đều từ RSS; không có URL ảnh bị gắn cho nhiều bài khác nhau. Đây là kiểm tra tại thời điểm chạy, không cam kết nguồn ảnh luôn sẵn sàng.
- Đối chiếu 52 bài với backup trước migration: không mất ID, không đổi title/summary/published_at/publisher/attribution/category/symbols/tags/relevance/importance/title_key/first_seen. `last_seen` được collector cập nhật đúng hoạt động thu RSS.
- Ba feed RSS thực tế đều SUCCESS sau nâng cấp HTTP. Không truy cập lại RSS/HTML từ request dashboard.
- Nhánh Open Graph cũng đã kiểm tra bằng một bài CafeF thật khi không truyền ứng viên RSS: VALID, WebP 1200×743; chỉ đọc trong bộ nhớ, không lưu tệp ảnh hoặc HTML bài.
- 143 kiểm thử Python, 8 kiểm thử Node, 5 kiểm thử Playwright đạt; TypeScript và production build thành công. Các trường hợp OG/thiếu ảnh/403/404/timeout/SSRF có fixtures có thể tái hiện, không thêm tin mẫu vào database thật.
- So sánh SHA-256 của 88 tệp tài chính/phân tích/cấu hình đã được lưu trong baseline trước đó: không thay đổi.

## Giới hạn

Chỉ cho phép hai CDN ảnh đã kiểm tra. Chưa dùng selector ảnh nội dung. Không xác minh ngữ nghĩa ảnh bằng AI, chỉ dùng quan hệ ảnh/bài do RSS/OG cung cấp. Robots Vietstock trả 403 nên HTML fallback ở host này bị chặn, không tìm cách vượt. Không lưu/proxy ảnh; hotlink lỗi thì dùng placeholder. Quyền phát hành ảnh công khai/thương mại chưa được xác minh; phạm vi hiện tại là trình đọc RSS cục bộ, có ghi nguồn. Cache bảy ngày, retry ba lần cách sáu giờ, lô 10 bài; browser có thể fallback trước khi backend kiểm tra lại URL.
