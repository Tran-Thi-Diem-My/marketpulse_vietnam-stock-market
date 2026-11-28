"""Finalize phase 1B diagnostic evidence. Does not run the publication pipeline."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from src.eod_sync.core import atomic_json,digest
from src.eod_sync.recovery import verify_manifest

OUT=Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(frame,name):
    frame.to_csv(OUT/name,index=False,encoding='utf-8-sig')


def markdown_table(frame,columns):
    lines=['| '+' | '.join(columns)+' |','|'+'|'.join(['---']*len(columns))+'|']
    for _,row in frame.iterrows():
        lines.append('| '+' | '.join(str(row[c]) for c in columns)+' |')
    return '\n'.join(lines)


def main():
    profile=read(OUT/'profile_summary.json')
    universe=read(OUT/'universe_audit.json')
    query=read(OUT/'query_strategy_comparison.json')
    impact=read(OUT/'bnw_impact_analysis.json')
    docs=read(OUT/'official_source_manifest.json')
    tests=read(OUT/'tests.json')
    before=read(OUT/'inspection_before.json')
    run=ROOT/profile['input_run']
    active=ROOT/profile['active']
    candidate=ROOT/profile['candidate']
    changes=[n for n,h in read(OUT/'source_before.json').items() if not (ROOT/n).exists() or digest(ROOT/n)!=h]
    active_manifest=read(active/'manifest.json')
    candidate_manifest=read(candidate/'manifest.json')
    prior_report=ROOT/'report/eod_recovery_phase1_20261125'
    diagnosis=pd.read_csv(prior_report/'diagnosis_final.csv').rename(columns={'trading_date':'tradingDate'})
    transitions=pd.read_csv(prior_report/'stock_day_transitions_final.csv')
    current_audit=pd.read_csv(run/'stock_day_audit.csv')
    keys=['board','symbol','tradingDate']
    transition_check=transitions[keys+['result_after']].merge(current_audit[keys+['result']],
        on=keys,how='outer',validate='one_to_one',indicator=True)
    empty_diagnosis=set(map(tuple,diagnosis[diagnosis.validation_after.eq('EMPTY_UNRESOLVED')][keys].itertuples(index=False,name=None)))
    empty_current=set(map(tuple,current_audit[current_audit.result.eq('EMPTY_UNRESOLVED')][keys].itertuples(index=False,name=None)))
    prior_checks={'diagnosis_sha256':digest(prior_report/'diagnosis_final.csv'),
        'transitions_sha256':digest(prior_report/'stock_day_transitions_final.csv'),
        'diagnosis_empty_keys_match':empty_diagnosis==empty_current,
        'transition_keys_and_status_match':bool(transition_check._merge.eq('both').all() and
            transition_check.result_after.eq(transition_check.result).all()),
        'transition_stock_days':len(transitions)}
    checks={
        'existing_source_files_checked':len(read(OUT/'source_before.json')),
        'existing_source_files_changed':changes,
        'active_pointer_unchanged':before['active']==read(ROOT/'data/eod_sync/active.json'),
        'active_outputs_checked':len(active_manifest['output_sha256']),
        'active_output_mismatches':[n for n,h in active_manifest['output_sha256'].items() if digest(active/n)!=h],
        'phase1_candidate_outputs_checked':len(candidate_manifest['output_sha256']),
        'phase1_candidate_output_mismatches':[n for n,h in candidate_manifest['output_sha256'].items() if digest(candidate/n)!=h],
        'phase1_raw_after':verify_manifest(run),
        'probe_raw_mismatches':[n for r in query['results'] for n,h in r['source_sha256'].items() if digest(ROOT/n)!=h],
        'official_document_mismatches':[r['name'] for r in docs if 'path' in r and digest(ROOT/r['path'])!=r['sha256']],
        'phase1_diagnostic_input_crosscheck':prior_checks,
        'publication_called':False,'policy_applied_to_production':False,
    }
    checks['status']='PASS' if (not changes and checks['active_pointer_unchanged'] and
        not checks['active_output_mismatches'] and not checks['phase1_candidate_output_mismatches'] and
        checks['phase1_raw_after']['status']=='PASS' and not checks['probe_raw_mismatches'] and
        not checks['official_document_mismatches'] and prior_checks['diagnosis_empty_keys_match'] and
        prior_checks['transition_keys_and_status_match']) else 'FAIL'
    atomic_json(OUT/'preservation_checks.json',checks)
    now=datetime.now(timezone.utc).isoformat()
    registry=[]
    by_name={d['name']:d for d in docs}
    for symbol,board,name,decision,reason,effective in [
        ('DRH','HOSE','DRH_suspension.pdf','SUSPENSION_START_VERIFIED_INTERVAL_REQUIRES_REVIEW',
         'HOSE decision 762 dated 2026-10-05; scanned pages visually inspected, suspension starts 2026-10-12. No complete supersession/resumption chain verified through target days.', '2026-10-12'),
        ('AMY','HOSE','AMY_first_trade.pdf','FIRST_TRADE_DATE_VERIFIED',
         'HOSE notice 2216 published by issuer: listing effective 2026-11-09, first trade 2026-11-20; native MasterData starts 2026-11-20. No missing rows imputed before first trade.', '2026-11-20'),
        ('ECI','HNX','ECI_security.html','UNVERIFIED_SOURCE_NOT_RETRIEVED',
         'Official search located lifecycle notices; native HTTPS capture failed certificate validation. No target-day decision accepted.', ''),
        ('GKM','HNX','GKM_restriction.pdf','UNVERIFIED_SOURCE_NOT_RETRIEVED',
         'Restriction document located, HTTPS capture failed certificate validation. No target-day decision accepted.', ''),
    ]:
        doc=by_name[name]
        registry.append({'symbol':symbol,'board':board,'trading_dates_under_review':'2026-11-18|2026-11-19|2026-11-20|2026-11-23|2026-11-25',
            'resolved_status':decision,'effective_from_fact':effective,'effective_to_verified':'',
            'evidence_source':'EXCHANGE_OR_ISSUER_PRIMARY_DOCUMENT','evidence_reference':doc['url'],
            'local_source_reference':doc.get('path',''),'source_sha256':doc.get('sha256',''),
            'checked_at':now,'reason':reason,
            'verification_method':'PDF page visual review' if symbol=='DRH' else 'Native source capture/text or explicit retrieval failure',
            'production_eligibility_override':False})
    registry.append({'symbol':'BMJ','board':'HOSE','resolved_status':'OBSERVED_TRADE_FIRST_DATE_NOT_IN_CATALOG',
        'reason':'New to active catalog; native rows observed from 2026-11-20. Observed date is not a certified first listing/trading date.',
        'evidence_reference':profile['input_run']+'/universe_daily.csv','checked_at':now,
        'production_eligibility_override':False})
    save(pd.DataFrame(registry),'official_status_review.csv')

    resolution=pd.read_csv(OUT/'eligibility_verification.csv')
    resolution=resolution.rename(columns={'resolved_status':'baseline_status'})
    resolution['evidence_result']=resolution.baseline_status
    resolution['production_status']=resolution.baseline_status
    resolution['merged_into_production']=False
    drh=resolution.symbol.eq('DRH') & resolution.board.eq('HOSE')
    resolution.loc[drh,'reason']='Documented suspension start 2026-10-12; target-day validity/supersession chain still needs review; no eligibility override'
    resolution.loc[drh,'evidence_reference']=by_name['DRH_suspension.pdf']['path']+'; '+by_name['DRH_suspension.pdf']['url']
    newly_valid=pd.read_csv(OUT/'query_stock_day_results.csv')
    newly_valid=newly_valid[newly_valid.new_valid_vs_stored]
    for row in newly_valid.itertuples(index=False):
        mask=resolution.board.eq(row.board)&resolution.symbol.eq(row.symbol)&resolution.tradingDate.eq(row.tradingDate)
        refs=[]
        for record in query['results']:
            if record['symbol']==row.symbol and record['from']==row.tradingDate and record['shape'].startswith('single') and not record['error_type']:
                refs.extend(record['source_paths'])
        resolution.loc[mask,'evidence_result']='VALID'
        resolution.loc[mask,'reason']='Fresh native OHLC and Summary pass existing pair gate; research evidence only, no merge/publication'
        resolution.loc[mask,'evidence_reference']='; '.join(refs)
        resolution.loc[mask,'verification_method']='Native single-day pair validation; checksum verified on replay'
    resolution['checked_at']=now
    save(resolution,'stock_day_resolution.csv')
    # A separate universe ledger makes UNKNOWN explicit for ALL stock-days, not just empties.
    all_days=pd.read_csv(run/'universe_daily.csv')
    all_days=all_days.merge(pd.read_csv(run/'stock_day_audit.csv')[['board','symbol','tradingDate','result']],
                          on=['board','symbol','tradingDate'],validate='one_to_one')
    all_days['eligibility_status']='UNKNOWN_LIFECYCLE_PERMISSION'
    all_days['availability_evidence']=all_days.result
    all_days['reason']='Current Stock catalog plus same-date MasterData; no complete PIT trading-status registry'
    save(all_days,'universe_eligibility_by_stock_day.csv')

    # Update consistency checks with newly captured native exact-day evidence, preserving original fields.
    from importlib.util import spec_from_file_location,module_from_spec
    spec=spec_from_file_location('phase1b_audit',ROOT/'scripts/audit_eod_phase1b.py')
    script=module_from_spec(spec);spec.loader.exec_module(script)
    exact={}
    for kind in ('ohlcv','summary'):
        matches=[r for r in query['results'] if r['kind']==kind and r['shape'].startswith('bnw_exact') and not r['error_type']]
        if matches:
            record=matches[-1]
            rows=script.native_probe_rows(record)
            exact[kind]={'source_paths':record['source_paths'],'source_sha256':record['source_sha256'],
                         'records':rows,'matches_retained_fields':all(
                             np.isclose(float(rows[0][key]),float(impact[kind if kind=='summary' else 'ohlcv'][key]),rtol=1e-9,atol=1e-8)
                             for key in (['open','high','low','close','volume','value'] if kind=='ohlcv' else ['close','priceChange','priceChangePercentage','totalMatch','totalMatchValue'])) if len(rows)==1 else False}
    impact['fresh_exact_day_evidence']=exact
    impact['independent_field_assessment']={
        'open_high':'Invalid adjusted OHLC; REST and SSI adjusted file agree on invalid envelope.',
        'close':'Positive, inside retained low/high; matches Summary and adjusted file, but only same-provider evidence.',
        'price_change_return_reference':'400 / 17400 * 100 = 2.2988506%, consistent with reported +2.3% rounding; adjusted close/reference implies -2.8859713%, so do not infer return from that pair.',
        'volume':'200 matches OHLC, Summary and official SSI file quantity; not independent exchange confirmation.',
        'trading_value':'OHLC 3379568.2 matches adjusted average*quantity; Summary 3520000 matches file unadjusted total. Do not substitute either field into the other basis.',
        'whole_stock_day_valid':False,
        'allowed_official_use':'No new exemption; keep current historical quality blocker.'}
    atomic_json(OUT/'bnw_impact_analysis.json',impact)

    groups=profile['group_counts']
    board=pd.read_csv(OUT/'empty_profile_by_board.csv')
    board['empty_rate_pct']=board.empty_rate_pct.round(2)
    sessions=pd.read_csv(OUT/'empty_profile_by_session.csv')
    sessions['empty_rate_pct']=sessions.empty_rate_pct.round(2)
    bounds=pd.read_csv(OUT/'missing_breadth_sensitivity.csv')
    sensitivity=bounds[bounds.board.eq('ALL')&bounds.tradingDate.eq('2026-11-25')].iloc[0]
    notes={
        'empty_root_cause_report.md':f'''# EMPTY_UNRESOLVED — chẩn đoán, không thay production

Đã kiểm tra đủ {profile['counts']['EMPTY_UNRESOLVED']} stock-days thuộc {profile['empty_symbols']} mã, replay native khớp audit đã lưu. Tất cả có MasterData trong universe mục tiêu; presence này không chứng minh quyền giao dịch. [empty_stock_days.csv](empty_stock_days.csv) có mã/sàn/ngày, raw refs, last valid pair trước từng ngày, nhóm và availability.

- A: {groups['group_A']} mã rỗng cả năm phiên (1.970 stock-days).
- B: {groups['group_B']} mã có cả phiên VALID và phiên rỗng (1.278 stock-days).
- C: {groups['group_C']} mã có lịch sử pair hợp lệ nhưng rỗng cả năm phiên; là tập con A. A không có pair lịch sử trong cửa sổ đã lưu: {groups['group_A']-groups['group_C']} mã; không đồng nghĩa chưa từng giao dịch.
- D: không có mã thay đổi universe trong 868 mã rỗng theo các tín hiệu hiện có; AMY/BMJ mới nằm ngoài nhóm rỗng. Không có tín hiệu không có nghĩa đã xác minh lifecycle toàn bộ.
- E: cả 868 mã cần xác minh nguyên nhân ít nhất một phiên. Nhóm thống kê không phải nguyên nhân chính thức.

{markdown_table(board,['board','stock_days','valid_stock_days','empty_stock_days','empty_rate_pct'])}

Chuỗi thiếu được tính trên năm phiên 18,19,20,23,25/11, không theo ngày lịch, không nén ngày ngoài universe thành chuỗi liên tiếp; chỉ là chuỗi trong cửa sổ mục tiêu. Lịch sử kiểm tra bắt đầu 14/11/2025. Không dùng bản ghi tương lai để xác định last valid trước stock-day; BNW invalid không được tính là pair lịch sử hợp lệ.

Thử mới: ALT HNX 25/11 có pair VALID sau thời điểm checkpoint cũ; raw mới tách biệt, chưa merge. 17/18 stock-days rỗng được lấy mẫu vẫn rỗng sau truy vấn hợp lệ. Đây là mẫu có chủ đích, không suy rộng tỷ lệ 1/18 ra 3.248 stock-days.

DRH có quyết định đình chỉ bắt đầu 12/10, đã đọc trang scan 1–2; chưa có chuỗi hiệu lực/khôi phục đầy đủ để áp cho từng ngày tháng 11. ECI/GKM chỉ tìm thấy đầu mối thông báo; capture HTTPS thất bại kiểm tra chứng thư. Không dùng các trường hợp này để đổi EMPTY thành no-trade/ineligible. [official_status_review.csv](official_status_review.csv), [official_source_manifest.json](official_source_manifest.json).

Không tìm được tài liệu SSI quy định rằng HTTP 200/data rỗng là một chứng nhận no-trade cuối phiên. Không suy diễn từ thiếu record trong Parquet, catalog, ngày thứ Sáu hoặc giá tham chiếu tồn tại. Các nguồn thống kê hiện có chưa cung cấp đầy đủ event lifecycle theo mã/ngày.
''',
        'data_coverage_policy.md':'''# Đề xuất coverage — DRAFT_NOT_APPROVED

Không sửa công thức, threshold hoặc mẫu số production trong giai đoạn này.

| Tập/đại lượng | Định nghĩa đề xuất | Khi thiếu bằng chứng |
|---|---|---|
| Listed universe | Các mã có hiệu lực niêm yết/đăng ký giao dịch theo ngày, loại instrument có nguồn | Không gọi catalog hiện tại là PIT listed universe đầy đủ |
| Eligible universe | Listed và được phép giao dịch theo phiên, có effective interval và supersession chain | UNKNOWN riêng; không tự loại mã rỗng |
| Verified no-trade | Eligible, nguồn chính thức xác nhận 0 giao dịch đúng ngày/phạm vi | Không biến thành FLAT/return=0 |
| Valid observations | Dữ liệu phục vụ chỉ báo vượt gate tương ứng | Giữ provenance và cơ sở giá |
| Unresolved | Chưa biết eligibility hoặc availability | Không che khuất bằng mẫu số nhỏ hơn |
| Excluded | Loại theo lifecycle/instrument hoặc quarantine được phê duyệt | Quarantine không đồng nghĩa INELIGIBLE |

Eligibility resolution rate chỉ có nghĩa khi có listed denominator đủ tin cậy và trạng thái theo ngày đã xác minh; hiện chưa thể công bố tỷ lệ đó như số liệu chính thức. Data availability rate đề xuất = (VALID + VERIFIED_NO_TRADE) / eligible, chỉ tính khi eligible đã được giải quyết, kèm UNKNOWN/INELIGIBLE riêng. Nguồn no-trade không đương nhiên đủ để tính return.

Hiện báo cáo `valid native pairs / same-date MasterData candidate stock-days`, không gắn nhãn availability của eligible universe. Stock-days VALID trong năm phiên là 4.343/7.591 = 57,21%; HOSE/HNX/UPCOM phải hiện riêng. Engine hiện tính return coverage trong panel quan sát được; tỷ lệ 100% trong panel không chứng minh đầy đủ listed/eligible universe. Gate UNRESOLVED hiện vẫn chặn publication; chưa thay gate.

Indicator-specific coverage cần phân biệt: breadth/median/EW/A-D/AAR/dispersion cần return hợp lệ; Up/Down Value cần cả return và totalMatchValue đúng phạm vi/cơ sở; MA5 cần năm phiên readiness; A/D Line cần chuỗi nguồn/origin nhất quán. VERIFIED_NO_TRADE không tự động thêm vào mẫu số quan sát hoặc UNCHANGED. INELIGIBLE chỉ tác động eligible denominator sau khi chính sách phê duyệt, vẫn giữ listed ledger.

Trading value coverage so với thị trường cần aggregate độc lập cùng sàn, instrument, match/deal, ngày và đơn vị. Hiện chỉ có mức đầy đủ trong panel, không có mẫu số thị trường độc lập đáng tin cậy; market value coverage phải UNKNOWN, không tự chia tổng quan sát cho chính nó.

Chưa đề xuất một threshold số mới. Trước khi áp dụng cần nghiên cứu sensitivity missingness theo từng sàn, tính ổn định label, lịch sử/quarantine và khả năng kiểm chứng universe; không chọn ngưỡng theo candidate đang bị chặn.
''',
        'verification_policy_options.md':'''# Điều kiện bằng chứng tối thiểu — đề xuất, chưa áp production

Mỗi quyết định phải có board/symbol/trading date, trạng thái, nguồn primary, local reference + SHA256, thời điểm kiểm tra, effective interval, lý do, phương pháp và người/phê duyệt policy. Lưu tách observed_at với effective_at, phiên bản quyết định và supersedes; replay dùng đúng tập bằng chứng đã pin, không áp hồi tố snapshot tương lai mà không ghi rõ.

- VERIFIED_NO_TRADE: xác nhận tổng matched quantity/value bằng 0 cho đúng stock-day từ nguồn có định nghĩa dữ liệu rõ ràng và độ hoàn tất phiên; hoặc cặp sentinel no-trade đã được đặc tả và kiểm tra. Không dùng HTTP 200 rỗng, không xuất hiện trong file, giá tham chiếu tồn tại, hoặc thông báo hạn chế giao dịch đơn lẻ. Sentinel EXPLICIT_NO_TRADE hiện tại được giữ; không tự đổi tên hoặc mở rộng ý nghĩa.
- INELIGIBLE: tài liệu chính thức có ngày hiệu lực xác định chưa bắt đầu giao dịch, đã hủy/đổi sàn, đình chỉ hoặc hạn chế đúng phiên; cần rà các quyết định thay thế/khôi phục và đối chiếu không có giao dịch mâu thuẫn. Hạn chế giao dịch/không được margin/cảnh báo là các trạng thái khác nhau; không được tự coi mã không đủ điều kiện giao dịch ký quỹ là không đủ điều kiện giao dịch cổ phiếu.
- MISSING_DATA: cần bằng chứng nguồn lẽ ra phải có dữ liệu cho phiên (ví dụ giao dịch được xác nhận hoặc inventory chính thức đầy đủ) nhưng nguồn mục tiêu thiếu. Việc chỉ biết mã có lịch sử không đủ.
- EMPTY_UNRESOLVED: cả hai nguồn rỗng, chưa đủ điều kiện trên. INVALID và UNPAIRED giữ khác no-trade. Mọi xung đột tài liệu hoặc dữ liệu phải đưa vào review, không chọn kết quả thuận tiện.

Đề xuất PIT eligible universe: dùng lifecycle event ledger theo mã/sàn có valid_from/valid_to, observed_at, instrument type, source hash, review status; áp calendar và lịch hạn chế, kiểm tra interval overlap, board chuyển đổi và thời điểm bắt đầu/kết thúc. Current catalog chỉ là đối chiếu snapshot, MasterData chỉ là bằng chứng tham chiếu ngày. Giai đoạn này mới có thiết kế và evidence registry, chưa có production classifier mới.

Fallback đề xuất: tái sử dụng DailySSI và raw checkpoint; chỉ retry endpoint/ngày thiếu sau khi range được phân trang đầy đủ, pin query identity, tối đa một pass được ghi sổ mỗi checkpoint/date, hai attempt cho lỗi transient, dừng với 400/403, giữ rate cấu hình trong hạn mức tài khoản. Hai nguồn rỗng đã kiểm tra thì lưu negative checkpoint và cooldown/retry budget, không retry mọi vòng scheduler. Không bypass fsync/raw retention/quality gate, không sửa giá để ghép pair. Cần kiểm định riêng trước tích hợp collector; phép thử này chưa áp fallback production.
''',
        'quarantine_policy.md':'''# BNW và quarantine — phương án chờ phê duyệt

Ưu tiên A: nguồn adjusted được SSI sửa/xác nhận chính thức, versioned correction có đủ OHLC/volume/value/reference/summary, sau đó replay và kiểm tra lịch sử. Không sửa Open/High bằng suy đoán; không ghép unadjusted riêng một ngày.

B: whole stock-day quarantine là lựa chọn thận trọng để đánh giá tiếp nếu chưa đủ chứng cứ trường nào dùng được. Bản sao nghiên cứu đã bỏ đúng BNW UPCOM 14/04/2026; production không bị loại dòng. Nếu áp thật phải giữ immutable raw/history và sidecar quarantine record, ngày/sàn/mã, fields, original values, nguồn/checksum, rule/reason, impact scope, allowed usage, resolution, first_detected/last_checked và approval. Dữ liệu cách ly vẫn phải hiện trong completeness ledger; không dùng việc bỏ dòng để làm coverage tăng giả.

C: field-level quarantine Open/High làm panel chỉ báo hiện tại không đổi trong phép thử, nhưng không chứng minh Close/return/value đã đúng độc lập. Chỉ có đối chiếu cùng SSI, đồng thời Close/reference và Summary return thuộc khác chẩn đoán cơ sở giá. Chưa đủ cơ sở phê duyệt C; candle không thể được đánh dấu hợp lệ khi Open/High lỗi.

D: chuyển cơ sở giá phải thống nhất trên chuỗi và phạm vi đã duyệt, đối soát corporate actions, giá/giá trị/reference/returns; chưa thực hiện.

Khôi phục sau quarantine chỉ bằng correction evidence được pin, quyết định superseding có người/phê duyệt, replay toàn bộ dependency, regression và publication gate. Không xóa record quarantine cũ. Chưa triển khai module quarantine production; research omission không phải trạng thái chính thức hay quyết định miễn trừ.
''',
        'quality_gate_review.md':'''# Quality gate theo phạm vi — DRAFT_NOT_APPROVED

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
'''
    }
    for name,text in notes.items():
        (OUT/name).write_text(text,encoding='utf-8')
    acceptance={
        'AC-Q01':{'status':'PASS','scope':'All 3248 baseline EMPTY stock-days profiled and native audit replay checked'},
        'AC-Q02':{'status':'PASS','scope':'Statistical groups and evidence/unknown causes distinguished; not all official causes resolved'},
        'AC-Q03':{'status':'PASS','scope':'Universe construction audited; complete PIT eligibility remains BLOCKED'},
        'AC-Q04':{'status':'DEFERRED','scope':'Minimum evidence rules proposed; production availability classification not authorized'},
        'AC-Q05':{'status':'PASS','scope':'Bounded representative experiment executed; does not claim single-day superiority'},
        'AC-Q06':{'status':'DEFERRED','scope':'Coverage policy DRAFT; no production denominator change'},
        'AC-Q07':{'status':'PASS','scope':'BNW field checks, native recheck, full-history research sensitivity and regime comparison'},
        'AC-Q08':{'status':'PASS','scope':'Options assessed without basis mixing; treatment pending approval'},
        'AC-Q09':{'status':'DEFERRED','scope':'Quarantine proposal only, no production application'},
        'AC-Q10':{'status':'BLOCKED','scope':'Production gate policy not approved; no modification permitted'},
        'AC-Q11':{'status':checks['status'],'scope':'Raw/active/candidate checksums and existing-source preservation'},
        'AC-Q12':{'status':'PASS','scope':'No fabricated financial input; research omission/bounds labelled'},
        'AC-Q13':{'status':'DEFERRED','scope':'BNW and breadth identification bounds completed; full Task 10 comparative candidates not authorized'},
        'AC-Q14':{'status':tests['status'],'scope':str(tests['tests_run'])+' regression/unit/integration tests; not production acceptance'},
        'AC-Q15':{'status':'BLOCKED','scope':'No approved resolution of BNW/all remaining EMPTY; no publication candidate built'},
        'AC-Q16':{'status':'PASS','scope':'Explicit BLOCKED production publication, active remains 2026-11-17; no UP_TO_DATE claim'},
    }
    result={'diagnostic_scope_status':'PASS' if checks['status']=='PASS' and tests['status']=='PASS' else 'FAIL',
        'production_publication_status':'BLOCKED','active_date':'2026-11-17',
        'implemented_tasks':['TASK-1B-01','TASK-1B-02','TASK-1B-03','TASK-1B-04','TASK-1B-07 (impact analysis only)'],
        'baseline_empty_stock_days':3248,'new_native_valid_pair_not_merged':len(newly_valid),
        'remaining_without_new_valid_pair_evidence':3248-len(newly_valid),
        'acceptance':acceptance,'tests':tests,
        'production_policy_approved':False,'quality_gate_changed':False,'publication_attempted':False,
        'new_files':['src/eod_sync/quality_audit.py','scripts/audit_eod_phase1b.py',
                     'scripts/fetch_eod_quality_sources.py','tests/test_eod_quality_audit.py',
                     'report/eod_quality_phase1b_20261125/ (reports, diagnostic CSV/JSON, research output, finalize script)'],
        'existing_source_files_modified':changes}
    atomic_json(OUT/'acceptance_results.json',result)
    report=f'''# Giai đoạn 1B — Chẩn đoán dữ liệu và phương án xử lý

Ngày 25/11/2026. **Phạm vi chẩn đoán: {result['diagnostic_scope_status']}; publication production: BLOCKED.** Chỉ thực hiện TASK-1B-01 đến 04 và phân tích BNW tại TASK-1B-07 theo mục 17 yêu cầu. Không triển khai các chính sách production trước phê duyệt.

## Trước triển khai và bằng chứng đầu vào

Đã rà lại repository, active, process và task. Active vẫn 17/11; không thấy Python collector/EOD đang chạy, task EOD Ready. Run phục hồi có 7.591 stock-days: 4.343 VALID, 3.248 EMPTY, không còn unpaired. 6.100 manifest entries được xác minh; replay observations khớp từng khóa/kết quả với audit. Lịch sử pair được kiểm tra lại bằng quy tắc hiện hành: 229.913/229.914 hợp lệ, loại BNW invalid khỏi thống kê last valid (không sửa nguồn).

Đầu vào được pin tại [profile_summary.json](profile_summary.json), [inspection_before.json](inspection_before.json), [input_integrity.json](input_integrity.json). Source run `{profile['input_run']}`; candidate đã có `{profile['candidate']}`. Đã sử dụng diagnosis_final và transitions của giai đoạn 1 để đối chiếu bối cảnh; kết quả mới tính lại từ native checkpoints và dữ liệu lịch sử, không mặc định các số cũ đúng.

## TASK-1B-01 — toàn bộ trường hợp rỗng

{markdown_table(board,['board','symbols','stock_days','valid_stock_days','empty_stock_days','empty_rate_pct'])}

868 mã có ít nhất một phiên rỗng: A = 394 rỗng cả năm phiên, B = 474 thiếu xen kẽ; C = 339 có lịch sử hợp lệ là tập con A, 55 mã A không có pair hợp lệ trong cửa sổ lịch sử đã lưu. Các nhóm không phải nguyên nhân chính thức. D = 0 trong nhóm rỗng theo tín hiệu thay đổi universe hiện có; E vẫn cần xác minh nguyên nhân theo ngày. UPCOM chiếm 2.530/3.248 stock-days rỗng. Toàn bộ 3.248 có MasterData nhưng thiếu cả OHLC và Summary ở checkpoint trước thử mới.

[empty_profile_by_symbol.csv](empty_profile_by_symbol.csv) có tần suất, chuỗi thiếu, last valid cùng/khác sàn, first/last metadata, nhóm và trạng thái UNKNOWN. [empty_stock_days.csv](empty_stock_days.csv) có từng stock-day và last valid trước ngày đó; [empty_profile_by_session.csv](empty_profile_by_session.csv) và [empty_profile_by_board.csv](empty_profile_by_board.csv) phân tích theo phiên/sàn/ALL. [empty_root_cause_report.md](empty_root_cause_report.md).

## TASK-1B-02/03 — universe và trạng thái giao dịch

Universe hiện tại = MasterData đúng ngày giao với tập SSI Stock hiện tại hoặc legacy. Cả 1.519 mã nằm trong catalog Stock, không thấy nonstock hoặc missing current catalog trong tập phục hồi; không quan sát chuyển sàn trong so sánh active/current. Đây không chứng minh universe lịch sử đầy đủ hoặc tất cả được phép giao dịch.

Catalog và universe được thu lúc khoảng 16:30 ngày 25/11 (chi tiết UTC trong [universe_audit.json](universe_audit.json)), sau một số phiên mục tiêu. Chỉ 42 mã có firstTradingDate, 0 có lastTradingDate. Không có nguồn status theo ngày hoàn chỉnh để kiểm tra hết đình chỉ/hạn chế/hủy niêm yết. Không loại mã vì trả rỗng.

AMY/BMJ mới xuất hiện trong MasterData từ 20/11: HOSE tăng từ 410 lên 412 mã, HNX 299 và UPCOM 808. Thông báo HOSE trên website issuer xác nhận AMY niêm yết có hiệu lực 09/11 và giao dịch đầu tiên 20/11; không tạo missing stock-day cho AMY trước ngày đó. BMJ có giao dịch quan sát từ 20/11, chưa có chứng nhận first-trade được chấp nhận từ catalog này. [universe_changes.csv](universe_changes.csv), [universe_eligibility_by_stock_day.csv](universe_eligibility_by_stock_day.csv).

Đã lưu sáu tài liệu primary trong chín nguồn thử: bốn tài liệu SSI, AMY và quyết định DRH 762/QĐ-SGDHCM (đọc scan gốc, đình chỉ từ 12/10). Chưa đóng chuỗi quyết định thay thế/khôi phục đến các ngày mục tiêu; không áp INELIGIBLE cho DRH tự động. HNX ECI/GKM bị lỗi kiểm tra chứng thư khi capture, không tắt TLS verify và không xem lỗi truy cập là status. [official_source_manifest.json](official_source_manifest.json), [official_status_review.csv](official_status_review.csv), [eligibility_verification.csv](eligibility_verification.csv).

Điều kiện tối thiểu cho VERIFIED_NO_TRADE, INELIGIBLE, MISSING_DATA và ledger effective/observed time đã đề xuất tại [verification_policy_options.md](verification_policy_options.md). Không có stock-day nào được tự động chuyển VERIFIED_NO_TRADE hoặc INELIGIBLE trong production.

Nguồn primary: [SSI catalog](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesByBoard), [SSI Summary](https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary), [SSI MasterData](https://developers.ssi.com.vn/en/docs/api-reference/data-masterData), [SSI OHLC](https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc), [AMY/HOSE notice](https://amy.vn/pictures/files/investor/cong-bo-thong-tin/thang-11/cv-105-cong-bo-thong-tin-bat-thuong-niem-yet-va-ngay-giao-dich-dau-tien.pdf), [DRH/HOSE decision](https://staticfile.hsx.vn/Uploads/UploadDocuments/2502258/20261005%20-%20DRH%20-%20QD%20762%20chuyen%20CP%20tu%20HCGD%20sang%20DCGD.pdf).

## TASK-1B-04 — phép thử truy vấn có giới hạn

13 mã được chọn trước fetch, đủ ba sàn và các cohort có mặt; 22 stock-days so sánh, 18 trong số đó là EMPTY cũ. Đã thực hiện **{query['logical_requests']}/110 logical requests**, {query['http_calls']} HTTP events GET, tổng thời gian các thao tác {query['elapsed_seconds_sum']:.2f}s (bao gồm thời gian throttle/retry; không phải độ trễ mạng thuần). Dùng DailySSI hiện có, rate cấu hình 2 requests/s, tối đa hai attempt cho lỗi transient; không suy ra hạn mức tài khoản từ rate này.

36 request OHLC dạng ngày YYYY/MM/DD theo mô tả tài liệu bị HTTP 400, không phải data rỗng. Sáu timestamp controls ban đầu thành công, sau đó dùng 30 request xác minh định dạng trong phần ngân sách còn lại; tổng vẫn 108. Không sửa collector: format timestamp collector hiện dùng hoạt động. HTTP 400 không retry vô hạn; retained error logs tách khỏi native success. Schema error/empty/valid được giữ riêng.

ALT HNX 25/11 có pair native VALID mới; cả range timestamp và single-day đều trả bản ghi. 1/18 stock-days rỗng được lấy mẫu có pair mới = 5,56%, không suy rộng ra toàn bộ. Trong phép thử mới, số single-day VALID bị fresh range bỏ sót = {query['comparison']['single_valid_missing_from_fresh_range']}. Hai query diễn ra khác thời điểm; không khẳng định nguyên nhân nội bộ SSI hoặc quan hệ nhân quả chỉ do shape. Đợt giai đoạn 1 vẫn có bằng chứng query shape/timing khác phản hồi, nên fallback được đề xuất có giới hạn, không áp tự động hoặc retry 3.248 hàng hàng loạt.

ALT mới chỉ được ghi trong [stock_day_resolution.csv](stock_day_resolution.csv), raw riêng và checksum. Candidate/active cũ chưa merge: baseline vẫn 3.248 EMPTY; đã có 1 pair bằng chứng mới, còn 3.247 chưa có pair mới. Đây không đồng nghĩa 3.247 mã không giao dịch.

[query_strategy_comparison.json](query_strategy_comparison.json) có từng query, dates, response rows, HTTP status/attempt, thời gian, nguồn/SHA và ngân sách; [query_stock_day_results.csv](query_stock_day_results.csv) có so sánh từng cặp; [query_sample_plan.json](query_sample_plan.json) là kế hoạch đã chốt trước fetch. Replay kiểm tra checksum và query identity, không gọi SSI lại.

## TASK-1B-07 — BNW và tác động tài chính

Open 17.295,6 > High 17.089,862 vẫn tái hiện. Close OHLC/Summary 16.897,841, quantity cùng 200; Summary priceChange 400, return +2,3%, Master refPrice 17.400 cho change/ref = +2,2988506%. Ngược lại close/ref - 1 = -2,8859713% chỉ là chẩn đoán khác cơ sở giá, không dùng để thay lợi suất chính thức.

OHLC value 3.379.568,2 khác Summary totalMatchValue 3.520.000; file SSI trước đó xác nhận bộ adjusted và unadjusted tương ứng. Cross-endpoint và file cùng SSI không phải xác nhận từ một nhà cung cấp độc lập. Có thêm native exact-day mới, đối chiếu tại [bnw_impact_analysis.json](bnw_impact_analysis.json). Không kết luận toàn stock-day hợp lệ từ Close/volume khớp.

Phép thử field withholding Open/High trên bản sao cho panel hoàn toàn giống baseline: các chỉ báo dùng return từ Summary/priceChange-reference, Close chỉ phục vụ diagnostic, totalMatchValue phục vụ liquidity. OHLC history và candle vẫn invalid; không thể đánh dấu candle hợp lệ hoặc phê duyệt field-level quarantine chỉ dựa trên kết quả này.

Phép thử omission toàn stock-day trên bản sao tạo **346 khác biệt giá trị metric**, **310 board-date bị ảnh hưởng** ở UPCOM/ALL; HOSE/HNX không ảnh hưởng trực tiếp. Cụ thể bỏ một mã UP: n_up/n_valid giảm một ở 14/04, A/D Line giảm một từ ngày đó đến hết dữ liệu; MA5 chịu ảnh hưởng năm phiên. Net Breadth, EW, A/D Ratio, AAR, Up Value, Up/Down Value, dispersion thay đổi tại ngày gốc; Median và số DOWN/FLAT không đổi trong mẫu thực này nhưng vẫn là dependency cần đánh giá khi quarantine khác. Mọi indicator và feature/Market Regime được tính lại bằng engine/config hiện có: **0 label và 0 classification_reason thay đổi** trong phép thử BNW. Chưa đánh giá toàn bộ tổ hợp missingness như một production treatment.

[bnw_financial_impact_analysis.csv](bnw_financial_impact_analysis.csv), [bnw_regime_changes.csv](bnw_regime_changes.csv), [bnw_dependency_references.json](bnw_dependency_references.json) và [bnw_research_only/manifest.json](bnw_research_only/manifest.json) ghi rõ RESEARCH_ONLY_NOT_FOR_PUBLICATION. Không tạo giá/candle thay thế hoặc loại BNW khỏi official history.

Để minh họa độ bất định do missingness, ALL 25/11 observed breadth {sensitivity.observed_net_breadth_pct:.2f}%; khoảng nhận dạng hướng giá có thể từ {sensitivity.direction_only_lower_bound_pct:.2f}% đến {sensitivity.direction_only_upper_bound_pct:.2f}% nếu mọi unresolved đều eligible và có return hữu hạn. Đây là bound có điều kiện, không phải dữ liệu được điền hoặc ước lượng thị trường. Thiếu return/value không cho phép ràng buộc đầy đủ median/EW/liquidity/Regime mà không có giả định thêm. [missing_breadth_sensitivity.csv](missing_breadth_sensitivity.csv).

## Phương án chính sách, kiểm thử và bàn giao

Đã chuẩn bị các đề xuất để xem xét, **chưa áp production**: [verification_policy_options.md](verification_policy_options.md), [data_coverage_policy.md](data_coverage_policy.md), [quarantine_policy.md](quarantine_policy.md), [quality_gate_review.md](quality_gate_review.md). Ưu tiên BNW A nếu có correction; B whole-day quarantine chỉ là lựa chọn nghiên cứu chờ phê duyệt; C chưa đủ chứng cứ độc lập, D cần quyết định riêng về basis. Không thay gate hoặc threshold để candidate vượt kiểm định.

**{tests['tests_run']}/{tests['tests_run']} kiểm thử {tests['status']}**, gồm toàn bộ 89 cũ và {tests['tests_run']-89} mới: chuỗi thiếu theo phiên, không look-ahead, profile không suy diễn no-trade, historical pair invalid/mismatch, universe flag không tự loại, sample budget, bounds, range/single replay không publish, raw tampering và request cap. [tests.json](tests.json), [tests.txt](tests.txt). Đây không phải production acceptance hoặc nghiệm thu browser/cloud.

Preservation **{checks['status']}**: {checks['existing_source_files_checked']} file hiện hữu không đổi, hash 94 output active, output candidate phase 1, 6.100 raw manifest entries cùng native probe và tài liệu primary được kiểm tra lại. [preservation_checks.json](preservation_checks.json). Source mới: `src/eod_sync/quality_audit.py`, `scripts/audit_eod_phase1b.py`, `scripts/fetch_eod_quality_sources.py`, `tests/test_eod_quality_audit.py`; báo cáo/scenario trong thư mục này. Không sửa source hiện hữu. Pypdf chỉ cài ở `.tmp/phase1b-pdf` phục vụ đọc tài liệu; không đổi dependencies. Raw/source documents ở ignored `data/`, không commit/upload cloud. Không thay Windows task, Dashboard, VN-Index hoặc 20-stock collector, không mở rộng 50 mã.

Acceptance đầy đủ và phạm vi từng PASS/DEFERRED/BLOCKED tại [acceptance_results.json](acceptance_results.json). TASK-01..04 đã thực hiện về chẩn đoán/nghiên cứu; không có tuyên bố tất cả nguyên nhân missing đã được giải quyết. AC-Q10 và Q15 vẫn BLOCKED vì chưa có policy approved hoặc dữ liệu đủ để công bố. Các task classifier/quarantine/coverage/gate production và comparative candidates đầy đủ chưa triển khai theo giới hạn mục 17.

Đề nghị xem xét riêng chính sách bằng chứng lifecycle, coverage sidecar giữ UNKNOWN và treatment BNW trước bước tiếp. Active/dashboard xác nhận vẫn **17/11/2026**; không báo UP_TO_DATE, không công bố candidate nghiên cứu như chính thức.
'''
    (OUT/'phase1b_report.md').write_text(report,encoding='utf-8')
    print(json.dumps({'diagnostic_status':result['diagnostic_scope_status'],'publication':'BLOCKED',
        'tests':tests['tests_run'],'new_valid_not_merged':len(newly_valid),'preservation':checks['status']}))


if __name__=='__main__':
    main()
