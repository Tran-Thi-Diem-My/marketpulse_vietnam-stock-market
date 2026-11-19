# Mở rộng thử nghiệm 20 mã — 19/11/2026

**Sẵn sàng vận hành: PASS**. Nghiệm thu trọn phiên 20 mã: **PENDING**.

Danh sách: FPT, HPG, SSI, TCB, VNM, ACB, BID, CTG, MBB, VPB, VCB, VHM, VIC, MWG, MSN, HDB, STB, VRE, GAS, PLX.

Đã xác nhận SSI thật 60/60 topic, 20/20 tham chiếu. Probe ngoài phiên chưa có trade, UNKNOWN=20. 93 kiểm thử đạt.

Tác vụ mới `MarketPulse-StockBreadth20-WebSocket` Ready, đã thực thi thật ngoài phiên, exit 0. Lịch tiếp theo: **20/11/2026 08:55 UTC+7**. Task 5 mã Disabled sau khi task mới được kiểm tra. Task VN-Index giữ nguyên XML/hash.

48 file dữ liệu/bằng chứng cũ và module được bảo vệ không đổi. Replay bằng core mới giữ nguyên toàn bộ 370 snapshot và kết quả cuối của 5 mã.

## Điều kiện triển khai

| Kiểm tra | Kết quả |
| --- | --- |
| five_stock_gate_8_of_8 | PASS |
| twenty_verified_ssi_symbols | PASS |
| real_ssi_sixty_topics | PASS |
| real_ssi_twenty_references | PASS |
| outside_session_does_not_invent_prices | PASS |
| tests_pass | PASS |
| legacy_real_replay_identical | PASS |
| protected_data_and_modules_unchanged | PASS |
| new_task_verified | PASS |
| old_schedule_disabled | PASS |
| vnindex_task_unchanged | PASS |
| next_session_prepared_empty | PASS |

## Theo dõi phiên tiếp theo

Mở `data/intraday/stock_trial_20/2026-11-20/report.json`, `breadth_latest.json`, `breadth_minutes.json`. Raw hiện rỗng và PREPARED_NOT_STARTED. Trong phiên kiểm tra 60 topic, tham chiếu 20 mã, trade tăng, checkpoint tiến, A+D+U+UNKNOWN=20 và anomaly/reconnect. Máy phải đăng nhập, có mạng, không sleep. Calendar chỉ có hiệu lực đến 30/11.

Chưa nghiệm thu giá/coverage trọn phiên, độ trễ hoặc nguồn lực máy cho nhóm 20. Chưa mở 50 mã. Không công bố breadth toàn thị trường từ nhóm này. Cần nghiệm thu dữ liệu thực 20 mã trước khi tăng tiếp.

## Bằng chứng

- [Báo cáo JSON và hash](stock_trial20_readiness_20261119.json)
- [Kiểm thử](stock_trial20_tests_20261119.txt)
- [Task Scheduler](stock_trial20_task_verified_20261119.json)
- [Hồi quy replay thật 5 mã](stock_trial20_legacy_replay_20261119.json)
- [Cấu hình](../configs/stock_breadth_trial.json)
- [Hướng dẫn vận hành](../docs/stock_trial_20.md)
