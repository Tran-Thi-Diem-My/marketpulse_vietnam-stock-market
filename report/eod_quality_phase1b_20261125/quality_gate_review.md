# Quality gate theo phạm vi — DRAFT_NOT_APPROVED

| Lớp | Hành vi đề xuất để thảo luận | Hiện trạng |
|---|---|---|
| Raw integrity | Checksum/path/schema identity sai phải chặn mọi output phụ thuộc | Giữ gate hiện tại |
| Stock-day | Invalid/unpaired tách no-trade/ineligible; quarantine chỉ sau approval | BNW vẫn là invalid retained history |
| Board/session | Xác minh universe/status và unresolved theo từng sàn; không lấy HOSE che UPCOM | 3.248 EMPTY chưa được miễn trừ |
| Indicator | Readiness theo dependency và coverage đúng định nghĩa; thiếu volume không tự làm 0 | Không thay mẫu số/công thức |
| Market Regime | Tất cả core features, MA20/Q25/history và benchmark phải đủ/nhất quán | Không đổi threshold/rule |
| Release | Atomic publication chỉ khi mọi phạm vi công bố đủ điều kiện, version/manifest đầy đủ | Không gọi publish, giữ active 17/11 |

Lỗi giá lịch sử không được tự coi là chỉ ảnh hưởng một candle: A/D Line thay đổi xuyên suốt phần sau; MA5 tối đa năm phiên; liquidity MA20 và phân vị mở rộng cần replay feature và regime. Bản sao nghiên cứu BNW không đổi labels trên dữ liệu hiện có không phải bằng chứng để miễn gate cho các quan sát chưa xác minh khác.

Một release theo phạm vi có thể là thiết kế tương lai, nhưng cần manifest readiness cho sàn/phiên/chỉ báo, contract dashboard/consumer, chuỗi origin, cách trình bày partial và nguyên tắc ALL phụ thuộc đủ ba sàn. Chưa triển khai hoặc áp dụng; không cho phép chia nhỏ release chỉ để né BNW/unresolved.
