"""Bounded public-document evidence capture; never uses SSI account credentials."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.eod_sync.core import atomic_json

OUT = ROOT/'report/eod_quality_phase1b_20261125'
DEST = ROOT/'data/eod_sync/evidence/phase1b_20261125/official_sources'
SOURCES = {
    'ssi_catalog.html':'https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesByBoard',
    'ssi_summary.html':'https://developers.ssi.com.vn/en/docs/api-reference/data-securitiesSummary',
    'ssi_master.html':'https://developers.ssi.com.vn/en/docs/api-reference/data-masterData',
    'ssi_ohlc.html':'https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc',
    'AMY_first_trade.pdf':'https://amy.vn/pictures/files/investor/cong-bo-thong-tin/thang-11/cv-105-cong-bo-thong-tin-bat-thuong-niem-yet-va-ngay-giao-dich-dau-tien.pdf',
    'DRH_suspension.pdf':'https://staticfile.hsx.vn/Uploads/UploadDocuments/2502258/20261005%20-%20DRH%20-%20QD%20762%20chuyen%20CP%20tu%20HCGD%20sang%20DCGD.pdf',
    'ECI_security.html':'https://www.hnx.vn/vi-vn/cophieu-etfs/chi-tiet-chung-khoan-ny-eci.html',
    'ECI_restriction.pdf':'https://owa.hnx.vn/ftp/cims/2026/5_W4/000000016394675_639qd_0001.pdf',
    'GKM_restriction.pdf':'https://owa.hnx.vn/ftp/cims/2026/5_W5/000000016405590_660qd.pdf',
}


def fetch(item):
    name,url=item
    path=DEST/name
    result={'name':name,'url':url,'checked_at_utc':datetime.now(timezone.utc).isoformat(),
            'purpose':'Documentation/lifecycle evidence only; no prices substituted'}
    if path.exists():
        result['retrieval']='CACHED_IMMUTABLE'
    else:
        attempts=[]
        for _ in range(2):
            try:
                response=requests.get(url,timeout=(8,15),headers={'User-Agent':'MarketPulse-DataQuality-Audit/1.0'})
                attempts.append({'http_status':response.status_code})
                response.raise_for_status()
                if urlparse(response.url).hostname not in {urlparse(url).hostname,'www.hnx.vn','hnx.vn','amy.vn','www.amy.vn'}:
                    raise ValueError('Unexpected document redirect')
                if name.endswith('.pdf') and not response.content.startswith(b'%PDF'):
                    raise ValueError('Expected PDF but received another content type')
                with path.open('xb') as stream:
                    stream.write(response.content)
                result['retrieval']='DOWNLOADED'
                break
            except (requests.RequestException,ValueError) as exc:
                attempts.append({'error_type':type(exc).__name__})
        result['attempts']=attempts
    if path.exists():
        result.update(path=str(path.relative_to(ROOT)),bytes=path.stat().st_size,
                      sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    else:
        result['retrieval']='UNAVAILABLE_NOT_PROOF_OF_STATUS'
    return result


if __name__=='__main__':
    DEST.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(fetch,SOURCES.items()))
    atomic_json(OUT/'official_source_manifest.json',results)
    print(json.dumps({'documents':len(results),'captured':sum('path' in x for x in results),
                      'unavailable':[x['name'] for x in results if 'path' not in x]}))
