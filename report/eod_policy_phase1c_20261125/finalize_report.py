"""Recheck immutable inputs, replay research policy and prepare the 1C handover."""
from datetime import datetime,timezone
import json
import io
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import numpy as np
import pandas as pd
from src.eod_sync.core import atomic_json,digest
from src.eod_sync.recovery import verify_manifest
from src.eod_sync.scoped_quality import (POLICY_VERSION,verify_candidate_manifest,apply_quarantine,
    resolve_stock_day,conditional_ad_ratio_bounds,scoped_gates)
from src.market_indicators import calculate_market_indicators
from src.market_regime_classifier import RegimeConfig,prepare_regime_features,classify_market_regimes

OUT=Path(__file__).resolve().parent


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    inventory={k:ROOT/v for k,v in read(OUT/'candidate_inventory.json').items()}
    alt=read(OUT/'alt_integration.json');run=ROOT/alt['run'];registry=read(OUT/'quarantine_registry.json')
    before=read(OUT/'inspection_before.json');now=datetime.now(timezone.utc).isoformat()
    old_source=read(OUT/'source_before.json')
    changed=[n for n,h in old_source.items() if not (ROOT/n).exists() or digest(ROOT/n)!=h]
    formula_names=['src/market_indicators.py','src/market_regime_classifier.py','configs/market_regime.json']
    prior_probe=read(ROOT/'report/eod_quality_phase1b_20261125/query_strategy_comparison.json')
    proof={'checked_at':now,'active_unchanged':before['active']==read(ROOT/'data/eod_sync/active.json'),
        'original_phase1_raw':verify_manifest(ROOT/alt['source_run']),
        'new_supplement_raw':verify_manifest(run),
        'existing_source_files_checked':len(old_source),'existing_files_changed_during_shared_workspace_work':changed,
        'financial_source_unchanged':all(digest(ROOT/n)==old_source[n] for n in formula_names),
        'financial_source_sha256':{n:digest(ROOT/n) for n in formula_names},
        'raw_root_input_copies_match_source':{n:digest(run/n)==digest(ROOT/alt['source_run']/n) for n in
            ['universe_daily.csv','universe_audit.json','plan.json','rule_config.json']},
        'candidates':{k:verify_candidate_manifest(v) for k,v in inventory.items()},
        'phase1b_native_probe_mismatches':[name for r in prior_probe['results'] for name,sha in r['source_sha256'].items()
                                         if digest(ROOT/name)!=sha],
        'api_calls_phase1c':0,'production_publication_called':False}
    # Deterministic availability replay uses pinned observed time and provenance, not today's clock.
    ledger=pd.read_csv(inventory['C3']/'stock_day_resolution.csv',keep_default_na=False)
    as_of=ledger.observed_at.iloc[0];ref=ledger.evidence_reference.iloc[0];sha=ledger.evidence_sha256.iloc[0]
    if digest(ROOT/ref)!=sha:raise ValueError('Availability provenance changed')
    expected=[resolve_stock_day({'board':r.board,'symbol':r.symbol,'trading_date':r.tradingDate},
        r.raw_status,[],ROOT,as_of,ref,sha) for r in ledger.itertuples(index=False)]
    replay=pd.DataFrame(expected).rename(columns={'trading_date':'tradingDate'}).fillna('')
    pd.testing.assert_frame_equal(ledger,replay,check_dtype=False)
    proof['availability_replay_stock_days']=len(replay);proof['availability_replay_exact']=True
    # Full indicator/feature/regime replay on immutable analytical input; no publishing path invoked.
    source=pd.read_csv(inventory['C2']/'processed/market_ohlcv_full.csv')
    masked=apply_quarantine(source,registry['whole_stock_day_events'])
    target=pd.read_csv(inventory['C4B']/'processed/market_ohlcv_full.csv')
    keys=['board','symbol','tradingDate']
    pd.testing.assert_frame_equal(masked.sort_values(keys).reset_index(drop=True),target.sort_values(keys).reset_index(drop=True),check_dtype=False)
    panel=pd.read_csv(inventory['C4B']/'processed/market_stock_daily.csv');panel.tradingDate=pd.to_datetime(panel.tradingDate)
    index=pd.read_csv(inventory['C4B']/'processed/market_index_returns.csv');index.tradingDate=pd.to_datetime(index.tradingDate)
    cfg=RegimeConfig(**read(run/'rule_config.json'))
    daily=calculate_market_indicators(panel)
    regimes=classify_market_regimes(prepare_regime_features(daily,panel,index,cfg),cfg)
    for name,actual in [('market_indicators_daily.csv',daily),('market_regimes_daily.csv',regimes)]:
        saved=pd.read_csv(inventory['C4B']/'processed'/name);saved.tradingDate=pd.to_datetime(saved.tradingDate)
        # Match the existing CSV artifact contract: diagnostic empty strings serialize
        # as empty cells and parse as NaN. Do not reinterpret any financial value.
        serialized=pd.read_csv(io.StringIO(actual.to_csv(index=False,date_format='%Y-%m-%d')))
        serialized.tradingDate=pd.to_datetime(serialized.tradingDate)
        pd.testing.assert_frame_equal(saved,serialized,check_dtype=False,rtol=1e-10,atol=1e-10)
    calendars={b:sorted(g.tradingDate.dt.strftime('%Y-%m-%d').unique()) for b,g in index.groupby('board')}
    calendars['ALL']=sorted(index.tradingDate.dt.strftime('%Y-%m-%d').unique())
    gate_replay=scoped_gates(pd.read_csv(inventory['C5']/'coverage_sidecar.csv'),
        pd.read_csv(inventory['C5']/'processed/market_indicators_daily.csv'),
        pd.read_csv(inventory['C5']/'processed/market_regimes_daily.csv'),True,calendars)
    saved_gate=pd.read_csv(inventory['C5']/'scoped_readiness.csv')
    pd.testing.assert_frame_equal(saved_gate,pd.read_csv(io.StringIO(gate_replay.to_csv(index=False))),check_dtype=False)
    proof['scoped_gate_replay_exact']=True
    proof['quarantine_replay_exact']=True;proof['full_indicator_regime_replay_exact']=True
    proof['status']='PASS' if (proof['active_unchanged'] and proof['financial_source_unchanged'] and
        proof['original_phase1_raw']['status']=='PASS' and proof['new_supplement_raw']['status']=='PASS' and
        all(proof['raw_root_input_copies_match_source'].values()) and not proof['phase1b_native_probe_mismatches']) else 'FAIL'
    atomic_json(OUT/'preservation_and_replay.json',proof)
    sensitivity=pd.read_csv(OUT/'financial_sensitivity_analysis.csv')
    lookup={(r.board,str(r.tradingDate)[:10]):r for r in daily.itertuples(index=False)}
    for i,row in sensitivity[sensitivity.indicator.eq('ad_ratio')].iterrows():
        observed=lookup[(row.board,row.tradingDate)]
        bounds=conditional_ad_ratio_bounds(observed.n_up,observed.n_down,row.unresolved_count)
        sensitivity.loc[i,'lower_bound']=bounds['lower_bound'];sensitivity.loc[i,'upper_bound']=bounds['upper_bound']
        sensitivity.loc[i,'bounds_status']='CONDITIONAL_DIRECTION_RATIO_'+bounds['upper_status']
        sensitivity.loc[i,'threshold_crossings']=json.dumps({'one':bool(bounds['lower_bound']<=1 and
            (bounds['upper_bound'] is None or bounds['upper_bound']>=1)) if bounds['lower_bound'] is not None else None})
    sensitivity.to_csv(OUT/'financial_sensitivity_analysis.csv',index=False,encoding='utf-8-sig')
    comparison=pd.read_csv(OUT/'comparative_candidate_results.csv')
    if 'regime' in comparison:comparison=comparison.rename(columns={'regime':'research_observed_regime'})
    comparison['environment']='RESEARCH_ONLY'
    comparison['engine_coverage_denominator']='OBSERVED_PANEL_NOT_ELIGIBLE_UNIVERSE'
    comparison['market_regime_publication_status']='BLOCKED'
    comparison['publication_assessment_basis']='NEW_SCOPED_POLICY_MISSING_ELIGIBILITY_AND_HISTORY'
    comparison.loc[comparison.candidate.eq('C0'),'market_regime_publication_status']='VERIFIED'
    comparison.loc[comparison.candidate.eq('C0'),'publication_assessment_basis']='INHERITED_LEGACY_ACTIVE_NOT_NEW_1C_CERTIFICATION'
    comparison.to_csv(OUT/'comparative_candidate_results.csv',index=False,encoding='utf-8-sig')
    tests=read(OUT/'tests.json');threshold=read(OUT/'threshold_analysis.json');bnw=read(OUT/'bnw_quarantine_comparison.json')
    gate=pd.read_csv(OUT/'scoped_readiness.csv')
    target_dates=set(pd.read_csv(OUT/'stock_day_resolution.csv').tradingDate)
    target_gate=gate[gate.tradingDate.isin(target_dates)]
    target_gate.to_csv(OUT/'target_scoped_readiness.csv',index=False,encoding='utf-8-sig')
    coverage=pd.read_csv(OUT/'coverage_sidecar.csv')
    compact=coverage[coverage.indicator.eq('net_breadth_pct')][['board','tradingDate','expected_count','valid_count','unresolved_count','observed_coverage']].copy()
    compact['observed_coverage_pct']=(compact.observed_coverage*100).round(2)
    compact.to_csv(OUT/'target_coverage_summary.csv',index=False,encoding='utf-8-sig')
    readiness=target_gate.groupby(['board','publication_status']).size().rename('indicator_sessions').reset_index()
    readiness.to_csv(OUT/'publication_scope_summary.csv',index=False,encoding='utf-8-sig')
    policies={
        'availability_policy.md':'''# Availability policy — EOD_QUALITY_1C_V1

Theo policy_decision.txt, classification và coverage được phê duyệt triển khai; production publication vẫn không được phép. `resolve_stock_day` tách availability khỏi eligibility, lưu policy version, source hash, effective_at, observed_at, event IDs và supersession. Decision observed_at là thời điểm đánh giá; không trình bày nó như thời điểm dữ liệu đã biết trong lịch sử.

VALID dùng gate native OHLC/Summary hiện có; không suy từ Close đơn lẻ. INVALID_OHLCV/Summary/schema/close/volume mismatch → INVALID_DATA. Một nguồn thiếu hoặc xung đột → UNPAIRED_OR_CONFLICTING. Hai nguồn rỗng → EMPTY_UNRESOLVED. MISSING_DATA chỉ khi có chứng cứ expected activity mà record không có. Request lỗi không tự chứng minh đã có giao dịch.

VERIFIED_NO_TRADE yêu cầu eligible evidence, zero matched quantity/value có finality và đúng phạm vi, thời gian/identity/checksum. EXPLICIT_NO_TRADE sentinel từ gate hiện tại được giữ tương thích, reason code riêng; không tạo return 0, không thêm UNCHANGED và không sửa công thức. INELIGIBLE cần lifecycle interval đã rà supersession, không có trading-data contradiction. Cả phiên phải được bao phủ; sự kiện đình chỉ giữa ngày không tự loại toàn stock-day. Evidence có observed_at tương lai không được dùng trong replay as-of.

Tất cả bằng chứng status mới trong corpus hiện tại còn thiếu chuỗi hiệu lực đầy đủ, nên không import DRH/ECI/GKM thành eligibility tự động. Trong năm phiên mục tiêu, eligibility vẫn UNKNOWN và không có bulk no-trade/ineligible promotion.

Bounded fallback opt-in dùng client DailySSI có sẵn, tối đa hai transient attempts, max_pairs mặc định 3 (trần 10), technical hypothesis rõ ràng. Negative và RESERVED checkpoint được persist trước request; replay không phát sinh mạng cho cùng hypothesis. Crash không có kết quả chắc chắn → review, không retry vô hạn. Checksum sai → chặn. Giai đoạn 1C không gọi API fallback; chỉ dùng raw ALT đã có.
''',
        'scoped_quality_gate_policy.md':'''# Scoped Quality Gate — triển khai nghiên cứu, chưa kích hoạt production

1. Raw integrity: candidate/source manifest, identity, đường dẫn và checksum phải đạt; lỗi chặn tất cả scope phụ thuộc.
2. Stock-day/field: phân loại availability, giữ nguyên invalid và contradiction; field quarantine không miễn lỗi toàn stock-day khi chưa có xác minh riêng.
3. Board/session: kiểm tra HOSE/HNX/UPCOM theo ngày; unknown eligibility và unresolved không được che bằng coverage ALL. Expected session vắng phải xuất BLOCKED, không nén calendar.
4. Indicator: required field và numerator theo dependency map. Return cần hữu hạn, value cần cùng return và matched value không âm. Sidecar độc lập, không đổi mẫu số của engine. Ratio mẫu số bằng 0 vẫn undefined.
5. History/Regime: MA5 cần năm expected sessions đủ điều kiện; A/D Line cần toàn origin; Regime kiểm tra benchmark, MA20 previous, lagged Q25/Q75/history counts và các dependency. Chưa đủ bằng chứng → official label null, result INDETERMINATE/BLOCKED. Một label observed tính ra không được coi là VERIFIED.
6. Scoped publication: VERIFIED chỉ khi mọi gate áp dụng đạt. ALL cần cả ba sàn; HOSE tốt không làm ALL verified. PROVISIONAL chỉ dành cho observed single-session analytics có sidecar và hạn chế rõ ràng. Missing/invalid history không tự được nối vào verified history.

Publication status (VERIFIED/PROVISIONAL/BLOCKED) độc lập operational status (UPDATING/FAILED/STALE/UP_TO_DATE). Production flag luôn false trong giai đoạn này. Gate code không chọn một threshold coverage mới để candidate vượt kiểm định.

Expected count = stock candidates từ MasterData đúng ngày và catalog/legacy stock, union retained rows. Đây không phải PIT listed/eligible đã xác nhận. listed_count/eligible_count và value benchmark null nếu thiếu bằng chứng; coverage resolution không tự coi là 100%. Quarantine luôn còn trong completeness ledger và expected denominator; valid/indicator counts tách riêng, không làm completeness tăng giả.
''',
        'publication_policy_proposal.md':'''# Publication policy proposal — kết quả cần xem xét trước production

Hai lớp đã được stage tách biệt trong C5/layers của research environment, mỗi lớp có active_manifest.json, manifest, analytics long format và coverage sidecar riêng. Verified hiện không có scope mới đủ điều kiện. Provisional không được seed/append verified history và không có official Market Regime label bị chặn.

Các phiên 18,19,20,23,25/11: bảy chỉ báo đơn phiên trên HOSE/HNX/UPCOM/ALL có thể trình bày trong một chế độ nghiên cứu/provisional rõ ràng: Net Breadth, Median Return, EW Return, A/D Ratio, AAR, Up/Down Matched Value Ratio và Return Dispersion. Phải ghi đây là tập quan sát hợp lệ, ngày dữ liệu, số expected/valid/unresolved, eligibility UNKNOWN, return/value basis và denominator. Không gọi đây là độ rộng đầy đủ thị trường hay kết quả Verified.

Net Breadth MA5, Cumulative A/D Line và Market Regime của các phiên mục tiêu vẫn BLOCKED bởi dependency lịch sử/eligibility chưa xác minh. Lớp Verified active hiện tại đến 17/11 được giữ nguyên; đó là baseline được kế thừa, không phải chứng nhận lại toàn lịch sử dưới policy 1C.

Các quyết định đã phê duyệt (classification, sidecar, fallback có giới hạn, scoped-gate nghiên cứu, BNW whole-day nghiên cứu) không cần xin lại. Còn cần xem xét trước activation: triển khai giao diện/consumer cho Provisional, approval riêng áp quarantine production và quy tắc revision verified history, scoped publication production contract, source lifecycle/PIT coverage và cutoff/finality. Chưa chọn threshold số mới. Không có quyết định nào ở đây tự cho phép cập nhật active pointer.

BNW ưu tiên correction adjusted chính thức nếu có. Whole-day quarantine là phương án thử nghiệm đã được cho phép, provenance và source history giữ nguyên; field-level không phải lựa chọn production mặc định. Khi có correction phải kiểm tra authority/price basis/checksum/identity/pair, append superseding registry event, tính lại dependency rồi gate; không restore/publish tự động chỉ vì một endpoint trở lại HTTP 200.

Hạ tầng có thể tiếp tục ngay trong test: Session Ledger, gap giữa chuỗi, bounded backfill, calendar có nguồn/hiệu lực, trigger tách cutoff, path normalization và Storage Adapter. Không upload SSI, tạo dịch vụ có phí hoặc kích hoạt scheduler. Thay đổi đồng thời trong workspace được ghi riêng trong preservation_and_replay.json; không coi kiểm thử 1C là nghiệm thu toàn bộ Giai đoạn 2/cloud.
''',
        'coverage_threshold_analysis.md':f'''# Coverage threshold — nghiên cứu đã chạy, chưa đặt ngưỡng production

Thống kê lịch sử theo sàn: historical_coverage_by_board_session.csv và historical_coverage_distribution.csv. Mẫu expected lấy từ same-date MasterData/current+legacy stock identities; eligibility chưa xác minh, nên không gọi đây là phân phối coverage của eligible universe hoàn chỉnh.

Đã chạy {threshold['experiments']} experiments trên {threshold['historical_sessions']} phiên lịch sử cuối đến 17/11, {threshold['board_session_experiment_rows']} cặp sàn–phiên–experiment. Chỉ bỏ các hàng thực khỏi observed valid subset, không tạo giá/return/value. Giữ toàn bộ warm-up và origin trước đó, tính lại indicators và Market Regime bằng engine/config hiện có.

Các retention setting 99%,95%,90%,80% chỉ là cấu hình thí nghiệm, không phải đề xuất publish. Random có hai seed, so sánh missingness tập trung thanh khoản thấp, absolute return cực đoan, và nhóm ICB lớn nhất. Missingness theo sector có thể không đạt đúng số lượng mục tiêu; CSV lưu actual retention. Không mặc định missingness ngẫu nhiên đại diện thiếu dữ liệu thực.

Có {threshold['simulated_market_regime_label_changes']} thay đổi research labels trong 1.600 phép so sánh. Xem threshold_missingness_trials.csv và threshold_sensitivity_summary.csv để đối chiếu từng sàn/phương án. Đây là nhãn trên pseudo-baseline quan sát được, không phải kiểm định accuracy nhãn toàn thị trường. Việc BNW không đổi label không chứng minh missingness khác là vô hại.

Chưa đủ PIT universe, true missing returns, mục tiêu sai số hoặc tiêu chí ổn định được duyệt để khuyến nghị threshold mới. Giữ ngưỡng engine hiện tại, không dùng tỷ lệ cao của một sàn che sàn khác. AC-CQ10 được ghi DEFERRED cho khuyến nghị threshold số; phương pháp và finite experiment đã hoàn tất.
'''}
    for name,text in policies.items():(OUT/name).write_text(text,encoding='utf-8')
    gate_status='PASS' if tests['status']=='PASS' and proof['status']=='PASS' else 'FAIL'
    acceptance={k:{'status':gate_status,'evidence':v} for k,v in {
        'AC-CQ01':'alt_integration.json; alt_transition.csv; new raw manifest',
        'AC-CQ02':'availability_policy.md; stock_day_resolution.csv; deterministic full-ledger replay',
        'AC-CQ03':'coverage_sidecar.csv; expected=7591 on target dates; eligible null; quarantine-inflation tests',
        'AC-CQ04':'indicator_dependency_map.json',
        'AC-CQ05':'bnw_quarantine_comparison.json; C4A/C4B independent research artifacts',
        'AC-CQ06':'quarantine_registry.json; generic replay and verified-correction tests',
        'AC-CQ07':'scoped_quality_gate_policy.md; target_scoped_readiness.csv; raw/board/indicator/history tests',
        'AC-CQ08':'separate C5/layers/verified and provisional manifests; no provisional history seeding',
        'AC-CQ09':'financial_sensitivity_analysis.csv; missingness experiments; INDETERMINATE where unidentified',
        'AC-CQ11':'comparative_candidate_results.csv; comparative_metric_changes.csv',
        'AC-CQ12':'preservation_and_replay.json; old manifests and active unchanged',
        'AC-CQ13':'native supplement only; experimental row deletion labelled; no return/value filling',
        'AC-CQ14':'tests.json; baseline 100 IDs explicitly checked',
        'AC-CQ15':'publication_policy_proposal.md; production approval not inferred'}.items()}
    acceptance['AC-CQ10']={'status':'DEFERRED','evidence':'coverage_threshold_analysis.md; no numeric threshold proposed without adequate basis'}
    new_sources=['src/eod_sync/scoped_quality.py','src/eod_sync/bounded_fallback.py',
        'scripts/build_eod_phase1c.py','scripts/analyze_eod_phase1c.py','tests/test_scoped_quality.py']
    result={'research_implementation_status':gate_status,'production_acceptance':'NOT_PERFORMED',
        'production_publication_status':'BLOCKED','active_date':before['active']['latest_synced_trading_date'],
        'policy_version':POLICY_VERSION,'approval_reference':'policy_approval.json',
        'stock_day_counts':alt['counts_after'],'acceptance':dict(sorted(acceptance.items())),
        'tests':tests,'new_source_files':new_sources,
        'shared_core_file_touched':'src/eod_sync/core.py (path compatibility helper; concurrent infrastructure work replaced/expanded this shared file)',
        'concurrent_existing_file_changes':changed,
        'new_verified_scopes':target_gate[target_gate.publication_status.eq('VERIFIED')][['board','tradingDate','indicator']].to_dict('records'),
        'production_activation_attempted':False,'api_calls_phase1c':0}
    atomic_json(OUT/'acceptance_results.json',result)
    scope_lines=['| Phạm vi 18–25/11 | Verified mới | Provisional | Blocked |','|---|---|---|---|']
    for board in ['HOSE','HNX','UPCOM','ALL']:
        scope_lines.append(f'| {board} | Không | 7 chỉ báo đơn phiên | MA5, A/D Line, Market Regime |')
    criterion_lines=['| Tiêu chí | Kết quả |','|---|---|']+[f'| {k} | {v["status"]} |' for k,v in sorted(acceptance.items())]
    bnw_source=read(ROOT/'report/eod_quality_phase1b_20261125/bnw_impact_analysis.json')
    report=f'''# Giai đoạn 1C — chính sách chất lượng và scoped release

**Triển khai/nghiệm thu nghiên cứu: {gate_status}. Production acceptance: NOT_PERFORMED; publication: BLOCKED.** Active xác nhận vẫn {before['active']['latest_synced_trading_date']}. Không gọi publisher production, không cập nhật pointer. Approval đã pin tại [policy_decision.txt](policy_decision.txt), [policy_approval.json](policy_approval.json).

## Kết quả chính và phạm vi có thể trình bày

{chr(10).join(scope_lines)}

Provisional ở đây mới được stage trong research, chưa hiển thị/kích hoạt dashboard production. Bảy chỉ báo: Net Breadth, Median Return, Equal-Weighted Return, Advance/Decline Ratio, Average Absolute Return, Up/Down Matched Trading Value Ratio, Return Dispersion. Phải kèm ngày, số lượng expected/valid/unresolved và nhãn tập quan sát. Không công bố như kết quả đầy đủ toàn thị trường. C0 legacy active đến 17/11 được giữ nguyên, không phải VERIFIED mới dưới policy 1C. [target_scoped_readiness.csv](target_scoped_readiness.csv), [publication_scope_summary.csv](publication_scope_summary.csv).

## ALT và Availability Classification

Đã kiểm tra native ALT, HNX, 25/11: checksum/query endpoint/symbol/date, dated board từ universe, giá/volume pair và không xung đột checkpoint cũ. Copy native vào clone mới rồi dùng collect.read_pages và observations hiện có; không viết response tổng hợp. Candidate C2 độc lập tính lại qua recalculate hiện có. Counts từ replay: **{alt['counts_after']}**, một chuyển trạng thái duy nhất ALT EMPTY → VALID. Không hard-code counts; không gọi SSI thêm (0 API calls). [alt_integration.json](alt_integration.json), [alt_transition.csv](alt_transition.csv).

Classification hỗ trợ đủ bảy trạng thái, eligibility riêng, evidence hash/version/effective/observed/supersession và sentinel legacy. Toàn bộ **{len(ledger):,} stock-days** lịch sử/target trong C3 có ledger và replay quyết định đúng tuyệt đối trên timestamp/provenance pin. Five target sessions có 7.591 stock-days, 4.344 VALID và 3.247 EMPTY; eligibility vẫn UNKNOWN, không bulk no-trade/ineligible. MasterData không được coi là quyền giao dịch. [stock_day_resolution.csv](stock_day_resolution.csv), ledger lịch sử ở C3, [availability_policy.md](availability_policy.md).

## Sidecar, dependency và scoped gate

Coverage Sidecar tách expected candidates, listed/eligible chưa xác minh (null), observed, valid, no-trade, unresolved, invalid/quarantined và indicator-specific numerator. Giá trị giao dịch thị trường thiếu benchmark độc lập → null. Expected năm phiên vẫn 7.591 kể cả quarantine; không làm tỷ lệ tăng giả bằng bỏ mẫu lỗi. Formula/denominator chính thức của engine giữ nguyên, coverage trong observed panel không thay cho sidecar expected coverage. [coverage_sidecar.csv](coverage_sidecar.csv), [target_coverage_summary.csv](target_coverage_summary.csv).

Dependency map có đủ mười nhóm chỉ báo/Regime: required/optional fields, valid criteria, denominator, history, missingness, quarantine, publication. Gate nhận expected calendar riêng để phát hiện session mất giữa chuỗi, kiểm tra MA5, toàn origin A/D, previous MA20, lagged quantiles và benchmark. ALL không kế thừa pass từ HOSE. [indicator_dependency_map.json](indicator_dependency_map.json), [scoped_quality_gate_policy.md](scoped_quality_gate_policy.md).

Hai layer độc lập nằm trong C5/layers, mỗi lớp có active_manifest, manifest, analytics và sidecar riêng; verified layer mới rỗng, provisional không seed verified history. Market Regime blocked có official label null/INDETERMINATE, giữ raw observed label chỉ trong comparison research. Status công bố tách status thực thi. [candidate_inventory.json](candidate_inventory.json).

## BNW: hai candidate nghiên cứu và provenance

Registry được tạo theo quy tắc candle invalid tổng quát, không miễn trừ ticker. Source candle/legacy history còn nguyên; events có ID, key, fields, original values, source/hash, rule, allowed/prohibited usage, approval research, resolution/time và supersession. Replay không mutate nguồn; correction cần authority, basis, checksum, identity và pair hợp lệ, rồi replay/gate lại. Chưa có correction chính thức để áp production. [quarantine_registry.json](quarantine_registry.json).

C4A cách ly các trường tranh chấp Open/High trong analytical copy, không công nhận candle hợp lệ. Numeric panel/indicator/regime của C4A so C2 giống nhau: **{bnw['C4A_vs_C2_numeric_outputs_identical']}**, vì engine không dùng Open/High trực tiếp. Đây không xác minh độc lập các trường còn lại: native Summary/SSI file là cùng provider; priceChange/ref ≈ +2,29885% khớp reported +2,3%, nhưng adjusted close/ref chẩn đoán ≈ -2,88597%. Volume 200 khớp, OHLC value 3.379.568,2 khác Summary 3.520.000 và cơ sở adjusted/unadjusted. Bằng chứng 1B được tái sử dụng, không sửa giá hoặc trộn basis. Field quarantine không được dùng miễn gate stock-day chưa đủ chứng cứ.

C4B cách ly whole stock-day trên candidate theo approval nghiên cứu, không xóa raw hoặc ledger. Replay tính lại toàn bộ indicators/features/Market Regime. **{bnw['C4B_vs_C2_metric_changes']} thay đổi metric**, tái hiện 1B: **{bnw['reproduces_1B_346_metric_changes']}**; **{bnw['C4B_vs_C2_regime_label_changes']} đổi nhãn Regime**. A/D Line UPCOM/ALL giảm một xuyên suốt phần sau 14/04; MA5 chịu ảnh hưởng năm phiên; thay đổi các chỉ báo tại ngày gốc, không phải chỉ một candle cục bộ. Thử nghiệm này không cho phép ghi đè verified history. [bnw_quarantine_comparison.json](bnw_quarantine_comparison.json), [comparative_metric_changes.csv](comparative_metric_changes.csv).

## Comparative candidates và độ nhạy

C0/C1 là baseline tham chiếu được pin read-only; C2 bổ sung ALT; C3 thêm ledger/sidecar; C4A/C4B hai nghiên cứu quarantine; C5 dùng C4B để đánh giá gate/layer. Các artifact dữ liệu mới độc lập, không thay C0/C1. Comparison theo board/date có A/D/unchanged, chín chỉ báo và observed Regime kèm environment/status/denominator note. [comparative_candidate_results.csv](comparative_candidate_results.csv).

Financial sensitivity có từng phiên/sàn, breadth identification interval, crossing zero và các mốc neutral/Q quan sát; A/D Ratio có conditional direction bounds, upper có thể vô hạn/undefined khi D=0. Các chỉ báo lợi suất/giá trị/chuỗi khác chưa có finite bounds đủ chứng cứ → INDETERMINATE. Bounds có giả định mọi unresolved eligible và return hữu hạn; tuyệt đối không đưa bounds vào indicator engine như dữ liệu. [financial_sensitivity_analysis.csv](financial_sensitivity_analysis.csv).

Đã chạy 20 missingness experiments trên 20 phiên lịch sử, 1.600 so sánh board/session: random hai seed, tập trung low value, extreme absolute return và sector ICB. Chỉ loại hàng thực, không tạo return/value. Có **{threshold['simulated_market_regime_label_changes']} thay đổi nhãn nghiên cứu**; không coi random đại diện missingness thực hoặc observed pseudo-baseline là ground truth toàn thị trường. Chưa chọn ngưỡng mới vì thiếu PIT eligible corpus và mục tiêu stability được duyệt. [coverage_threshold_analysis.md](coverage_threshold_analysis.md), [threshold_missingness_trials.csv](threshold_missingness_trials.csv), [threshold_sensitivity_summary.csv](threshold_sensitivity_summary.csv).

## Kiểm thử, bảo toàn và giới hạn vận hành

**{tests['tests_run']}/{tests['tests_run']} kiểm thử {tests['status']}**, mọi ID trong 100 bài baseline được kiểm tra còn hiện diện. Module mới có {tests.get('tests_by_module',{}).get('tests.test_scoped_quality','?')} bài; các bài bổ sung khác đến từ thay đổi hạ tầng đang đồng thời diễn ra. [tests.json](tests.json), [tests.txt](tests.txt). Không dùng unit tests để kết luận production PASS.

Preservation/replay: **{proof['status']}**. Manifest C0/C1 và mọi candidate, raw run cũ/mới, root inputs, full availability/quarantine replay và full indicator/Regime recompute được đối chiếu. Financial engines/config không đổi; active không đổi. [preservation_and_replay.json](preservation_and_replay.json).

Source mới của 1C: {', '.join('`'+x+'`' for x in new_sources)}; thêm báo cáo và finalize script trong thư mục này. `src/eod_sync/core.py` đã được chạm để bổ sung tương thích path trong khi hạ tầng được sửa đồng thời; bản shared file sau đó được mở rộng bởi luồng hạ tầng. Các thay đổi hiện hữu đồng thời được ghi riêng trong JSON preservation (không tự gán là do 1C, không revert). Rà diff cho thấy phần pipeline hiện có thêm ledger/serialization; 1C không gọi đường production validate/publish đó. Regression đã chạy trên shared working tree hiện tại.

Candidate/raw ở ignored data/, không upload cloud; không mở rộng Net Breadth Realtime, không sửa VN-Index collector, không tạo mô hình tài chính mới, không kích hoạt Windows task hoặc cloud production. Recovery metadata/raw không được thay thế bằng giá suy đoán. Thay đổi hạ tầng khác không được coi là nghiệm thu production trong báo cáo này.

## Acceptance và quyết định tiếp theo

{chr(10).join(criterion_lines)}

AC-CQ10 chỉ DEFERRED phần đề xuất threshold số, không phải bỏ qua nghiên cứu: finite method/experiments đã chạy và cho thấy chưa đủ cơ sở chọn ngưỡng. Không thay threshold hiện tại.

1. VERIFIED mới: chưa có scope nào đủ điều kiện. Duy trì legacy active 17/11.
2. PROVISIONAL: bảy chỉ báo đơn phiên ở HOSE/HNX/UPCOM/ALL, chỉ trên observed subset có sidecar và disclosure; hiện chỉ stage research.
3. BLOCKED: Market Regime, MA5 và cumulative A/D các phiên mục tiêu; mọi kết quả có lỗi raw/field chưa cách ly đúng hoặc thiếu dependency.
4. Có thể trình bày bảy chỉ báo trên trong chế độ Provisional rõ ràng, không gọi là dữ liệu hoàn chỉnh hoặc Verified. Chưa tự bật dashboard mode mới.
5. BNW whole-day làm thay đổi lịch sử như 346 metric và cumulative origin; numeric label stability trong mẫu không phải miễn trừ gate.
6. Còn cần xem xét activation Provisional consumer/UI, áp quarantine/revision production và scoped publication production. Policy classification/sidecar nghiên cứu đã phê duyệt không xin lại; threshold mới chưa có cơ sở đề xuất.
7. Giai đoạn 2 có thể tiếp tục ngay trong test: Session Ledger, missing middle sessions, bounded backfill, calendar, trigger/cutoff, path normalization, Storage Adapter. Không cần chờ SSI sửa mọi nguồn; không đồng nghĩa được upload SSI hoặc bật scheduler/cloud production.

[publication_policy_proposal.md](publication_policy_proposal.md), [acceptance_results.json](acceptance_results.json).
'''
    (OUT/'phase1c_report.md').write_text(report,encoding='utf-8')
    print(json.dumps({'research':gate_status,'production':'BLOCKED','tests':tests['tests_run'],
        'new_verified_scopes':len(result['new_verified_scopes']),'source_changes_recorded':len(changed)}))


if __name__=='__main__':main()
