# Dynamic Subscription — nghiệm thu 19/11/2026

**Triển khai: PASS**. SSI thật ngoài phiên; nghiệm thu tải trade trong phiên còn PENDING.

| Revision | Số mã N | Topic SSI xác nhận | Connection ID | Raw commit line |
| --- | ---: | ---: | --- | ---: |
| 1 | 21 | 63 | 4b8e560e59984af89cc0b16af71a82b7 | 15 |
| 2 | 19 | 57 | 4b8e560e59984af89cc0b16af71a82b7 | 26 |
| 3 | 20 | 60 | 4b8e560e59984af89cc0b16af71a82b7 | 38 |

Một kết nối, reconnect=0. 108 kiểm thử đạt. Restart phục hồi snapshot phút và final giống nguyên bản. Replay 5 mã vẫn giống đủ 370 snapshot; dữ liệu gốc và module EOD/Market Regime/VN-Index không đổi.

## Bằng chứng

- [Raw SSI probe](../data/intraday/stock_trial_20/probes/4fc5ec2ef0b147b1a34183396b869796/2026-11-19/websocket_raw.jsonl)
- [Báo cáo JSON, kiểm tra và hash](dynamic_subscription_20261119.json)
- [Kết quả kiểm thử](dynamic_subscription_tests_20261119.txt)
- [Hướng dẫn sử dụng](../docs/dynamic_subscription.md)

## Giới hạn

- Real SSI probe was outside trading hours: no new trade data or full-session latency acceptance.
- Universe sizes change N; compare snapshots with their symbols/revision, not as a fixed market index.
- Changes persist within a session and restart; a new trading day starts from configured baseline twenty.
- If rollback cannot be confirmed, subscription_consistent=false until recovery; no success is fabricated.
