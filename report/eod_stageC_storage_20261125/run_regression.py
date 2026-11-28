"""Repeat the accepted A/B Python module set plus technical and storage coverage."""
import json
from pathlib import Path
import re
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
OUT=Path(__file__).resolve().parent
baseline=json.loads((ROOT/'report/eod_stageA_merge_20261125/verification.json').read_text(encoding='utf-8'))
modules=list(baseline['unified_tests']['python_modules'])
for name in ['tests.test_stock_technical','tests.test_eod_object_storage']:
    if name not in modules:modules.append(name)
loader=unittest.TestLoader()
suite=unittest.TestSuite(loader.loadTestsFromName(n) for n in modules)
def ids(suite):
    for t in suite:
        if isinstance(t,unittest.TestSuite):yield from ids(t)
        else:yield t.id()
all_ids=list(ids(suite))
old=(ROOT/'data/eod_sync/python_tests_final.log').read_text(encoding='utf-8-sig')
baseline_ids=set(re.findall(r'\((tests\.[\w.]+)\.(\w+)\)',old))
baseline_ids={a+'.'+b for a,b in baseline_ids}
with (OUT/'python_tests.txt').open('w',encoding='utf-8') as stream:
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
missing=sorted(baseline_ids-set(all_ids))
report={'status':'PASS' if result.wasSuccessful() and not missing else 'FAIL',
        'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
        'skipped':len(result.skipped),'modules':{n:sum(i.startswith(n+'.') for i in all_ids) for n in modules},
        'baseline_ids_checked':len(baseline_ids),'baseline_ids_missing':missing}
(OUT/'python_tests.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report),flush=True)
raise SystemExit(0 if report['status']=='PASS' else 1)
