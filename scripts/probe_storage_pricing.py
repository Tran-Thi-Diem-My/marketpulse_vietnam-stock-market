"""Read public AWS pricing only. No credentials/account/bucket operations."""
from datetime import datetime,timezone
import json
from pathlib import Path
import requests

OUT=Path(__file__).resolve().parents[1]/'report/eod_stageC_storage_20261125'
URL='https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/us-east-1/index.json'


if __name__=='__main__':
    response=requests.get(URL,timeout=(10,45));response.raise_for_status();data=response.json()
    selected=[]
    for sku,product in data['products'].items():
        attrs=product.get('attributes',{})
        if attrs.get('location')!='US East (N. Virginia)':continue
        family=product.get('productFamily')
        if not (family=='Storage' and attrs.get('volumeType')=='Standard' or
                family=='API Request' and attrs.get('group') in ('S3-API-Tier1','S3-API-Tier2')):continue
        for term in data['terms']['OnDemand'].get(sku,{}).values():
            for rate in term['priceDimensions'].values():
                selected.append({'sku':sku,'attributes':attrs,'description':rate['description'],
                    'unit':rate['unit'],'beginRange':rate['beginRange'],'endRange':rate['endRange'],
                    'pricePerUnit':rate['pricePerUnit']})
    report={'source':URL,'checked_at':datetime.now(timezone.utc).isoformat(),
        'publicationDate':data['publicationDate'],'version':data['version'],'rates':selected}
    (OUT/'provider_pricing_reference.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'rates':len(selected),'version':data['version'],'publicationDate':data['publicationDate']}))
