"""Local phase-1 evidence checks; never publishes or changes any input dataset."""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.eod_sync.collect import read_pages
from src.eod_sync.core import atomic_json
from src.eod_sync.recovery import verify_manifest

OUT = Path(__file__).resolve().parent


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def compare_history(old, new, name, keys, columns=None):
    a = pd.read_csv(old / name)
    b = pd.read_csv(new / name)
    b = b[b.tradingDate.le('2026-11-17')]
    a = a.sort_values(keys).reset_index(drop=True)
    b = b.sort_values(keys).reset_index(drop=True)
    cols = columns or list(a.columns)
    mismatches = []
    if len(a) != len(b) or a.duplicated(keys).any() or b.duplicated(keys).any():
        return {'status': 'FAIL', 'old_rows': len(a), 'new_rows': len(b), 'reason': 'Key count/duplicates'}
    for col in dict.fromkeys(keys + cols):
        if col not in b:
            mismatches.append({'column': col, 'reason': 'Missing column'})
            continue
        if pd.api.types.is_numeric_dtype(a[col]) and pd.api.types.is_numeric_dtype(b[col]):
            eq = np.isclose(a[col], b[col], rtol=1e-10, atol=1e-10, equal_nan=True)
        else:
            eq = a[col].fillna('<NULL>').astype(str).eq(b[col].fillna('<NULL>').astype(str)).to_numpy()
        if not eq.all():
            mismatches.append({'column': col, 'rows': int((~eq).sum())})
    return {'status': 'PASS' if not mismatches else 'FAIL', 'historical_rows': len(a),
            'columns_checked': list(dict.fromkeys(keys + cols)), 'mismatches': mismatches}


def main():
    result = json.loads((OUT / 'daily_supplement/recovery_result.json').read_text())
    first = json.loads((OUT / 'recovery_result.json').read_text())
    original = ROOT / first['source_run']
    run = ROOT / result['recovery_run']
    candidate = ROOT / result['result']['candidate']
    active_before = json.loads((OUT / 'active_before.json').read_text())
    active_after = json.loads((ROOT / 'data/eod_sync/active.json').read_text())
    active = ROOT / active_before['release']
    before_hashes = json.loads((OUT / 'source_before.json').read_text())
    changes = [name for name, sha in before_hashes.items()
               if not (ROOT / name).exists() or digest(ROOT / name) != sha]
    active_manifest = json.loads((active / 'manifest.json').read_text())
    mismatches = [name for name, sha in active_manifest['output_sha256'].items()
                  if digest(active / name) != sha]
    checks = {
        'active_pointer_unchanged': active_before == active_after,
        'source_files': {'checked': len(before_hashes), 'changed': changes,
                         'status': 'PASS' if changes == ['src/eod_sync/collect.py'] else 'FAIL'},
        'active_release': {'checked': len(active_manifest['output_sha256']), 'mismatches': mismatches,
                           'status': 'PASS' if not mismatches else 'FAIL'},
        'original_raw': verify_manifest(original),
        'first_recovery_raw': verify_manifest(ROOT / first['recovery_run']),
        'final_recovery_raw': verify_manifest(run),
        'historical_prefix': {},
    }
    old, new = active / 'processed', candidate / 'processed'
    specs = [
        ('market_ohlcv_full.csv', ['board', 'symbol', 'tradingDate'], None),
        ('securities_summary_full.csv', ['board', 'symbol', 'tradingDate'], None),
        ('market_stock_daily.csv', ['board', 'symbol', 'tradingDate'], None),
        ('market_indicators_daily.csv', ['board', 'tradingDate'], None),
        ('market_regimes_daily.csv', ['board', 'tradingDate'], None),
        ('market_index_returns.csv', ['board', 'tradingDate'], None),
    ]
    for name, keys, cols in specs:
        checks['historical_prefix'][name] = compare_history(old, new, name, keys, cols)
    manifest = json.loads((candidate / 'manifest.json').read_text())
    checks['financial_formula_hashes'] = manifest['formula_sha256']
    checks['regime_config_sha256'] = manifest['regime_config_sha256']
    checks['status'] = 'PASS' if (checks['active_pointer_unchanged'] and
        all(checks[k]['status'] == 'PASS' for k in ('source_files', 'active_release', 'original_raw',
                                                   'first_recovery_raw', 'final_recovery_raw')) and
        all(c['status'] == 'PASS' for c in checks['historical_prefix'].values())) else 'FAIL'
    atomic_json(OUT / 'preservation_and_replay.json', checks)

    keys = ['tradingDate', 'board', 'symbol']
    before = pd.read_csv(original / 'stock_day_audit.csv')
    after = pd.read_csv(run / 'stock_day_audit.csv')
    transitions = before.merge(after, on=keys, suffixes=('_before', '_after'), validate='one_to_one')
    if len(transitions) != len(before):
        raise ValueError('Stock-day key lost')
    transitions.to_csv(OUT / 'stock_day_transitions_final.csv', index=False, encoding='utf-8-sig')
    atomic_json(OUT / 'transition_counts_final.json', transitions.groupby(
        ['result_before', 'result_after']).size().rename('count').reset_index().to_dict('records'))
    issues = pd.read_csv(OUT / 'diagnosis_before.csv').rename(columns={'validation_after': 'validation_initial'})
    current = transitions.rename(columns={'tradingDate': 'trading_date'})[
        ['trading_date', 'board', 'symbol', 'result_after']]
    issues = issues.merge(current, on=['trading_date', 'board', 'symbol'], how='left', validate='one_to_one')
    issues['validation_after'] = issues.result_after.fillna('INVALID_RETAINED_HISTORY_REQUIRES_REFRESH')
    cache = {}
    values, sources = [], []
    for row in issues.itertuples(index=False):
        if row.validation_after == 'INVALID_RETAINED_HISTORY_REQUIRES_REFRESH':
            values.append(row.observed_values)
            sources.append('data/eod_runs/250_sessions_2026-11-17/raw/ohlcv/UPCOM/BNW_page1.json; '
                           'report/eod_recovery_phase1_20261125/bnw_basis_diagnosis.json')
            continue
        native, refs = {}, []
        for kind in ('ohlcv', 'summary'):
            folder = run / 'raw' / kind
            key = (kind, row.symbol)
            if key not in cache:
                cache[key] = read_pages(folder, row.symbol)
            native[kind] = None if cache[key] is None else [r for r in cache[key]
                if str(r.get('tradingDate', '')).replace('/', '-')[:10] == row.trading_date]
            refs.extend(str(p.relative_to(ROOT)) for p in folder.glob(row.symbol + '_page*.json'))
            supplemental = folder / (row.symbol + '_supplements.json')
            if supplemental.exists():
                refs.append(str(supplemental.relative_to(ROOT)))
                refs.extend(str((folder / item['path']).relative_to(ROOT)) for item in
                    json.loads(supplemental.read_text())['sources'] if item['trading_date'] == row.trading_date)
        values.append(json.dumps(native, ensure_ascii=False))
        sources.append('; '.join(refs))
    issues['observed_values_after'] = values
    issues['source_after'] = sources
    issues['cause_after'] = issues.validation_after.map({
        'VALID': 'Resolved using native SSI range refresh or exact-day supplementary response',
        'EMPTY_UNRESOLVED': 'Both endpoints remain empty; no verified no-trade/publication evidence',
        'UNPAIRED_OR_CONFLICTING': 'Endpoint pair still missing or conflicting; not eligible for publication',
        'INVALID_RETAINED_HISTORY_REQUIRES_REFRESH': 'SSI adjusted-price fields reproduce open > high; raw unadjusted fields use a different basis',
    })
    issues.to_csv(OUT / 'diagnosis_final.csv', index=False, encoding='utf-8-sig')
    resolved = int((transitions.result_before.ne('VALID') & transitions.result_after.eq('VALID')).sum())
    regressed = int((transitions.result_before.eq('VALID') & transitions.result_after.ne('VALID')).sum())
    tests = json.loads((OUT / 'tests.json').read_text())
    supplement = json.loads((OUT / 'daily_supplement/supplement_results.json').read_text())
    acceptance = {'AC-R01': 'PASS', 'AC-R02': 'PASS', 'AC-R03': 'PASS',
                  'AC-R04': 'BLOCKED', 'AC-R05': 'BLOCKED',
                  'AC-R06': checks['status'], 'AC-R07': checks['source_files']['status'],
                  'AC-R08': tests['status']}
    summary = {'status': 'BLOCKED', 'scope': 'Phase 1 EOD recovery only',
               'latest_expected_session': '2026-11-25',
               'latest_confirmed_session': active_after['latest_synced_trading_date'],
               'before_counts': before.result.value_counts().to_dict(),
               'after_counts': after.result.value_counts().to_dict(),
               'resolved_stock_days': resolved, 'regressed_valid_stock_days': regressed,
               'quality_gate_reasons': result['result']['reasons'],
               'acceptance': acceptance, 'tests': tests,
               'recovery_run': result['recovery_run'], 'candidate': result['result']['candidate'],
               'phases_2_to_8': 'NOT_STARTED', 'production_scheduler_changed': False,
               'vnindex_or_trial20_changed': False, 'cloud_data_uploaded': False}
    atomic_json(OUT / 'summary.json', summary)
    rows = after.groupby(['tradingDate', 'board', 'result']).size().unstack(fill_value=0).reset_index()
    table = ['| Phiên | Sàn | VALID | EMPTY_UNRESOLVED | Thiếu cặp/xung đột |',
             '|---|---|---:|---:|---:|']
    for row in rows.to_dict('records'):
        table.append(f"| {row['tradingDate']} | {row['board']} | {row.get('VALID',0)} | {row.get('EMPTY_UNRESOLVED',0)} | {row.get('UNPAIRED_OR_CONFLICTING',0)} |")
    criteria = '\n'.join(f'| {key} | {value} |' for key, value in acceptance.items())
    report = f'''# Giai đoạn 1 — Khôi phục EOD, ngày 25/11/2026

Trạng thái nghiệm thu: **BLOCKED**. Đã phục hồi thêm **{resolved} stock-days** hợp lệ từ dữ liệu SSI thực, không làm mất stock-day VALID nào ({regressed} hồi quy). Quality gate vẫn chặn công bố. Active/dashboard xác nhận tiếp tục ở **{active_after['latest_synced_trading_date']}**; không trình bày candidate như dữ liệu đã xác nhận.

## Mục tiêu và kiểm tra trước chỉnh sửa

Khôi phục các phiên 18, 19, 20, 23 và 25/11 bằng pipeline hiện có. Không có phiên mới thiếu hoàn toàn; cả năm phiên có dữ liệu một phần. Ngày 24/11 là ngày nghỉ trong calendar đã kiểm tra, không tính là phiên thiếu.

Run Windows `2026-11-18_2026-11-25` đã kết thúc 16:49:26 ngày 25/11, PARTIAL, API OK, 1.519 mã, không có lỗi request được ghi nhận. Khi rà soát không còn tiến trình EOD/stock/VN-Index Python; task EOD Ready. Không chạy chồng: script phục hồi giữ cùng OS lock `data/eod_sync/sync.lock` suốt chẩn đoán, thu bổ sung và validation. Không thay đổi task/scheduler.

Active có 229.914 dòng OHLCV và panel, 250 phiên, 1.000 dòng chỉ báo/Market Regime (bốn phạm vi), 750 dòng chỉ số, universe 1.517 mã; không có khóa trùng. Đã kiểm tra tám candidate hiện hữu và giữ nguyên chúng. Dữ liệu chỉ số của ba sàn có đủ năm phiên mục tiêu. Bằng chứng trước sửa: [inventory.json](inventory.json), [status_before.json](status_before.json), [active_before.json](active_before.json), [source_before.json](source_before.json).

## Nguyên nhân và cách xử lý

1. **BNW, UPCOM, 14/04/2026:** open 17.295,6 > high 17.089,862. Truy vấn REST lại đúng ngày tái hiện lỗi. File Parquet chính thức của SSI có bộ giá adjusted khớp REST theo độ chính xác REST và cùng vi phạm OHLC. Giá unadjusted hợp lệ nhưng khác cơ sở giá/giá trị giao dịch; không trộn hai cơ sở. Timestamp native không có timezone được ghi riêng, không tự chuyển/merge. [bnw_recheck.json](bnw_recheck.json), [bnw_basis_diagnosis.json](bnw_basis_diagnosis.json), [bnw_parquet_observations.json](bnw_parquet_observations.json). Cần SSI xác nhận/sửa bộ adjusted hoặc quyết định chuyển cơ sở thống nhất đã được phê duyệt và kiểm định riêng.
2. **Truy vấn phụ thuộc khoảng ngày:** kiểm tra FPT, HPG, ACB trong cùng đợt cho thấy Summary khoảng 18–25/11 thiếu 25/11, trong khi truy vấn riêng 25/11 có bản ghi. Đây là khác biệt phản hồi quan sát được; chưa kết luận cơ chế nội bộ của SSI. [query_shape_comparison.json](query_shape_comparison.json). Đã bổ sung native checkpoint theo ngày cho đúng endpoint còn thiếu, không tạo response tổng hợp.
3. **Hai endpoint cùng rỗng:** vẫn chưa đủ bằng chứng phân biệt không giao dịch/đình chỉ với thiếu dữ liệu. Không đổi EMPTY thành giá đứng, volume 0 hoặc EXPLICIT_NO_TRADE. Cần chứng cứ no-trade hợp lệ hoặc dữ liệu nguồn bổ sung. HTTP 200 không phải bằng chứng đầy đủ phiên.

Đây không phải lỗi không kết nối SSI toàn bộ: các request phục hồi thành công. Pipeline phát hiện và chặn dữ liệu không đủ điều kiện; cách truy vấn khoảng ngày hiện tại có thể bỏ sót dữ liệu mà truy vấn đơn ngày trả về. Helper mới xử lý phục hồi thủ công; chưa đổi luồng scheduler tự động.

## Thu bổ sung và replay

Đợt đầu tái sử dụng raw/checkpoint gốc, refresh có mục tiêu 647 mã / 1.294 response native, 0 lỗi; chỉ nhận response mới khi chứa nguyên vẹn mọi hàng cũ, giữ prior riêng. VALID tăng 3.967 → 4.118. Các request mới không đồng nghĩa stock-days đều mới: nhiều hàng đã có trước được giữ nguyên.

Đợt hai yêu cầu {supplement['requested']} endpoint/ngày còn thiếu; {len(supplement['completed'])} hoàn tất, {len(supplement['failures'])} lỗi request. Replay native qua `validate_and_build` hiện có; invariant, return coverage, ghép OHLC/Summary và toàn bộ quality gate giữ nguyên. Candidate mới được tính lại toàn bộ chỉ báo hiện hành (gồm Dispersion) và Market Regime, tách khỏi active.

| Kết quả stock-day | Trước | Sau |
|---|---:|---:|
| VALID | {summary['before_counts'].get('VALID',0)} | {summary['after_counts'].get('VALID',0)} |
| EMPTY_UNRESOLVED | {summary['before_counts'].get('EMPTY_UNRESOLVED',0)} | {summary['after_counts'].get('EMPTY_UNRESOLVED',0)} |
| UNPAIRED_OR_CONFLICTING | {summary['before_counts'].get('UNPAIRED_OR_CONFLICTING',0)} | {summary['after_counts'].get('UNPAIRED_OR_CONFLICTING',0)} |

Tổng 7.591 stock-days; đây là số cặp mã–phiên, không phải số cổ phiếu. Chi tiết trước/sau, giá trị, mã/sàn/ngày, quy tắc, nguồn raw và kết quả từng lỗi: [diagnosis_final.csv](diagnosis_final.csv). Toàn bộ chuyển trạng thái: [stock_day_transitions_final.csv](stock_day_transitions_final.csv).

{chr(10).join(table)}

Run cuối: `{result['recovery_run']}`. Candidate: `{result['result']['candidate']}`. Quyết định gate: `{', '.join(result['result']['reasons'])}`. [daily_supplement/recovery_result.json](daily_supplement/recovery_result.json), [daily_supplement/supplement_results.json](daily_supplement/supplement_results.json).

## Thay đổi và quyết định kiến trúc

- Bổ sung `src/eod_sync/recovery.py`: kiểm tra checksum/path, chẩn đoán, clone an toàn, refresh không mất/sửa hàng cũ, bổ sung nguồn native theo ngày.
- Bổ sung `scripts/recover_eod_phase1.py`: CLI thủ công, dùng SSI client, OS lock và pipeline hiện có; không thay status của scheduler.
- Chỉnh `src/eod_sync/collect.py`: đọc manifest supplement, xác minh checksum, mã/ngày/endpoint/timeframe và đường dẫn giới hạn trong thư mục. Bản ghi trùng vẫn do observations xử lý; xung đột vẫn bị gate chặn; rỗng không suy diễn no-trade. Luồng canonical cũ được giữ.
- Bổ sung `tests/test_eod_recovery.py`: tám kiểm thử về bảo toàn hàng cũ, raw native, clone, checksum, danh tính payload, path traversal, nguồn rỗng và xung đột.
- Bổ sung thư mục báo cáo này, gồm `verify_recovery.py` để tái kiểm tra. Raw và Parquet nằm dưới `data/`, không upload cloud hoặc đưa vào Git. Các clone làm tăng dung lượng đĩa; không xóa lịch sử/candidate để thu gọn.

Không tạo lại API client hoặc engine tài chính. Không sửa công thức/ngưỡng/config, Dashboard, VN-Index, thử nghiệm 20 mã; không mở rộng 50 mã. Không merge/push main. Không thay storage/quyền cloud/scheduler.

## Kiểm thử và bảo toàn

**{tests['tests_run']}/{tests['tests_run']} kiểm thử PASS**, {tests['failures']} failure, {tests['errors']} error. Bao phủ EOD sync, history, preview, Market Regime, dashboard-data và React dashboard-data; đây không phải nghiệm thu giao diện bằng trình duyệt hoặc production cloud. [tests.json](tests.json), [tests.txt](tests.txt).

Kiểm tra hậu phục hồi: **{checks['status']}**. Hash 94 output active; raw manifest gốc, hai run phục hồi; 246 file nguồn trước sửa (chỉ `src/eod_sync/collect.py` thay đổi trong nhóm hiện hữu). So sánh toàn bộ cột lịch sử đến 17/11 của OHLCV, Summary, panel, chỉ báo, Market Regime và index returns; khóa/nhãn/chuỗi phải bằng nhau, số với rtol/atol 1e-10. [preservation_and_replay.json](preservation_and_replay.json). Giá trị lịch sử được giữ nguyên không đồng nghĩa candle BNW đã đạt gate mới: blocker được giữ rõ ràng.

## Nghiệm thu và công việc tiếp theo

| Tiêu chí | Trạng thái |
|---|---|
{criteria}

AC-R04 và AC-R05 BLOCKED vì vẫn còn dữ liệu nguồn chưa giải quyết; không hạ gate để công bố. Các root cause chưa xác định (đặc biệt EMPTY) được ghi rõ, không gán toàn bộ lỗi cho SSI hoặc pipeline khi thiếu bằng chứng.

Bước tiếp theo là xác minh no-trade/nguồn cho các stock-days còn rỗng và xử lý bộ giá adjusted BNW với SSI; sau khi có dữ liệu hợp lệ, replay lại và chỉ publish khi mọi gate PASS. Chưa bắt đầu giai đoạn 2–8. Các quyết định về cloud có phí, upload dữ liệu SSI, storage và production scheduler cần trình riêng để xác nhận theo yêu cầu.
'''
    (OUT / 'phase1.md').write_text(report, encoding='utf-8')
    print(json.dumps({'status': checks['status'], 'counts': summary['after_counts'],
                      'resolved_stock_days': resolved, 'regressed_valid_stock_days': regressed}))


if __name__ == '__main__':
    main()
