"""Deterministic real-session case studies with independent stock-panel arithmetic."""
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from src.regime_explainability import confirmed_inputs,explain_payload,explain_regime,number
from src.eod_sync.core import digest


def build_case_studies(root: Path | str) -> dict:
    root=Path(root).resolve()
    base,frame,cfg=confirmed_inputs(root)
    folder=base/'processed'
    panel=pd.read_csv(folder/'market_stock_daily.csv')
    indices=pd.read_csv(folder/'market_index_returns.csv')
    independent={}
    # Direct stock observations, independent of the indicator aggregation function.
    for board in ['HOSE','HNX','UPCOM','ALL']:
        scope=panel if board=='ALL' else panel[panel.board.eq(board)]
        advance=0.;recent=[]
        for day,group in scope.groupby('tradingDate',sort=True):
            raw=pd.to_numeric(group.return_pct,errors='coerce').to_numpy(dtype=float)
            valid=np.isfinite(raw);returns=raw[valid]
            up=int((returns>0).sum());down=int((returns<0).sum())
            breadth=(up-down)/len(returns)*100 if len(returns) else np.nan
            recent.append(breadth);advance+=up-down
            matched=pd.to_numeric(group.totalMatchValue,errors='coerce').to_numpy(dtype=float)
            up_value=matched[valid & (raw>0)].sum() if np.isfinite(matched[valid & (raw>0)]).all() else np.nan
            down_value=matched[valid & (raw<0)].sum() if np.isfinite(matched[valid & (raw<0)]).all() else np.nan
            independent[(board,day)]={'net_breadth_pct':breadth,'ew_return_pct':float(np.mean(returns)) if len(returns) else np.nan,
                'n_valid':len(returns),'coverage_pct':len(returns)/len(group)*100,
                'total_trading_value':float(matched.sum()) if np.isfinite(matched).all() else np.nan,
                'median_return_pct':float(np.median(returns)) if len(returns) else np.nan,'avg_absolute_return_pct':float(np.mean(abs(returns))) if len(returns) else np.nan,
                'return_dispersion_pct':float(np.std(returns,ddof=0)) if len(returns) else np.nan,
                'ad_ratio':up/down if down else np.inf if up else np.nan,'ad_line':advance,
                'net_breadth_ma5':float(np.mean(recent[-5:])) if len(recent)>=5 else np.nan,
                'up_down_value_ratio':up_value/down_value if down_value else np.inf if up_value else np.nan}
    order=['BROAD_RALLY','BROAD_SELL_OFF','NARROW_RALLY','CHOPPY','QUIET','UNCLASSIFIED']
    cases=[]
    for label in order:
        pool=frame[frame.regime.eq(label)].copy()
        if label=='QUIET':
            pool=pool[pool.board.eq('ALL') & pool.tradingDate.eq('2026-11-17')]
            policy='Phiên Quiet ALL 17/11/2026 đã được yêu cầu kiểm chứng, có tín hiệu hướng trái chiều.'
        else:
            pool=pool[pool.liquidity_ratio_20.notna() & pool.dispersion_q25.notna()]
            if label=='UNCLASSIFIED':pool=pool[pool.classification_reason.eq('NO_RULE_MATCH')]
            if label=='NARROW_RALLY' and pool.board.eq('ALL').any():pool=pool[pool.board.eq('ALL')]
            contrary=pool[pool.contradicting_signals.fillna('').ne('')]
            if label!='UNCLASSIFIED' and not contrary.empty:pool=contrary
            policy='Phiên sớm nhất theo ngày/sàn sau khởi tạo; ưu tiên giữ tín hiệu trái chiều nếu có. Narrow dùng ALL; UNCLASSIFIED chọn NO_RULE_MATCH đủ cửa sổ.'
        if pool.empty:raise ValueError('No confirmed case for '+label)
        row=pool.sort_values(['tradingDate','board']).iloc[0].to_dict()
        explanation=explain_payload(root,row['board'],row['tradingDate'])
        calculated=independent[(row['board'],row['tradingDate'])]
        math_checks={field:bool(np.isclose(value,row[field],equal_nan=True,rtol=1e-10,atol=1e-10)) for field,value in calculated.items()}
        source_index=indices[indices.board.eq('HOSE' if row['board']=='ALL' else row['board']) & indices.tradingDate.eq(row['tradingDate'])]
        math_checks['same_day_benchmark']=len(source_index)==1 and bool(np.isclose(float(source_index.iloc[0].index_return_pct),row['index_return_pct']))
        # Check quantiles and liquidity against preceding observations, excluding current day.
        past=frame[frame.board.eq(row['board']) & frame.tradingDate.lt(row['tradingDate'])].sort_values('tradingDate')
        independent_past=pd.DataFrame([independent[(row['board'],day)] for day in past.tradingDate])
        prior=independent_past.tail(cfg.history_window)
        eligible=prior[prior.coverage_pct.ge(cfg.min_coverage_pct) & prior.n_valid.ge(cfg.min_valid_stocks)]
        for field,threshold in [('net_breadth_pct','breadth'),('avg_absolute_return_pct','aar'),('return_dispersion_pct','dispersion')]:
            values=eligible[field].dropna().to_numpy()
            for q,suffix in [(cfg.low_quantile,'q25'),(cfg.high_quantile,'q75')]:
                expected=np.quantile(values,q) if len(values)>=cfg.min_history else np.nan
                math_checks[threshold+'_'+suffix]=bool(np.isclose(expected,row[threshold+'_'+suffix],equal_nan=True))
        ma=independent_past.total_trading_value.tail(20)
        expected=ma.mean() if len(ma)==20 and ma.notna().all() else np.nan
        math_checks['previous_ma20']=bool(np.isclose(expected,row['liquidity_ma20_previous'],equal_nan=True))
        math_checks['liquidity_ratio']=bool(np.isclose(calculated['total_trading_value']/expected if expected>0 else np.nan,row['liquidity_ratio_20'],equal_nan=True))
        math_checks['chart_same_session']=explanation['chart'][-1]['date']==row['tradingDate']
        math_checks['chart_no_future']=all(point['date']<=row['tradingDate'] for point in explanation['chart'])
        assert all(math_checks.values()),(label,math_checks)
        assert explanation['validation']['ruleConsistency']=='PASS'
        cases.append({'id':label,'selectionPolicy':policy,'explanation':explanation,'verification':{
            'calculation':'PASS','ruleConsistency':'PASS','financialInterpretation':'CONSISTENT_WITH_RULES_WITH_LIMITS',
            'independentEconomicValidation':'NOT_AVAILABLE','checks':math_checks}})
    # Full published-history replay, including support/contradiction evidence, not only favorable cases.
    checked=0;rows=[]
    for row in frame.to_dict('records'):
        explanation=explain_regime(row,cfg)
        assert explanation['validation']['ruleConsistency']=='PASS'
        checked+=1
    for label in order[:-1]:
        group=frame[frame.regime.eq(label)]
        count=int(group.contradicting_signals.fillna('').ne('').sum())
        rows.append({'regime':label,'total':len(group),'withContradictions':count,'sharePct':count/len(group)*100 if len(group) else None})
    return {'source':{'dataset':'CONFIRMED','release':str(base.relative_to(root)),
        'confirmedThrough':frame.tradingDate.max(),'regimeSha256':digest(folder/'market_regimes_daily.csv'),
        'panelSha256':digest(folder/'market_stock_daily.csv'),'config':explanation['config']},
        'generatedAt':datetime.now(timezone.utc).isoformat(),'caseCount':len(cases),'publishedSessionsVerified':checked,
        'cases':cases,'contradictionStatistics':rows,
        'limitation':'Kiểm chứng phép tính và tính nhất quán quy tắc trên cùng nguồn SSI; chưa có nhãn chuyên gia độc lập, không xác nhận trạng thái kinh tế hay năng lực dự báo.'}
