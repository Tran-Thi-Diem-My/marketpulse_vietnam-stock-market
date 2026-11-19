# marketpulse_vietnam-stock-market
Hệ thống phân tích nhịp và trạng thái thị trường chứng khoán Việt Nam.

Đồng bộ OHLCV EOD tự động lúc **16:30 giờ Việt Nam**: [cấu hình, chạy tay, backfill, retry và phục hồi](docs/daily_ohlcv_sync.md). Đã tích hợp trạng thái đồng bộ vào Dashboard. [Nghiệm thu SSI thực ngày 19/11/2026](docs/daily_ohlcv_acceptance_2026-11-19.md): **PARTIAL**; dữ liệu mới chưa được công bố vì phản hồi rỗng chưa xác minh và nến BNW lịch sử sai từ nguồn. Dashboard tiếp tục dùng phiên 17/11 đã lưu trước đó.

Lịch sử EOD hiện có **250 phiên (14/11/2025–17/11/2026), 229.914 mã–phiên**, đã cập nhật chỉ báo, Market Regime và dashboard. Thu thập SSI có checkpoint, staging và backup: [kết quả, cách tái lập và giới hạn dữ liệu](docs/eod_history_250.md).

Phương pháp chính thức cho 9 chỉ báo Tầng 1 (8 chỉ báo ban đầu và Return Dispersion): **current_reference_fallback** — ưu tiên tỷ lệ SSI, chỉ bù bằng `priceChange/refPrice × 100` khi đủ điều kiện; dữ liệu chưa xác định được giữ riêng và báo cáo coverage. Chi tiết tại [phương pháp và giới hạn dữ liệu](docs/reference_price_validation.md).

Kiến trúc: **Tầng 1 — Market Indicators → Tầng 2 — Market Regime Classification → Tầng 3 — Dashboard & Interpretation**. Xem [công thức Dispersion](docs/methodology.md) và [khảo sát 32 phiên](docs/dispersion_distribution_survey.md).

Tầng 2 đã triển khai 5 nhóm quy tắc Broad Rally, Narrow Rally, Broad Sell-off, Choppy và Quiet, kèm UNCLASSIFIED khi chưa đủ điều kiện. Xem [quy tắc, cấu hình và cách chạy](docs/market_regime_rules.md).

Collector VN-Index WebSocket độc lập: [cài đặt, lịch chạy 17/11/2026 và nghiệm thu AC-01–05](docs/vnindex_websocket.md). Raw/CSV chỉ ghi từ dữ liệu SSI nhận thật; số phiên dữ liệu là bằng chứng bổ sung, không cần đủ 5 phiên để chứng minh chức năng cơ bản.

Collector cổ phiếu thử nghiệm 5 mã HOSE chạy song song 08:55–15:05, có lịch Windows riêng từ 19/11/2026: [vận hành, kiểm tra dữ liệu và giới hạn pilot](docs/stock_pilot_collector.md). Chưa phải Net Breadth realtime toàn thị trường.

Dashboard cục bộ với 5 biểu đồ EOD và khu vực VN-Index Intraday riêng: [nguồn dữ liệu, UNCLASSIFIED và cách chạy](docs/dashboard_eod_intraday.md).

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.venv\Scripts\python.exe -X utf8 scripts/build_eod_dashboard_data.py
.venv\Scripts\python.exe -m streamlit run app.py
```

```powershell
.venv\Scripts\python.exe -X utf8 scripts/build_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/survey_market_indicator_distributions.py
```

Thanh khoản theo ngành ICB cấp 1 và mua/bán ròng khối ngoại EOD: [nguồn, công thức, coverage và cách tái lập](docs/money_flow_icb1.md). Chạy .venv\Scripts\python.exe -X utf8 scripts/build_money_flow.py sau khi hoàn tất run lịch sử.

Phân tích ngành tiếp tục dùng **ICB cũ của SSI — 10 ngành** khi coverage ICB 11 bằng 0%. Module ICB 11 được giữ riêng và **chưa nghiệm thu nguồn phân ngành thực tế**; các mã chưa có bằng chứng giữ `UNVERIFIED`. Xem [chính sách sử dụng, nguồn và cách chạy ICB 11](docs/industry_icb11.md).

Giao diện React trong `Dashboard/` đã nối với CSV của dự án: EOD theo sàn/phiên, 9 chỉ báo, lịch sử Market Regime, cổ phiếu, ngành SSI cũ và khối ngoại; tab Intraday đọc riêng dữ liệu VN-Index WebSocket. Chạy `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_dashboard.ps1`, mở `http://127.0.0.1:3000`. Xem [nguồn dữ liệu, giới hạn và kiểm tra giao diện](Dashboard/README.md).
