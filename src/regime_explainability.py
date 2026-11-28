"""Session-specific explanations of published rules; no new classification rules."""
from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
import pandas as pd

from src.market_regime_classifier import RegimeConfig, REGIMES, classify_one, primary_rule_evidence
from src.eod_active import active_base
from src.eod_preview import preview_source
from src.eod_sync.core import digest

TITLES = {'BROAD_RALLY':'Broad Rally — Tăng lan tỏa','NARROW_RALLY':'Narrow Rally — Tăng phân hóa',
    'BROAD_SELL_OFF':'Broad Sell-off — Giảm lan tỏa','CHOPPY':'Choppy — Giằng co, biến động phân hóa',
    'QUIET':'Quiet — Biến động tương đối thấp và thanh khoản suy yếu','UNCLASSIFIED':'UNCLASSIFIED — Chưa đủ điều kiện gán nhãn'}
LABELS = {'index_return_pct':'Benchmark Return','net_breadth_pct':'Net Breadth','median_return_pct':'Median Return',
    'ew_return_pct':'Equal-Weighted Return','breadth_q25':'Q25 Net Breadth','breadth_q75':'Q75 Net Breadth',
    'return_dispersion_pct':'Return Dispersion','dispersion_q25':'Q25 Dispersion','dispersion_q75':'Q75 Dispersion',
    'avg_absolute_return_pct':'Average Absolute Return','aar_q25':'Q25 AAR','aar_q75':'Q75 AAR',
    'liquidity_ratio_20':'Liquidity Ratio / MA20 trước phiên','up_value':'GTGD nhóm tăng','down_value':'GTGD nhóm giảm',
    'ad_ratio':'A/D Ratio','net_breadth_ma5':'Net Breadth MA5','ad_line_change_5':'Thay đổi A/D Line 5 phiên',
    'breadth_sign_changes_5':'Số lần đảo dấu breadth','direction_conflict':'Xung đột hướng ngoài ngưỡng trung tính'}


def number(value):
    try:
        value = float(value)
        return value if np.isfinite(value) else None
    except (ValueError,TypeError): return None


def state(value):
    return 'NOT_EVALUABLE' if value is None else 'TRUE' if value else 'FALSE'


def threshold_label(field,cfg):
    return LABELS.get(field,field).replace('Q25',f'Q{cfg.low_quantile*100:g}').replace('Q75',f'Q{cfg.high_quantile*100:g}')


def rule_tree(tree,cfg):
    result = {k:v for k,v in tree.items() if k not in ['value','children']}
    result['state'] = state(tree['value'])
    if 'field' in tree: result['label'] = LABELS.get(tree['field'],tree['field'])
    if tree.get('thresholdField'): result['thresholdLabel']=threshold_label(tree['thresholdField'],cfg)
    if 'children' in tree: result['children'] = [rule_tree(child,cfg) for child in tree['children']]
    return result


def signals(row, result, cfg):
    specs = {
      'up_value_dominates':('up_value','GT','down_value'), 'down_value_dominates':('down_value','GT','up_value'),
      'ad_ratio_above_one':('ad_ratio','GT',1),'ad_ratio_below_one':('ad_ratio','LT',1),'ad_ratio_at_most_one':('ad_ratio','LE',1),
      'ma5_positive':('net_breadth_ma5','GT',0),'ma5_negative':('net_breadth_ma5','LT',0),'ma5_not_positive':('net_breadth_ma5','LE',0),
      'ad_line_rising_5':('ad_line_change_5','GT',0),'ad_line_falling_5':('ad_line_change_5','LT',0),'ad_line_not_rising_5':('ad_line_change_5','LE',0),
      'index_above_ew':('index_return_pct','GT','ew_return_pct'),'ew_not_below_index':('ew_return_pct','GE','index_return_pct'),
      'dispersion_high':('return_dispersion_pct','GT','dispersion_q75'),'aar_high':('avg_absolute_return_pct','GT','aar_q75'),
      'aar_low':('avg_absolute_return_pct','LT','aar_q25'),'breadth_neutral':('net_breadth_pct','ABS_LE',cfg.neutral_breadth_pct),
      'median_neutral':('median_return_pct','ABS_LE',cfg.neutral_median_return_pct),'ew_neutral':('ew_return_pct','ABS_LE',cfg.neutral_ew_return_pct),
      'ma5_neutral':('net_breadth_ma5','ABS_LE',cfg.neutral_breadth_pct),'repeated_breadth_reversals':('breadth_sign_changes_5','GE',cfg.min_sign_changes_5),
      'breadth_not_neutral':('net_breadth_pct','ABS_GT',cfg.neutral_breadth_pct),'ew_not_neutral':('ew_return_pct','ABS_GT',cfg.neutral_ew_return_pct)}
    def items(field, status):
        names = str(result.get(field,'')).split(';')
        output=[]
        for name in names:
            if not name: continue
            left,operator,right=specs[name]
            output.append({'id':name,'label':LABELS[left], 'field':left,'operator':operator,
                'thresholdField':right if isinstance(right,str) else None,'thresholdLabel':threshold_label(right,cfg) if isinstance(right,str) else None,'left':number(row.get(left)),
                'right':number(row.get(right)) if isinstance(right,str) else right,'state':status})
        return output
    return {'supporting':items('supporting_signals','TRUE'),
            'notSupporting':items('not_supporting_signals','FALSE'),
            'unavailable':items('unavailable_confirmation_signals','NOT_EVALUABLE'),
            'contradicting':items('contradicting_signals','TRUE')}


def explain_regime(row: dict, cfg: RegimeConfig | None = None) -> dict:
    cfg=cfg or RegimeConfig()
    evaluated=classify_one(row,cfg)
    trees=primary_rule_evidence(row,cfg)
    published=str(row.get('regime',evaluated['regime']))
    consistent=published==evaluated['regime'] and str(row.get('classification_reason',evaluated['classification_reason']))==evaluated['classification_reason']
    for label in REGIMES:
        field='candidate_'+label.lower()
        if field in row and row[field]!=evaluated[field]: consistent=False
    for field in ['supporting_signals','contradicting_signals','not_supporting_signals','unavailable_confirmation_signals','matched_rules','unevaluable_rules']:
        if field in row:
            stored='' if pd.isna(row[field]) else str(row[field])
            if stored!=evaluated[field]:consistent=False
    board=str(row.get('board',''))
    day=str(row.get('tradingDate',''))[:10]
    def fmt(field):
        value=number(row.get(field))
        return 'chưa có' if value is None else f'{value:.4f}'.replace('.',',')
    if published=='QUIET':
        summary=f"AAR {fmt('avg_absolute_return_pct')} dưới Q{cfg.low_quantile*100:g} {fmt('aar_q25')}, Dispersion {fmt('return_dispersion_pct')} dưới Q{cfg.low_quantile*100:g} {fmt('dispersion_q25')} và Liquidity Ratio {fmt('liquidity_ratio_20')} dưới {cfg.low_liquidity_ratio:g}. Đây là biến động/thanh khoản thấp tương đối, không khẳng định hướng giá trung tính."
    elif published=='NARROW_RALLY':
        breadth=trees['NARROW_RALLY']['children'][1]['children'][0]['value']
        median=trees['NARROW_RALLY']['children'][1]['children'][1]['value']
        trigger='cả breadth yếu và Median không dương' if breadth and median else 'breadth không vượt ngưỡng yếu/trung tính' if breadth else 'Median Return không dương'
        summary=f"Benchmark Return {fmt('index_return_pct')} dương; nhánh kích hoạt là {trigger}. Net Breadth {fmt('net_breadth_pct')}, Median {fmt('median_return_pct')}, EW Return {fmt('ew_return_pct')}."
    elif published in ('BROAD_RALLY','BROAD_SELL_OFF'):
        boundary='breadth_q75' if published=='BROAD_RALLY' else 'breadth_q25'
        summary=f"Net Breadth {fmt('net_breadth_pct')} vượt ngưỡng theo hướng phân loại {fmt(boundary)}; Median {fmt('median_return_pct')} và EW Return {fmt('ew_return_pct')} cùng dấu {'dương' if published=='BROAD_RALLY' else 'âm'}."
    elif published=='CHOPPY':
        branch=trees['CHOPPY']['children'][1]['children']
        reason='breadth trong vùng trung tính' if branch[0]['value'] else 'các chỉ báo hướng xung đột'
        summary=f"Dispersion {fmt('return_dispersion_pct')} vượt Q75 {fmt('dispersion_q75')}, đồng thời {reason}. Xác nhận đảo chiều theo thời gian được trình bày riêng."
    else:
        summary={'NO_RULE_MATCH':'Các điều kiện hiện có không khớp trạng thái nào; không ép gán nhãn.',
                 'DATA_QUALITY':'Dữ liệu chưa đạt yêu cầu chất lượng hoặc thiếu đầu vào cốt lõi.',
                 'EARLIER_RULE_NOT_EVALUABLE':'Một quy tắc ưu tiên cao hơn chưa đánh giá được, nên chưa chọn nhãn sau đó.',
                 'INSUFFICIENT_FEATURES_OR_HISTORY':'Thiếu đầu vào hoặc lịch sử để đánh giá đủ các quy tắc.'}.get(evaluated['classification_reason'],'Chưa thể gán nhãn.')
    if not consistent: summary='Không xác minh được lời giải thích: nhãn/lý do đã lưu không khớp quy tắc tính lại.'
    groups=signals(row,evaluated,cfg)
    direction=[]
    for field,bound in [('net_breadth_pct',cfg.neutral_breadth_pct),('median_return_pct',cfg.neutral_median_return_pct),('ew_return_pct',cfg.neutral_ew_return_pct)]:
        v=number(row.get(field))
        direction.append({'field':field,'value':v,'neutralBound':bound,'direction':'UNKNOWN' if v is None else 'UP' if v>bound else 'DOWN' if v < -bound else 'NEUTRAL'})
    signs={r['direction'] for r in direction}-{ 'NEUTRAL' }
    heading='UNKNOWN' if 'UNKNOWN' in signs else 'MIXED' if {'UP','DOWN'}<=signs else 'DOWN' if 'DOWN' in signs else 'UP' if 'UP' in signs else 'NEUTRAL'
    short=summary
    if consistent and published=='QUIET': short=f"AAR và Dispersion dưới Q{cfg.low_quantile*100:g}; thanh khoản {fmt('liquidity_ratio_20')}× MA20. Hướng giá: {'giảm' if heading=='DOWN' else 'tăng' if heading=='UP' else 'phân hóa' if heading=='MIXED' else 'chưa xác định' if heading=='UNKNOWN' else 'trung tính'}."
    elif consistent and published=='NARROW_RALLY': short=f"Benchmark tăng {fmt('index_return_pct')}%; quy tắc kích hoạt bởi {trigger}."
    benchmark=number(row.get('index_return_pct'));ew=number(row.get('ew_return_pct'))
    leaves=trees['QUIET']['children']
    return {'board':board,'tradingDate':day,'publishedRegime':published,'recomputedRegime':evaluated['regime'],
        'title':TITLES.get(published,published),'summary':summary,'shortSummary':short,'classificationReason':evaluated['classification_reason'],
        'selectedRule':published if published in trees else None,
        'rules':[{'regime':label,'priority':i+1,**rule_tree(trees[label],cfg)} for i,label in enumerate(REGIMES)],
        'quality':{'pass':evaluated['quality_pass'],'coveragePct':number(row.get('coverage_pct')),'minimumCoveragePct':cfg.min_coverage_pct,
            'validStocks':number(row.get('n_valid')),'minimumValidStocks':cfg.min_valid_stocks,'missingCoreFeatures':evaluated['missing_core_features'].split(';') if evaluated['missing_core_features'] else []},
        'signals':groups,'values':{k:number(row.get(k)) for k in LABELS if k!='direction_conflict'},
        'benchmark':{'symbol':str(row.get('index_symbol','')),'board':'HOSE' if board=='ALL' else board,
            'returnPct':benchmark,'ewReturnPct':ew,'gapPercentagePoints':benchmark-ew if benchmark is not None and ew is not None else None,
            'indicatorScope':'HOSE+HNX+UPCOM' if board=='ALL' else board,
            'caveat':'VN-Index là tham chiếu HOSE; chỉ báo gộp ba sàn. Phân kỳ chưa chứng minh nhóm vốn hóa lớn dẫn dắt hoặc nguyên nhân dòng tiền.' if board=='ALL' else 'Phân kỳ chỉ số và EW Return là mô tả, chưa chứng minh nguyên nhân dòng tiền.'},
        'quietDimensions':{'volatility':'LOW' if all(c['value'] is True for c in leaves[:2]) else 'UNKNOWN' if any(c['value'] is None for c in leaves[:2]) else 'NOT_LOW',
            'liquidity':'UNKNOWN' if leaves[2]['value'] is None else 'LOW' if leaves[2]['value'] else 'NOT_LOW',
            'direction':heading,'directionSignals':direction},
        'validation':{'ruleConsistency':'PASS' if consistent else 'FAIL','financialInterpretation':'WITH_CAVEATS' if groups['contradicting'] or board=='ALL' else 'DESCRIPTIVE_ONLY',
            'independentEconomicValidation':'NOT_AVAILABLE','note':'Tái tính đúng quy tắc không chứng minh một trạng thái kinh tế độc lập hay khả năng dự báo.'},
        'config':asdict(cfg)}


def confirmed_inputs(root: Path | str):
    with preview_source(root,False): base=active_base(root)
    folder=base/'processed'
    frame=pd.read_csv(folder/'market_regimes_daily.csv')
    metadata=json.loads((folder/'market_regime_methodology.json').read_text(encoding='utf-8'))
    return base,frame,RegimeConfig(**metadata['config'])


def explain_payload(root: Path | str, board='ALL', date=None) -> dict:
    if board not in ['HOSE','HNX','UPCOM','ALL']: raise ValueError('Unsupported board')
    base,frame,cfg=confirmed_inputs(root)
    scope=frame[frame.board.eq(board)]
    if date:
        pd.to_datetime(date,format='%Y-%m-%d',errors='raise')
        scope=scope[scope.tradingDate.eq(date)]
    if scope.empty: raise ValueError('No confirmed classification for this exact session')
    row=scope.sort_values('tradingDate').iloc[-1].to_dict()
    result=explain_regime(row,cfg)
    # A per-session chart window, including only history available through that session.
    selected=frame[frame.board.eq(board) & frame.tradingDate.le(result['tradingDate'])].sort_values('tradingDate').tail(30)
    result['chart']= [{ 'date':r.tradingDate,'benchmarkReturnPct':number(r.index_return_pct),'netBreadthPct':number(r.net_breadth_pct),
        'ewReturnPct':number(r.ew_return_pct),'liquidityRatio':number(r.liquidity_ratio_20),
        'tradingValueBillion':number(r.total_trading_value/1e9),'previousMa20Billion':number(r.liquidity_ma20_previous/1e9)} for r in selected.itertuples()]
    result['source']={'dataset':'CONFIRMED','release':str(base.relative_to(Path(root).resolve())),
        'file':str((base/'processed/market_regimes_daily.csv').relative_to(Path(root).resolve())),
        'regimeSha256':digest(base/'processed/market_regimes_daily.csv'),
        'availableDates':sorted(frame[frame.board.eq(board)].tradingDate.unique().tolist()),
        'configuration':'published market_regime_methodology.json'}
    return result
