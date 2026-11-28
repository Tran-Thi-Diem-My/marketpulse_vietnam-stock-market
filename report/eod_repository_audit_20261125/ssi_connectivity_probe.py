"""Standalone cloud connectivity probe; stdlib only, no project code or publishing."""
from datetime import datetime, timezone
import json
import os
import socket
import ssl
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


BASE = 'https://api.ssi.com.vn'
opener = build_opener(NoRedirect())
checks = []
token = None
last_call = 0.


def request(endpoint, params=None, auth=False):
    global last_call
    wait = 1.0-(time.monotonic()-last_call)
    if wait > 0:
        time.sleep(wait)
    headers = {'Accept':'application/json','User-Agent':'MarketPulse-SSI-Connectivity-Audit'}
    if auth:
        headers['Content-Type'] = 'application/json'
        data = json.dumps({'apiKey':os.environ['SSI_API_KEY'],'apiSecret':os.environ['SSI_API_SECRET']}).encode()
        req = Request(BASE+endpoint, data=data, headers=headers, method='POST')
    else:
        headers['Authorization'] = 'Bearer '+token
        req = Request(BASE+endpoint+'?'+urlencode(params or {}), headers=headers)
    began = time.monotonic()
    last_call = began
    try:
        with opener.open(req,timeout=25) as response:
            status = response.status
            value = json.loads(response.read(8*1024*1024))
            return status,value,round(time.monotonic()-began,4)
    except HTTPError as exc:
        return exc.code,None,round(time.monotonic()-began,4)


def records(value):
    if isinstance(value,list):
        return value
    data = value.get('data',[]) if isinstance(value,dict) else []
    if isinstance(data,dict):
        data=data.get('items',data.get('data',[]))
    return data if isinstance(data,list) else []


def main():
    global token
    date = os.getenv('SSI_AUDIT_DATE','2026-11-25')
    datetime.strptime(date,'%Y-%m-%d')
    credentials = bool(os.getenv('SSI_API_KEY') and os.getenv('SSI_API_SECRET'))
    checks.append({'check':'credentials_present','status':'PASS' if credentials else 'FAIL'})
    try:
        addresses=socket.getaddrinfo('api.ssi.com.vn',443,type=socket.SOCK_STREAM)
        checks.append({'check':'dns','status':'PASS','address_count':len(addresses)})
        with socket.create_connection(('api.ssi.com.vn',443),timeout=15) as connection:
            with ssl.create_default_context().wrap_socket(connection,server_hostname='api.ssi.com.vn') as tls:
                checks.append({'check':'tls','status':'PASS','version':tls.version()})
        if not credentials:
            return finish('DNS_TLS_CHECKED_AUTH_PENDING_SECRETS')
        status,payload,elapsed=request('/api/v3/auth/token',auth=True)
        token=payload.get('accessToken') if isinstance(payload,dict) else None
        authenticated=status==200 and isinstance(token,str) and bool(token)
        checks.append({'check':'authentication','status':'PASS' if authenticated else 'FAIL',
                       'http_status':status,'seconds':elapsed})
        if not authenticated:
            return finish('AUTHENTICATION_OR_ACCESS_DENIED')
        historical={'from':'2026/11/17','to':'2026/11/17','pageIndex':1,'pageSize':10}
        current={'from':date.replace('-','/'),'to':date.replace('-','/'),'pageIndex':1,'pageSize':10}
        queries=[('catalog_'+board,'/api/v3/data/securitiesByBoard',{'board':board},True)
                 for board in ('HOSE','HNX','UPCOM')]
        queries += [('masterdata_current','/api/v3/data/masterdata',current,False),
                    ('ohlcv_historical','/api/v3/data/ohlc',dict(historical,symbol='FPT',timeFrame='1d',
                        **{'from':'2026/11/17 00:00:00','to':'2026/11/17 23:59:59'}),True),
                    ('summary_historical','/api/v3/data/securitiesSummary',dict(historical,symbol='FPT'),True)]
        queries += [('index_'+code,'/api/v3/data/securitiesSummary',dict(historical,index=code),True)
                    for code in ('VNINDEX','HNXINDEX','UPCOMINDEX')]
        queries += [('ohlcv_current','/api/v3/data/ohlc',dict(current,symbol='FPT',timeFrame='1d',
                        **{'from':date.replace('-','/')+' 00:00:00','to':date.replace('-','/')+' 23:59:59'}),False),
                    ('summary_current','/api/v3/data/securitiesSummary',dict(current,symbol='FPT'),False)]
        for label,endpoint,params,require_data in queries:
            status,value,elapsed=request(endpoint,params)
            rows=records(value)
            checks.append({'check':label,'endpoint':endpoint,'http_status':status,'seconds':elapsed,
                           'rows':len(rows),'require_nonempty':require_data,
                           'dates':sorted({str(r.get('tradingDate','')) for r in rows if isinstance(r,dict)})[:10],
                           'status':'PASS' if status==200 and (rows or not require_data) else 'FAIL',
                           'data_availability':'OBSERVED' if rows else 'EMPTY_NOT_PROOF_OF_COMPLETENESS'})
        return finish('COMPLETE')
    except Exception as exc:
        checks.append({'check':'exception','status':'FAIL','type':type(exc).__name__})
        return finish('PROBE_FAILED')


def finish(reason):
    passed=all(row['status']=='PASS' for row in checks)
    result={'status':'PASS_CONNECTIVITY_ONLY' if passed else 'FAIL_OR_PARTIAL','reason':reason,
            'checked_at_utc':datetime.now(timezone.utc).isoformat(),'checks':checks,
            'runner_environment':os.getenv('RUNNER_ENVIRONMENT'),'runner_os':os.getenv('RUNNER_OS'),
            'github_run_id':os.getenv('GITHUB_RUN_ID'),'github_sha':os.getenv('GITHUB_SHA'),
            'github_event':os.getenv('GITHUB_EVENT_NAME'),
            'limitations':['Connectivity and sample data access only; no full-market EOD acceptance.',
                           'One runner IP at one time does not establish permission for all future dynamic runner IPs.',
                           'No application code checkout, data publication, trading API or websocket connection.']}
    safe=json.dumps(result,ensure_ascii=True,sort_keys=True)
    print('SSI_CONNECTIVITY_RESULT='+safe,flush=True)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as stream:
            stream.write('## SSI connectivity audit\n\n```json\n'+json.dumps(result,indent=2)+'\n```\n')
    return 0 if passed else 1


if __name__=='__main__':
    raise SystemExit(main())
