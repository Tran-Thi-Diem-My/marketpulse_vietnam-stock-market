# Khảo sát Dispersion, AAR và Net Breadth — 32 phiên

Đây là khảo sát giai đoạn đầu được giữ để đối chiếu. Bộ EOD hiện đã mở rộng lên [250 phiên](eod_history_250.md); bảng/biểu đồ khảo sát mới nằm trong `data/processed/dispersion_research/250_sessions/`. Các số dưới đây tiếp tục mô tả riêng bộ 32 phiên ban đầu.

## Phạm vi và kiểm định

Dữ liệu 01/10–13/11/2026, 32 phiên, bốn phạm vi ALL/HOSE/HNX/UPCOM, tạo 128 dòng. Nguồn biến động giá giữ `current_reference_fallback`. Có 28.165 mã–phiên hợp lệ và 71 UNKNOWN; toàn kỳ coverage theo số bản ghi 99,7485%. Không thêm giá trị giả cho các quan sát thiếu.

Đã kiểm định Dispersion trên 128 dòng: sai số tối đa khoảng 9,77e-15 điểm phần trăm so với phép tính trực tiếp; sai số đẳng thức moment thứ hai khoảng 3,55e-14. Toàn bộ cột chỉ báo cũ khớp baseline trước thay đổi trong tolerance số học 1e-10. Các test tính tay và edge cases được lưu ở `tests/test_return_dispersion.py`.

## Phân phối toàn thị trường

| Chỉ báo | Min | P25 | Trung vị | P75 | P90 | Max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dispersion (điểm %) | 3,7041 | 3,9355 | 4,2119 | 4,5030 | 4,7836 | 5,2675 |
| AAR (%) | 2,0317 | 2,1992 | 2,3455 | 2,4758 | 2,7009 | 2,8660 |
| Net Breadth (%) | −46,9645 | −11,5157 | −3,2511 | 5,8926 | 14,7727 | 39,9543 |

Mỗi phân phối dùng 32 giá trị theo phiên; không gộp 128 dòng như 128 phiên độc lập. Báo cáo CSV còn có mean, độ lệch chuẩn theo thời gian, P05/P10/P95, IQR, skewness, excess kurtosis và coverage.

## So sánh trung vị giữa các sàn

| Phạm vi | Dispersion (điểm %) | AAR (%) | Net Breadth (%) | Số mã hợp lệ mỗi phiên, min–max |
| --- | ---: | ---: | ---: | ---: |
| ALL | 4,2119 | 2,3455 | −3,2511 | 841–947 |
| HOSE | 2,1781 | 1,3984 | −9,7305 | 354–381 |
| HNX | 3,5224 | 2,1955 | −6,5384 | 186–205 |
| UPCOM | 5,9527 | 3,4465 | 5,2195 | 288–379 |

Mức Dispersion/AAR khác rõ trong mẫu giữa các sàn. Đây là lý do cần khảo sát từng sàn trước khi cân nhắc ngưỡng chung; chưa quy kết nguyên nhân cho một yếu tố cụ thể. Tập mã quan sát thay đổi theo phiên và giới hạn nguồn giá vẫn tồn tại.

## Quan hệ giữa ba chỉ báo

| Phạm vi | Pearson Dispersion–AAR | Spearman Dispersion–AAR |
| --- | ---: | ---: |
| ALL | 0,7320 | 0,7819 |
| HOSE | 0,8984 | 0,9362 |
| HNX | 0,9405 | 0,9527 |
| UPCOM | 0,9021 | 0,8677 |

Dispersion và AAR đi cùng nhau khá mạnh trong mẫu; nên thận trọng nếu đưa cả hai vào một điểm số vì có thể đếm trùng thông tin về độ lớn biến động. Hai chỉ báo vẫn khác định nghĩa và không đồng nhất về mặt toán học.

ALL có Pearson Dispersion–Net Breadth khoảng −0,0266, AAR–Net Breadth khoảng 0,0381. Đây chỉ là tương quan tuyến tính với Net Breadth có dấu. Không suy ra độc lập thống kê; quan hệ phi tuyến hoặc quan hệ với |Net Breadth| có thể tồn tại và chưa được kiểm định ở đây.

## Các phiên đáng xem lại

- Dispersion ALL cao nhất: 06/11/2026, 5,2675 điểm phần trăm.
- AAR ALL cao nhất: 21/10/2026, 2,8660%.
- Net Breadth ALL thấp nhất: 02/11/2026, −46,9645%; cao nhất: 04/11/2026, 39,9543%.
- Hai phiên Net Breadth trên vượt hàng rào 1,5×IQR trong mẫu. Đây là cờ khảo sát, không phải kết luận dữ liệu sai; không loại các phiên này khỏi thống kê.

## Biểu đồ và file tái lập

![Phân phối theo phạm vi](../data/processed/dispersion_research/distributions.png)

![Quan hệ AAR–Dispersion, màu biểu thị Net Breadth](../data/processed/dispersion_research/aar_dispersion_scatter.png)

Các file trong `data/processed/dispersion_research/`:

- `distribution_summary.csv`: thống kê cho 3 chỉ báo × 4 phạm vi.
- `correlations.csv`: Pearson/Spearman cùng số cặp quan sát.
- `extreme_sessions.csv`, `iqr_flags.csv`: các phiên cực trị và cờ IQR, giữ nguyên dữ liệu.
- `in_sample_percentile_ranks.csv`: thứ hạng trong toàn bộ mẫu 32 phiên, **chỉ để khảo sát**. Dùng toàn mẫu nên không dùng trực tiếp làm tín hiệu lịch sử/đánh giá ngoài mẫu.
- `daily_survey_input.csv`: dữ liệu phiên và coverage dùng khảo sát.
- `distributions.png/.svg`, `time_series.png`, `aar_dispersion_scatter.png`: biểu đồ xuất độc lập.
- `formula_validation.csv/.json`: kết quả kiểm định công thức, baseline và số UNKNOWN.

Tái lập bằng `scripts/build_market_indicators.py`, `scripts/validate_market_indicators.py` rồi `scripts/survey_market_indicator_distributions.py` (Python `-X utf8`, dependencies trong requirements).

**Giới hạn diễn giải:** 32 phiên là mẫu ngắn, các quan sát có thể phụ thuộc theo thời gian. Các phân vị và tương quan hiện tại là mô tả trong mẫu, chưa phải ngưỡng trạng thái ổn định hay bằng chứng dự báo. Không fit mô hình hoặc chốt quy tắc Tầng 2 trong bước này. Vấn đề cơ sở giá close tiếp tục được theo dõi theo [tài liệu đối chiếu](reference_price_validation.md).
