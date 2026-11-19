# Nâng cấp hỗ trợ ICB 11: chưa nghiệm thu nguồn phân ngành

Module mới hỗ trợ ICB cấp 1 hiện hành gồm 11 ngành, nhưng **chưa hoàn thành hệ phân ngành thực tế**: chưa có nguồn phân ngành từng mã được xác minh và được cấp quyền sử dụng. Không chuyển bảng SSI ICB 10 sang ICB 11 bằng đổi tên, tách nhóm hay suy diễn từ mã cũ.

## Chính sách sử dụng khi coverage ICB 11 bằng 0%

Theo lựa chọn của người dùng, tiếp tục sử dụng **ICB cấp 1 hệ cũ của SSI — 10 ngành** cho phân tích ngành khi coverage ICB 11 bằng 0%. Luồng hiện có `scripts/build_money_flow.py` tiếp tục tạo bảng `data/processed/money_flow/industry_icb1_legacy_flow_daily.csv`; chưa chuyển sang các bảng ICB 11 đang chờ nguồn.

Hiện snapshot ICB 11 có 0/1.517 mã VERIFIED, nên bảng ICB 10 là bảng ngành được chọn sử dụng. Khi trình bày phải ghi rõ **“ICB cũ của SSI — 10 ngành”**; không gọi đây là chuẩn ICB hiện hành. Bảng ICB 11 được giữ riêng, các mã vẫn UNVERIFIED và trạng thái nghiệm thu nguồn vẫn chưa hoàn thành. Việc coverage ICB 11 tăng lên sau này không tự động đồng nghĩa đủ điều kiện nghiệm thu hoặc được thay bảng đang sử dụng.

Đây là lựa chọn tiếp tục dùng pipeline ICB 10 đang có, không phải cơ chế tự trộn nhãn ICB 10 vào các mã UNVERIFIED của ICB 11. Các snapshot lịch sử, dữ liệu khối ngoại và chỉ báo toàn thị trường được giữ nguyên.

## Rà soát repository trước khi sửa

Đã kiểm tra `src/`, `scripts/`, `tests/`, `configs/`, `docs/`, `app.py` và các bảng xử lý. ICB 10 nằm ở `src/money_flow.py`, `scripts/build_money_flow.py`, `tests/test_money_flow.py` và snapshot `data/processed/money_flow/`. Market Breadth và Market Regime toàn thị trường chưa phụ thuộc bảng phân ngành này.

| File trong lần nâng cấp này | Thay đổi |
| --- | --- |
| `src/industry_icb11.py` | Thêm xác minh ánh xạ, thống kê và heatmap riêng |
| `scripts/build_industry_icb11.py` | Thêm pipeline offline, snapshot bất biến, kiểm thử và audit hash |
| `tests/test_industry_icb11.py` | Thêm kiểm thử ICB 11, không sửa kiểm thử ICB 10 |
| `configs/icb11_sources.json` | Ghi kết quả nghiên cứu nguồn và thử truy cập SSI |
| `docs/industry_icb11.md` | Nguồn, schema, công thức, giới hạn, cách nhập dữ liệu được cấp quyền |
| `README.md` | Thêm liên kết và cách chạy |

Không sửa `src/money_flow.py`, script ICB 10, các module Market Breadth/Market Regime, dữ liệu giao dịch, dữ liệu khối ngoại, bảng phân ngành SSI cũ hoặc dashboard. Không thay kiến trúc thư mục mã nguồn hiện có.

## Kiểm tra nguồn thực tế ngày 18/11/2026

| Nguồn | Bằng chứng | Kết luận hiện tại |
| --- | --- | --- |
| SSI REST v3 `securitiesByBoard` | Snapshot thu thập có 1.517/1.517 mã ICB bốn chữ số cũ; API tài liệu hóa `icbCode`, `icbName` | Nguồn hiện có chưa đáp ứng ICB 11; không suy rộng thành mọi dịch vụ SSI đều không có ICB 11 |
| SSI MCP `marketdata_list_sectors_data(level)` | Tài liệu có ngành và doanh nghiệp; thử POST `initialize` tới endpoint chính thức nhận HTTP 403, không gửi credentials | Chưa lấy được dữ liệu, chưa xác nhận hệ 10 hay 11. HTTP 403 không chứng minh ngành không tồn tại hoặc cụ thể nguyên nhân xác thực |
| LSEG/FTSE Russell | Nguồn sở hữu ICB, công bố cấu trúc 11 ngành và kênh tiếp cận dữ liệu qua sales/client | Phương án nguồn chính thức theo quyền được cấp. Chưa có export doanh nghiệp Việt Nam hoặc entitlement trong dự án |
| FireAnt | Hướng dẫn nhà cung cấp công bố cấp 1 có 11 ngành và tra mã cổ phiếu | Ứng viên cần export/API được nhà cung cấp cho phép. Trang hiển thị công khai không tự cấp quyền sao chép, lưu trữ hoặc tích hợp hàng loạt |
| FiinGroup | Tài liệu dữ liệu doanh nghiệp có `IcbCode` nhưng ví dụ là `3573` hệ cũ | Chưa xác minh được ICB 11; không xem là nguồn thay thế đã đáp ứng |

Nguồn đối chiếu:

- [SSI securitiesByBoard](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesByBoard).
- [SSI MCP: danh sách công cụ](https://mcp.ssi.com.vn/docs/huong-dan-tool/), [kết nối OAuth](https://mcp.ssi.com.vn/docs/ket-noi/), [điều khoản](https://mcp.ssi.com.vn/docs/dieu-khoan-su-dung/).
- [LSEG: cấu trúc và kênh cấp dữ liệu ICB](https://www.lseg.com/en/ftse-russell/industry-classification-benchmark-icb).
- [FireAnt: ngành nghề](https://fireant.vn/huong-dan/thi-truong/nganh.html), [điều khoản sử dụng](https://accounts.fireant.vn/termsofuse).
- [FiinGroup: dữ liệu doanh nghiệp](https://datafeed.fiingroup.vn/api-datafeed-en/api-corporate/business-profile/business-profile/overview-of-organization).

Người dùng xác nhận chưa có nguồn ICB 11 được cấp quyền. Do đó không mua gói, không liên hệ nhà cung cấp thay người dùng, không trích xuất API riêng hoặc dùng token không được cấp cho dự án. Đọc được taxonomy hoặc thư viện có giấy phép mã nguồn mở không đồng nghĩa có quyền sử dụng dữ liệu doanh nghiệp của nhà cung cấp.

## Tạo snapshot và kiểm tra

Dùng môi trường có dependencies dashboard hiện có để tạo HTML Plotly:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.venv\Scripts\python.exe -X utf8 scripts/build_industry_icb11.py --snapshot-id 20261118_icb11_validated_pending_source
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_industry_icb11 -v
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -q
```

Snapshot `20261118_icb11_validated_pending_source` đã tạo có 1.517 mã, **0 VERIFIED, 1.517 UNVERIFIED, coverage 0%**. Thống kê chạy trên 229.914 mã–phiên của 250 phiên 14/11/2025–17/11/2026. Có 12.000 dòng tổng hợp: 11 hàng ngành chuẩn và một nhóm `UNVERIFIED` cho mỗi sàn/ngày quan sát, cùng phạm vi `ALL`. Nhóm chưa xác minh giữ toàn bộ giá trị cần đối chiếu; không coi nó là ngành thứ 12. Audit hash 5.993 file được bảo vệ trước/sau chạy đạt PASS. Snapshot ban đầu cũng được giữ nguyên, không ghi đè khi chạy bản xác minh này.

Mỗi lần chạy phải dùng ID mới hoặc bỏ `--snapshot-id` để tạo ID UTC duy nhất. Nếu snapshot đã tồn tại, script dừng; không ghi đè phiên bản cũ. Đường dẫn chỉ được phép nằm trong repository. Script tự chạy kiểm thử ICB 11 trước khi xuất và kiểm tra hash các file được bảo vệ trước/sau; lỗi thì không phát hành manifest hoàn thành.

Đầu ra tham chiếu:

```text
data/reference/icb11/<snapshot-id>/stock_industry_icb11.csv
data/reference/icb11/<snapshot-id>/icb11_taxonomy.csv
```

Đầu ra thống kê:

```text
data/processed/industry_icb11/<snapshot-id>/industry_icb11_daily.csv
data/processed/industry_icb11/<snapshot-id>/classification_coverage_daily.csv
data/processed/industry_icb11/<snapshot-id>/heatmap_cells.csv
data/processed/industry_icb11/<snapshot-id>/heatmap_net_breadth.html
data/processed/industry_icb11/<snapshot-id>/preserved_inputs.json
data/processed/industry_icb11/<snapshot-id>/manifest.json
```

HTML là tệp độc lập, chưa tích hợp app. Khi coverage bằng 0, heatmap không tô màu các ngành và có chú thích không có quan sát ngành đã xác minh. Không dùng 0 để che tình trạng thiếu phân ngành.

## Bảng `stock_industry_icb11.csv`

| Cột | Ý nghĩa |
| --- | --- |
| `symbol` | Mã cổ phiếu duy nhất trong danh mục |
| `industry_code` | Mã cấp 1 hiện hành, chỉ điền khi VERIFIED |
| `industry_name`, `industry_name_vi` | Tên tiếng Anh và tiếng Việt của ngành |
| `source` | Mã nguồn dữ liệu, hoặc NONE khi chưa có |
| `classification_version` | Phiên bản/snapshot nhà cung cấp; UNRESOLVED khi chưa có |
| `verification_status` | VERIFIED hoặc UNVERIFIED |
| `verification_reason` | Bằng chứng đã kiểm tra hoặc lý do chưa xác minh |
| `classification_as_of` | Thời điểm phân loại được nguồn xác nhận |
| `source_url`, `dataset_sha256` | Tham chiếu nguồn và hash export đã được rà soát |
| `candidate_industry_code`, `candidate_industry_name` | Đề xuất chưa đủ bằng chứng, không được dùng để gộp ngành |

Giữ mã dưới dạng chuỗi khi đọc CSV. Không có dữ liệu ngành chính thức thì để trống mã/tên hiệu lực và gán `UNVERIFIED`, không sao chép mã ICB 10 vào cột ICB 11.

## Nhập dữ liệu được xác minh sau này

CSV nhập cần cột `symbol,industry_code,industry_name,source,classification_version,verification_status`. Chỉ nhận mã cấp 1 hiện hành: `10,15,20,30,35,40,45,50,55,60,65`. Tên ngành phải khớp mã theo taxonomy. Mã cũ bốn chữ số bị từ chối; module không có crosswalk suy diễn. Mã ngoài danh mục hoặc ánh xạ trùng cũng bị từ chối.

```powershell
.venv\Scripts\python.exe -X utf8 scripts/build_industry_icb11.py --classifications <export.csv> --source-review <review.json>
```

Manifest rà soát nguồn cần các trường sau:

```json
{
  "source_id": "REPLACE_WITH_REAL_PROVIDER",
  "source_url": "https://provider.example/classification-evidence",
  "taxonomy": "ICB11",
  "industry_codes": ["10", "15", "20", "30", "35", "40", "45", "50", "55", "60", "65"],
  "classification_version": "REPLACE_WITH_PROVIDER_VERSION",
  "classification_as_of": "REPLACE_WITH_SOURCE_DATE",
  "dataset_sha256": "REPLACE_WITH_EXACT_REVIEWED_EXPORT_HASH",
  "review_status": "UNVERIFIED",
  "reviewed_by": "",
  "reviewed_at": "",
  "usage_permission": "NOT_CONFIRMED",
  "permission_evidence": "",
  "classification_evidence": ""
}
```

Đây là mẫu cố ý chưa đủ điều kiện nhập VERIFIED. Chỉ sau khi kiểm tra phân ngành doanh nghiệp thực tế và quyền dùng cho phân tích cục bộ mới ghi `review_status=VERIFIED`, `usage_permission=AUTHORIZED_LOCAL_ANALYSIS`, người/ngày rà soát và tham chiếu bằng chứng. Không đưa mật khẩu, token, API key vào manifest. Chương trình kiểm tra tính đầy đủ, hash, phiên bản và sự nhất quán; nó không tự xác thực hợp đồng hay thay thế việc rà soát quyền sử dụng. Phân loại đầu vào được ghi VERIFIED mà không có source review sẽ vẫn chỉ thành đề xuất UNVERIFIED, không xuất hiện như ngành đã xác minh.

Chỉ bản ghi được xác minh của đúng nguồn/phiên bản mới trở thành nhãn hiệu lực. Mã vắng trong export luôn giữ UNVERIFIED. Export và review được lưu trong snapshot mới để kiểm tra lại được. Không thu thập hàng loạt một nguồn thay thế trước khi có quyền phù hợp.

## Thống kê và giới hạn diễn giải

- Thanh khoản: tổng khối lượng khớp lệnh `securitiesSummary.totalMatch`, không suy từ giá trị/close.
- Giá trị giao dịch: `totalMatchValue`, chỉ phần khớp lệnh; chưa phải tổng bao gồm thỏa thuận, không phải tiền ròng vào ngành. Giữ nguyên đơn vị SSI, không tự đổi hệ số.
- Độ rộng: lấy `return_pct` chính thức đã tính ở panel, giữ nguyên UNKNOWN. `Net Breadth = (n_up - n_down) / n_valid_returns × 100`; EW và median chỉ tính trên lợi suất hữu hạn. Không dùng giá close hoặc bảng ICB cũ để tính lại lợi suất.
- `matched_value`, `matched_volume` chỉ có khi nhóm đầy đủ dữ liệu. `observed_matched_*` thể hiện phần quan sát hợp lệ. Khối lượng âm, vô hạn hoặc không nguyên không hợp lệ. Không bù dữ liệu thiếu bằng 0.
- Tỷ trọng thanh khoản ngành dùng tổng cùng sàn/ngày, **bao gồm nhóm UNVERIFIED**. Mẫu số 0 hoặc chưa đầy đủ thì tỷ trọng để trống.
- Coverage riêng theo số mã trong danh mục, mã–phiên quan sát và tỷ trọng giá trị quan sát đã phân ngành. Không đồng nhất các mẫu số này, không loại UNVERIFIED để làm đẹp coverage.
- Dữ liệu phân ngành mới là snapshot. Áp dụng lên 250 phiên chỉ là phân tích hồi cứu theo snapshot, ghi rõ `SNAPSHOT_APPLIED_TO_HISTORY_NOT_POINT_IN_TIME`. Chưa có lịch sử thành viên ngành theo ngày, chưa đủ dùng làm backtest không có lookahead. Survivorship bias của danh mục cổ phiếu hiện tại vẫn tồn tại.
- `make_heatmap(stats, board, metric)` hỗ trợ Net Breadth, EW Return, giá trị/khối lượng khớp lệnh và tỷ trọng. Nhóm ngành không có quan sát có số mã bằng 0 nhưng chỉ tiêu đo lường để trống.

## Nghiệm thu

24 kiểm thử ICB 11 và toàn bộ 99 kiểm thử của repository đã PASS. Kiểm thử dữ liệu giả lập chỉ kiểm tra logic, không phải bằng chứng phân ngành doanh nghiệp thực tế. Bộ kiểm thử toàn repository cần quyền tạo/xóa thư mục tạm Windows; lần chạy sandbox bị hạn chế thư mục tạm, lần chạy ngoài sandbox đã PASS.

Đối chiếu dữ liệu thật phải giữ tổng khối lượng, giá trị khớp lệnh, số mã và số mã tăng/giảm/đứng giá trước/sau gộp ngành, bao gồm UNVERIFIED. `preserved_inputs.json` và manifest ghi hash các file lịch sử trong `data/raw`, các bảng xử lý cũ và module cốt lõi được bảo vệ. Nhánh output mới và thư mục Intraday đang ghi dữ liệu được tách khỏi audit này.

Điều kiện `COMPLETE` trong pipeline gồm: nguồn và quyền sử dụng đã được rà soát, toàn bộ mã trong danh mục đã VERIFIED, kiểm thử đạt, đối chiếu đạt và file được bảo vệ giữ nguyên. Nguồn chưa xác minh thì trạng thái luôn là **`INCOMPLETE_AWAITING_VERIFIED_SOURCE`**, kể cả các kiểm thử kỹ thuật đều đạt. Coverage chưa đủ thì dùng `INCOMPLETE_UNVERIFIED_STOCKS`, không tự nâng thành hoàn thành.
