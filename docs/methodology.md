# Phương pháp phân tích và kiến trúc ba tầng

## Kiến trúc đã thống nhất

1. **Tầng 1 — Market Indicators:** chuẩn hóa dữ liệu và tính chỉ báo mô tả theo phiên/sàn. Hiện có 9 chỉ báo: Net Breadth, Median Return, Equal-Weighted Return, A/D Ratio, Average Absolute Return, Up/Down Trading Value, Net Breadth MA5, Cumulative A/D Line và Return Dispersion mới bổ sung.
2. **Tầng 2 — Market Regime Classification:** kết hợp các chỉ báo để nhận diện trạng thái thị trường. Khảo sát phân phối hiện tại chưa phải quy tắc hay ngưỡng phân loại đã kiểm định.
3. **Tầng 3 — Dashboard & Interpretation:** trực quan hóa, so sánh và giải thích diễn biến thị trường.

## Dữ liệu đầu vào dùng chung

Dùng [current_reference_fallback](reference_price_validation.md): ưu tiên `priceChangePercentage` hữu hạn của SSI, chỉ bù bằng `priceChange/refPrice × 100` khi đủ điều kiện. `r_i,t` dưới đây là tỷ lệ thay đổi giá theo dữ liệu này (lưu ở cột `return_pct`), không mặc nhiên là total return. Không bù bằng close hoặc close trước đó.

Với mỗi sàn và phiên t, S_t là tập mã có r_i,t hữu hạn, N_t là số mã hợp lệ; các mã UNKNOWN bị loại khỏi S_t, không coi là đứng giá. Độ bao phủ là N_t / tổng số mã–phiên quan sát của nhóm. Mẫu số này không chứng minh coverage so với toàn bộ mã niêm yết/đăng ký giao dịch trên thực tế. Tập hiện tại có 71 mã–phiên thiếu.

## Return Dispersion (độ phân tán chéo)

Chọn độ lệch chuẩn chéo, trọng số bằng nhau, quanh Equal-Weighted Return:

\[
\bar r_t=\frac{1}{N_t}\sum_{i\in S_t}r_{i,t},\qquad
Dispersion_t=\sqrt{\frac{1}{N_t}\sum_{i\in S_t}(r_{i,t}-\bar r_t)^2}.
\]

- Cột: `return_dispersion_pct`. Đơn vị là **điểm phần trăm**, vì r đầu vào lưu theo phần trăm (giá trị 2 nghĩa là 2%).
- Dùng `ddof=0`: mô tả toàn bộ tập mã hợp lệ quan sát trong phiên, không dùng mặc định `ddof=1` của pandas và không annualize.
- N=0: NaN; N=1: 0 theo công thức, nhưng một mã không đủ để diễn giải sự phân hóa thị trường. Luôn đọc cùng n_valid và coverage.
- ALL tính từ toàn bộ quan sát cổ phiếu hợp lệ của ba sàn, mỗi mã–phiên cùng trọng số; không lấy trung bình ba dispersion theo sàn.
- Đây là phân tán **giữa các mã trong một phiên**, khác độ lệch chuẩn biến động của một chuỗi thời gian, khác CSAD (độ lệch tuyệt đối quanh trung bình) và khác AAR.

Lựa chọn độ lệch chuẩn chéo phù hợp với một định nghĩa Return Dispersion được dùng trong nghiên cứu [Stock market dispersion, the business cycle and expected factor returns](https://www.sciencedirect.com/science/article/pii/S0378426615001557). Có các định nghĩa khác trong tài liệu; ví dụ [Verousis & Voukelatos](https://repository.essex.ac.uk/24170/1/CSD_wp_4.pdf) dùng độ lệch tuyệt đối làm biến chính. Dự án chọn rõ công thức trên, không mặc định mọi nghiên cứu dùng cùng một công thức.

## So sánh với AAR và Net Breadth

\[
AAR_t=\frac{1}{N_t}\sum |r_{i,t}|,\qquad
NetBreadth_t=100\frac{N_{up,t}-N_{down,t}}{N_t}.
\]

AAR đo độ lớn biến động quanh 0; Dispersion đo mức phân tán quanh trung bình của phiên. Ví dụ [2%, 2%] có AAR=2%, Dispersion=0; [-2%, 2%] có AAR=2%, Dispersion=2 điểm phần trăm. AAR cao không tự nó cho biết các mã cùng hướng hay phân hóa. Dispersion cao cũng có thể do một nhóm ngoại lệ, nên không tự đủ để kết luận trạng thái thị trường.

Đẳng thức kiểm tra:

\[
Dispersion_t^2+\bar r_t^2=\frac{1}{N_t}\sum r_{i,t}^2.
\]

Các đại lượng có quan hệ toán học và có thể tương quan cao; bổ sung Dispersion không mặc nhiên tạo ra tín hiệu độc lập với AAR.

## Kiểm định và khảo sát

```powershell
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_return_dispersion.py
.venv\Scripts\python.exe -X utf8 scripts/build_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/validate_market_indicators.py
.venv\Scripts\python.exe -X utf8 scripts/survey_market_indicator_distributions.py
```

Kiểm định công thức dùng phép tính tổng bình phương thủ công và đẳng thức moment thứ hai, kiểm tra dữ liệu thiếu, một mã, các ví dụ tính tay, bất biến khi dịch chuyển và ALL gộp đúng. File baseline trước khi bổ sung dispersion dùng để xác nhận các cột cũ không thay đổi. Kết quả tại `data/processed/dispersion_research/formula_validation.csv` và `.json`.

Khảo sát thống kê sử dụng các giá trị **theo phiên**, mỗi phiên cùng trọng số; mỗi phạm vi có 32 quan sát. `temporal_sample_std` trong báo cáo thống kê dùng ddof=1 để mô tả biến thiên theo thời gian, khác dispersion chéo dùng ddof=0. Phân vị nội suy tuyến tính; Pearson/Spearman là mô tả trong mẫu, không phải kiểm định nhân quả hay giá trị dự báo. Xem [kết quả khảo sát](dispersion_distribution_survey.md).
