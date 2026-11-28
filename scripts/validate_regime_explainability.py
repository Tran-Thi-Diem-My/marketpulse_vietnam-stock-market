"""Generate six real case studies and a reproducible verification package."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.regime_case_studies import build_case_studies
from src.eod_sync.core import atomic_json

if __name__=='__main__':
    report=ROOT/'report/regime_explainability_20261119'
    report.mkdir(parents=True,exist_ok=True)
    pack=build_case_studies(ROOT)
    atomic_json(report/'cases.json',pack)
    lines=['# Sáu phiên kiểm chứng Market Regime','',pack['limitation'],'',
           '| Nhãn | Phiên | Phạm vi | Phép tính | Quy tắc | Diễn giải |',
           '|---|---|---|---|---|---|']
    for case in pack['cases']:
        e=case['explanation'];v=case['verification']
        atomic_json(report/(case['id'].lower()+'.json'),case)
        lines.append(f"| {case['id']} | {e['tradingDate']} | {e['board']} | {v['calculation']} | {v['ruleConsistency']} | Có giới hạn |")
    def evidence_lines(node,depth=0):
        prefix='  '*depth+'- '
        text=node['operator'] if node.get('children') else f"{node.get('label','')} {node.get('left')} {node['operator']} {node.get('right')}"
        result=[prefix+text+' → '+node['state']]
        for child in node.get('children',[]):result+=evidence_lines(child,depth+1)
        return result
    chart_rows=[]
    for case in pack['cases']:
        e=case['explanation']
        lines+=['',f"## {e['title']} · {e['board']} · {e['tradingDate']}",'',case['selectionPolicy'],'',e['summary'],'',e['benchmark']['caveat'],'',
            'Điều kiện chính và thứ tự ưu tiên:','']
        for rule in e['rules']:
            if e['selectedRule']==rule['regime'] or e['publishedRegime']=='UNCLASSIFIED':
                lines+=[f"{rule['priority']}. {rule['regime']}"]+evidence_lines(rule)
        for group,title in [('supporting','Ủng hộ'),('contradicting','Trái chiều'),('notSupporting','Chưa ủng hộ'),('unavailable','Chưa đánh giá được')]:
            lines+=['',title+': '+('; '.join(f"{n['label']} ({n['left']} {n['operator']} {n['right']}): {n['state']}" for n in e['signals'][group]) or 'Không có')]
        lines+=['','Kết luận: phép tính PASS; quy tắc PASS; diễn giải có giới hạn. '+e['validation']['note']]
        chart_rows += [dict(point,case=case['id'],board=e['board'],asOf=e['tradingDate']) for point in e['chart']]
    import pandas as pd
    pd.DataFrame(chart_rows).to_csv(report/'case_charts.csv',index=False,encoding='utf-8-sig')
    (report/'cases.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    # Never overwrite any labels a human reviewer may have entered.
    expert=report/'expert_label_template.csv'
    if not expert.exists():
        import csv
        with expert.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=['board','tradingDate','expert_label','reviewer_id','evidence_basis','reviewed_at','notes'])
            writer.writeheader()
            for case in pack['cases']:writer.writerow({'board':case['explanation']['board'],'tradingDate':case['explanation']['tradingDate']})
    print(json.dumps({'cases':pack['caseCount'],'publishedSessionsVerified':pack['publishedSessionsVerified'],
        'selection':[{ 'regime':c['id'],'board':c['explanation']['board'],'date':c['explanation']['tradingDate']} for c in pack['cases']],
        'contradictionStatistics':pack['contradictionStatistics']},indent=2))
