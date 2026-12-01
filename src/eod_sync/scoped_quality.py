"""Evidence-based research quality layer; no change to financial engine denominators."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.eod_sync.core import KEYS, atomic_json, digest, invalid_ohlcv, posix_relpath, resolve_manifest_path

POLICY_VERSION='EOD_QUALITY_1C_V1'
STATUSES={'VALID','VERIFIED_NO_TRADE','INELIGIBLE','EMPTY_UNRESOLVED','MISSING_DATA',
          'INVALID_DATA','UNPAIRED_OR_CONFLICTING'}
RETURN_INDICATORS=('net_breadth_pct','median_return_pct','ew_return_pct','ad_ratio',
                   'avg_absolute_return_pct','return_dispersion_pct')
INDICATORS=RETURN_INDICATORS+('up_down_value_ratio','net_breadth_ma5','ad_line','market_regime')


def conditional_ad_ratio_bounds(advancers,decliners,unresolved):
    if min(advancers,decliners,unresolved)<0:raise ValueError('Negative direction count')
    denominator=decliners+unresolved
    return {'lower_bound':advancers/denominator if denominator else None,
        'upper_bound':(advancers+unresolved)/decliners if decliners else None,
        'upper_status':'FINITE' if decliners else 'UNBOUNDED_OR_UNDEFINED_ZERO_DECLINERS',
        'assumptions':'Every unresolved eligible with finite return; unknown directions only, never actual input data'}


def dependency_map():
    result={}
    for name in INDICATORS:
        result[name]={'required_fields':['return_pct','direction'],
            'optional_fields':['close (diagnostic only)'],
            'valid_observation_criteria':'Finite official-method return and direction; no unresolved invalid stock-day exemption',
            'denominator_definition':'Finite return observations in existing indicator engine; sidecar expected/eligible denominators stay separate',
            'historical_dependency':'Current session',
            'missingness_impact':'Observed subset can bias signs, distribution and ratio; no return imputation',
            'quarantine_impact':'Whole-day quarantine removes observation from analytical copy, never from expected ledger',
            'publication_eligibility':'VERIFIED only after complete evidence and scoped readiness; otherwise observed single-day results may be PROVISIONAL'}
    result['ad_ratio']['denominator_definition']='Decliners D; A/D undefined for D=0, not coerced to zero'
    result['net_breadth_pct']['denominator_definition']='A+D+unchanged with finite return, not catalog size'
    result['up_down_value_ratio'].update(required_fields=['return_pct','direction','totalMatchValue'],
        denominator_definition='Down matched value, finite and positive; all observed return-value pairs complete',
        valid_observation_criteria='Valid return AND finite nonnegative matched value in documented Summary basis')
    result['net_breadth_ma5']['historical_dependency']='Current plus four preceding expected sessions; no compression of missing sessions'
    result['ad_line'].update(historical_dependency='Entire chain from declared origin, all prior net advances',
        publication_eligibility='BLOCKED until cumulative origin and every dependency session verified')
    result['market_regime'].update(required_fields=list(RETURN_INDICATORS)+['up_value','down_value',
        'net_breadth_ma5','ad_line','index_return_pct','liquidity_ma20_previous',
        'breadth_q25','breadth_q75','dispersion_q25','dispersion_q75','aar_q25','aar_q75'],
        historical_dependency='MA5, whole A/D origin, previous 20-session liquidity MA, lagged configured quantile window and minimum count; actual expected calendar',
        denominator_definition='No new denominator; inherited feature quality plus benchmark scope',
        publication_eligibility='No official label unless required features, three-board ALL readiness, benchmark and historical dependencies verified')
    return result


def _time(value):
    stamp=pd.Timestamp(value)
    if stamp.tzinfo is None:
        raise ValueError('Evidence observed_at/as_of must include timezone')
    return stamp.tz_convert('UTC')


def evidence_valid(event,root,as_of):
    """Verify immutable reference, time identity and review; no HTTP-200 inference."""
    if not event.get('verified') or not event.get('interval_complete'):
        return False
    if _time(event['observed_at'])>_time(as_of):
        return False
    try:
        path=resolve_manifest_path(root,event['evidence_reference'],root)
    except ValueError:
        return False
    if not path.is_file():
        return False
    return digest(path)==event.get('sha256')


def covers_entire_day(event,day):
    start=pd.Timestamp(day+'T00:00:00+07:00')
    finish=start+pd.Timedelta(days=1)
    begin=event['effective_from'];end=event['effective_to']
    left=pd.Timestamp(begin+'T00:00:00+07:00') if len(begin)==10 else _time(begin)
    right=pd.Timestamp(end+'T00:00:00+07:00')+pd.Timedelta(days=1) if len(end)==10 else _time(end)
    return left<=start and right>=finish


def resolve_stock_day(identity,raw_status,events,root,as_of,raw_reference,raw_sha256=''):
    key=(identity['board'],identity['symbol'],identity['trading_date'])
    verified=[]
    for event in events:
        if (event['board'],event['symbol'])!=key[:2] or not evidence_valid(event,root,as_of):
            continue
        if covers_entire_day(event,key[2]):
            verified.append(event)
    ids=[e['event_id'] for e in verified]
    if len(ids)!=len(set(ids)):
        raise ValueError('Duplicate evidence event identity')
    superseded={e['supersedes'] for e in verified if e.get('supersedes')}
    if any(e.get('supersedes')==e['event_id'] for e in verified):
        raise ValueError('Self supersession')
    live=[e for e in verified if e['event_id'] not in superseded]
    if verified and not live:
        raise ValueError('Cyclic evidence supersession')
    kinds={e['kind'] for e in live}
    eligibility='UNKNOWN'
    status='EMPTY_UNRESOLVED';reason='INSUFFICIENT_DAY_SPECIFIC_EVIDENCE'
    if 'ELIGIBLE' in kinds:eligibility='ELIGIBLE'
    if 'INELIGIBLE' in kinds:
        eligibility='INELIGIBLE';status='INELIGIBLE';reason='VERIFIED_LIFECYCLE_INTERVAL'
    zero=[e for e in live if e['kind']=='NO_TRADE' and e.get('finality_verified') and
          e.get('activity_scope')=='MATCHED' and e.get('matched_quantity')==0 and e.get('matched_value')==0]
    if raw_status=='VALID':status='VALID';reason='EXISTING_NATIVE_PAIR_GATE'
    elif raw_status in ('INVALID_OHLCV','INVALID_SUMMARY','INVALID_SCHEMA','CLOSE_MISMATCH','VOLUME_MISMATCH'):
        status='INVALID_DATA';reason=raw_status
    elif raw_status=='UNPAIRED_OR_CONFLICTING':status=raw_status;reason='RAW_PAIR_ABSENT_OR_CONFLICT'
    elif raw_status=='REQUEST_FAILED':reason='REQUEST_FAILED_NOT_PROOF_OF_EXPECTED_TRADING'
    if zero and eligibility=='ELIGIBLE' and raw_status in ('EMPTY_UNRESOLVED','EXPLICIT_NO_TRADE'):
        status='VERIFIED_NO_TRADE';reason='VERIFIED_ZERO_MATCHED_ACTIVITY_NO_RETURN_CREATED'
    elif raw_status=='EXPLICIT_NO_TRADE' and not zero:
        # Preserve legacy sentinel as evidence; do not redefine no-trade financial semantics.
        status='VERIFIED_NO_TRADE';reason='LEGACY_EXPLICIT_NO_TRADE_SENTINEL_EXISTING_GATE'
    if 'EXPECTED_TRADE' in kinds and status=='EMPTY_UNRESOLVED':
        status='MISSING_DATA';reason='EXPECTED_ACTIVITY_EVIDENCE_BUT_SOURCE_ABSENT'
    if (('INELIGIBLE' in kinds and ('ELIGIBLE' in kinds or raw_status=='VALID')) or
        (zero and raw_status=='VALID')):
        status='UNPAIRED_OR_CONFLICTING';eligibility='CONFLICT';reason='SOURCE_LIFECYCLE_OR_ACTIVITY_CONTRADICTION'
    return dict(identity,availability_status=status,eligibility_status=eligibility,
        raw_status=raw_status,evidence_source='VERIFIED_EVENT' if live else 'NATIVE_PAIR_CHECKPOINT',
        evidence_reference='|'.join(e['evidence_reference'] for e in live) or raw_reference,
        evidence_sha256='|'.join(e['sha256'] for e in live) or raw_sha256,
        effective_at=key[2]+'T00:00:00+07:00',observed_at=as_of,
        reason_code=reason,policy_version=POLICY_VERSION,
        event_ids='|'.join(e['event_id'] for e in live),supersession='|'.join(sorted(superseded)))


def registry_event(identity,scope,fields,values,evidence_reference,evidence_sha256,rule,observed_at,allowed=(),price_basis='UNKNOWN'):
    payload={'board':identity['board'],'symbol':identity['symbol'],'trading_date':identity['trading_date'],
        'quarantine_scope':scope,'affected_fields':sorted(fields),'original_values':values,
        'evidence_reference':evidence_reference,'source_sha256':evidence_sha256,'violated_rule':rule,
        'allowed_indicator_usage':list(allowed),'prohibited_indicator_usage':
            [i for i in INDICATORS if i not in allowed]+['OHLC_CANDLE'],
        'policy_version':POLICY_VERSION,'approval_status':'RESEARCH_APPROVED',
        'resolution_status':'OPEN','detected_at':observed_at,'last_verified_at':observed_at,
        'reason_code':'SOURCE_VALIDATION_FAILURE','scope_of_impact':'Stock-day, board+ALL, downstream historical dependencies',
        'supersedes':None,'price_basis':price_basis}
    payload['quarantine_id']=hashlib.sha256(json.dumps(payload,sort_keys=True,default=str).encode()).hexdigest()[:24]
    return payload


def active_registry(events):
    ids=[e['quarantine_id'] for e in events]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate quarantine event')
    superseded={e['supersedes'] for e in events if e.get('supersedes')}
    if not superseded.issubset(set(ids)):raise ValueError('Unknown superseded quarantine event')
    parents={e['quarantine_id']:e.get('supersedes') for e in events}
    for identity in parents:
        visited=set();current=identity
        while current:
            if current in visited:raise ValueError('Cyclic quarantine registry')
            visited.add(current);current=parents.get(current)
    live=[e for e in events if e['quarantine_id'] not in superseded]
    if events and not live:raise ValueError('Cyclic quarantine registry')
    return [e for e in live if e['resolution_status']=='OPEN']


def verify_candidate_manifest(folder):
    folder=Path(folder).resolve()
    record=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    if not record.get('output_sha256'):raise ValueError('Candidate has no output integrity manifest')
    for name,sha in record['output_sha256'].items():
        path=resolve_manifest_path(folder,name,folder)
        if not path.is_file() or digest(path)!=sha:
            raise ValueError('Candidate output integrity failure')
    return True


def apply_quarantine(frame,events,context='RESEARCH'):
    if context not in ('RESEARCH','APPROVED_HISTORICAL_REMEDIATION'):raise PermissionError('Production quarantine is not authorized')
    result=frame.copy()
    for event in active_registry(events):
        if event['approval_status'] not in ('RESEARCH_APPROVED','USER_APPROVED'):raise PermissionError('Unapproved quarantine')
        mask=(result.board.eq(event['board'])&result.symbol.eq(event['symbol'])&
              result.tradingDate.astype(str).str[:10].eq(event['trading_date']))
        if event['quarantine_scope']=='STOCK_DAY':result=result.loc[~mask].copy()
        elif event['quarantine_scope']=='FIELDS':
            for field in event['affected_fields']:
                if field in result:result.loc[mask,field]=np.nan
        else:raise ValueError('Unknown quarantine scope')
    return result


def restore_quarantine(event,correction,root,as_of):
    if correction.get('kind')!='OFFICIAL_CORRECTION' or not evidence_valid(correction,root,as_of):
        raise ValueError('Unverified correction')
    if (correction.get('source_authority')!='SSI_OFFICIAL' or event.get('price_basis')=='UNKNOWN' or
        correction.get('price_basis')!=event.get('price_basis')):
        raise ValueError('Correction authority or price basis not verified')
    if (correction['board'],correction['symbol'],correction['effective_from'][:10])!=(event['board'],event['symbol'],event['trading_date']):
        raise ValueError('Correction identity mismatch')
    from src.eod_sync.pipeline import validate_pair
    content=json.loads((Path(root)/correction['evidence_reference']).read_text(encoding='utf-8'))
    if validate_pair(content['ohlcv'],content['summary'])!='VALID':raise ValueError('Correction pair invalid')
    if any(r.get('symbol')!=event['symbol'] or str(r.get('tradingDate','')).replace('/','-')[:10]!=event['trading_date'] for kind in ('ohlcv','summary') for r in content[kind]):
        raise ValueError('Correction payload identity mismatch')
    result=deepcopy(event);result.update(resolution_status='RESOLVED_OFFICIAL_SOURCE_CORRECTION',
        supersedes=event['quarantine_id'],last_verified_at=as_of,evidence_reference=correction['evidence_reference'],
        source_sha256=correction['sha256'])
    result['quarantine_id']=hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest()[:24]
    return result


def coverage_sidecar(ledger,panel,events=(),provenance='',listed_verified=False):
    """Expected remains pinned, including quarantined days. Unknown eligible stays null."""
    keys=['board','symbol','tradingDate']
    if ledger.duplicated(keys).any() or panel.duplicated(keys).any():raise ValueError('Duplicate sidecar identity')
    data=ledger.drop(columns=['return_pct','totalMatchValue'],errors='ignore').merge(
        panel[keys+['return_pct','totalMatchValue']],on=keys,how='left',validate='one_to_one')
    quarantine_keys={(e['board'],e['symbol'],e['trading_date']) for e in active_registry(events)}
    whole_keys={(e['board'],e['symbol'],e['trading_date']) for e in active_registry(events) if e['quarantine_scope']=='STOCK_DAY'}
    data['quarantined']=[k in quarantine_keys for k in data[keys].itertuples(index=False,name=None)]
    data['whole_quarantined']=[k in whole_keys for k in data[keys].itertuples(index=False,name=None)]
    valid=data.availability_status.eq('VALID') & ~data.quarantined
    data['return_ok']=valid & np.isfinite(pd.to_numeric(data.return_pct,errors='coerce'))
    data['value_ok']=data.return_ok & np.isfinite(pd.to_numeric(data.totalMatchValue,errors='coerce')) & data.totalMatchValue.ge(0)
    rows=[]
    for day,dated in data.groupby('tradingDate',sort=True):
        groups=list(dated.groupby('board'))+[('ALL',dated)]
        for board,g in groups:
            expected=len(g);unknown=int(g.eligibility_status.isin(['UNKNOWN','CONFLICT']).sum())
            eligible=int(g.eligibility_status.eq('ELIGIBLE').sum()) if unknown==0 else None
            unresolved=int(g.availability_status.isin(['EMPTY_UNRESOLVED','MISSING_DATA','UNPAIRED_OR_CONFLICTING']).sum())
            invalid=int(g.availability_status.eq('INVALID_DATA').sum())
            count=int(g.availability_status.eq('VALID').sum())
            for indicator in INDICATORS:
                indicator_count=int((g.value_ok if indicator in ('up_down_value_ratio','market_regime') else g.return_ok).sum())
                rows.append({'board':board,'tradingDate':day,'indicator':indicator,'expected_count':expected,
                    'listed_count':expected if listed_verified else None,'eligible_count':eligible,
                    'eligibility_unknown_count':unknown,'valid_count':count,
                    'observed_count':int(g.return_pct.notna().sum()),
                    'verified_no_trade_count':int(g.availability_status.eq('VERIFIED_NO_TRADE').sum()),
                    'ineligible_count':int(g.availability_status.eq('INELIGIBLE').sum()),
                    'unresolved_count':unresolved,'invalid_count':invalid,'excluded_count':int(g.quarantined.sum()),
                    'quarantined_count':int(g.quarantined.sum()),'indicator_valid_count':indicator_count,
                    'whole_stock_day_quarantined_count':int(g.whole_quarantined.sum()),
                    'observed_coverage':count/expected if expected else None,
                    'indicator_specific_coverage':indicator_count/expected if expected else None,
                    'eligible_coverage':indicator_count/eligible if eligible else None,
                    'eligibility_resolution_rate':(expected-unknown)/expected if expected and listed_verified else None,
                    'coverage_denominator_type':'PIT_LISTED_CONFIRMED' if listed_verified else 'EXPECTED_MASTERDATA_STOCK_CANDIDATES_NOT_ELIGIBLE_UNIVERSE',
                    'coverage_status':'COMPLETE' if unresolved==0 and invalid==0 and unknown==0 else 'INCOMPLETE_OR_UNKNOWN',
                    'trading_value_coverage':None,'trading_value_denominator_type':'UNKNOWN_NO_INDEPENDENT_COMPATIBLE_BENCHMARK',
                    'evidence_reference':provenance,'policy_version':POLICY_VERSION})
    return pd.DataFrame(rows)


def scoped_gates(sidecar,daily,regimes,raw_integrity=True,expected_sessions=None,min_history=20,allow_approved_quarantine=False):
    """Conservative experimental gates; no coverage threshold fitted to this candidate."""
    values={(str(r.board),str(r.tradingDate)[:10]):r._asdict() for r in daily.itertuples(index=False)}
    features={(str(r.board),str(r.tradingDate)[:10]):r._asdict() for r in regimes.itertuples(index=False)}
    rows=[]
    for board,group in sidecar.groupby('board'):
        sessions=sorted(set(group.tradingDate.unique())|set((expected_sessions or {}).get(board,[])));complete=[]
        for day in sessions:
            scope=group[group.tradingDate.eq(day)]
            if not len(scope):
                complete.append(False)
                continue
            r0=scope.iloc[0]
            if allow_approved_quarantine:
                day_ok=bool(r0.unresolved_count==0 and r0.eligibility_unknown_count==0 and r0.invalid_count<=r0.whole_stock_day_quarantined_count)
            else:
                day_ok=bool(r0.coverage_status=='COMPLETE' and r0.quarantined_count==0)
            complete.append(day_ok)
        for i,day in enumerate(sessions):
            if not len(group[group.tradingDate.eq(day)]):
                for indicator in INDICATORS:
                    rows.append({'board':board,'tradingDate':str(day)[:10],'indicator':indicator,
                        'publication_status':'BLOCKED','result_status':'BLOCKED','raw_integrity_gate':'PASS' if raw_integrity else 'FAIL',
                        'stock_day_field_gate':'BLOCKED','board_session_gate':'MISSING_EXPECTED_SESSION',
                        'historical_dependency_gate':'BLOCKED','reason_code':'MISSING_EXPECTED_SESSION',
                        'official_regime_label':None,'policy_version':POLICY_VERSION,'production_publication_enabled':False})
                continue
            for row in group[group.tradingDate.eq(day)].itertuples(index=False):
                key=(board,str(day)[:10]);point=values.get(key,{})
                indicator=row.indicator;history_ok=True;reason='OBSERVED_SUBSET_ONLY'
                if indicator=='net_breadth_ma5':history_ok=i>=4 and all(complete[i-4:i+1])
                if indicator=='ad_line':history_ok=all(complete[:i+1])
                if indicator=='market_regime':
                    f=features.get(key,{})
                    required=['index_return_pct','liquidity_ma20_previous','net_breadth_ma5','ad_line',
                              'breadth_q25','breadth_q75','dispersion_q25','dispersion_q75','aar_q25','aar_q75']
                    expected_index={'HOSE':'VNINDEX','HNX':'HNXINDEX','UPCOM':'UPCOMINDEX','ALL':'VNINDEX'}[board]
                    counts_ok=all(pd.notna(f.get(n)) and float(f[n])>=min_history for n in
                        ['breadth_history_count','dispersion_history_count','aar_history_count'])
                    history_ok=(i>=20 and all(complete[:i+1]) and counts_ok and
                        f.get('index_symbol')==expected_index and
                        all(pd.notna(f.get(n)) and np.isfinite(float(f[n])) for n in required))
                    value_ready=history_ok and f.get('quality_pass') in (True,'True')
                else:
                    value=point.get(indicator)
                    value_ready=pd.notna(value) and np.isfinite(float(value)) if value is not None else False
                status='VERIFIED' if complete[i] and history_ok and value_ready else 'PROVISIONAL'
                if (not raw_integrity or not value_ready or not history_ok or row.indicator_valid_count<2 or
                    (row.invalid_count>row.whole_stock_day_quarantined_count)):
                    status='BLOCKED'
                    reason='RAW_INTEGRITY' if not raw_integrity else 'INVALID_FIELDS_OR_HISTORICAL_DEPENDENCY_OR_VALUE_UNAVAILABLE'
                elif status=='VERIFIED':reason='COMPLETE_EVIDENCE_AND_DEPENDENCIES'
                if indicator=='market_regime' and status!='VERIFIED':status='BLOCKED'
                rows.append({'board':board,'tradingDate':str(day)[:10],'indicator':indicator,
                    'publication_status':status,'result_status':'INDETERMINATE' if indicator=='market_regime' and status!='VERIFIED' else status,
                    'raw_integrity_gate':'PASS' if raw_integrity else 'FAIL',
                    'stock_day_field_gate':'PASS' if row.invalid_count<=row.whole_stock_day_quarantined_count else 'BLOCKED',
                    'board_session_gate':'PASS' if complete[i] else 'INCOMPLETE',
                    'historical_dependency_gate':'PASS' if history_ok else 'BLOCKED',
                    'reason_code':reason,'official_regime_label':features.get(key,{}).get('regime') if indicator=='market_regime' and status=='VERIFIED' else None,
                    'policy_version':POLICY_VERSION,'production_publication_enabled':False})
    result=pd.DataFrame(rows)
    # ALL may never inherit readiness solely from a good board.
    for (day,indicator),group in result.groupby(['tradingDate','indicator']):
        actual=group[group.board.ne('ALL')]
        if len(actual)!=3 or not actual.publication_status.eq('VERIFIED').all():
            mask=result.board.eq('ALL') & result.tradingDate.eq(day) & result.indicator.eq(indicator)
            if len(actual)==3:mask &= result.publication_status.eq('VERIFIED')
            result.loc[mask,'publication_status']='BLOCKED';result.loc[mask,'result_status']='BLOCKED'
            result.loc[mask,'official_regime_label']=None;result.loc[mask,'reason_code']='ALL_REQUIRES_THREE_BOARD_READINESS'
    return result


def stage_analytics_layers(root,candidate,gate,daily,coverage):
    """Research-only independent manifests; existing verified active is never touched."""
    root=Path(root).resolve()
    if 'research' not in root.parts:raise PermissionError('Layer staging must stay in research environment')
    root.mkdir(parents=True,exist_ok=False)
    manifests={}
    for layer,status in [('verified','VERIFIED'),('provisional','PROVISIONAL')]:
        folder=root/layer;folder.mkdir()
        allowed=gate[gate.publication_status.eq(status)].copy()
        allowed.to_csv(folder/'scope_readiness.csv',index=False,encoding='utf-8-sig')
        coverage.merge(allowed[['board','tradingDate','indicator']],on=['board','tradingDate','indicator'],
            validate='one_to_one').to_csv(folder/'coverage_sidecar.csv',index=False,encoding='utf-8-sig')
        source=daily.copy();source.tradingDate=source.tradingDate.astype(str).str[:10]
        long=source.melt(id_vars=['board','tradingDate'],var_name='indicator',value_name='observed_value')
        long=long.merge(allowed[['board','tradingDate','indicator']],on=['board','tradingDate','indicator'],validate='many_to_one')
        long['publication_status']=status;long['source_candidate']=str(candidate)
        long.to_csv(folder/'analytics.csv',index=False,encoding='utf-8-sig')
        metadata={'layer':layer,'environment':'RESEARCH_ONLY','production_enabled':False,
            'source_candidate':str(candidate),'policy_version':POLICY_VERSION,
            'rows':len(long),'scope_rows':len(allowed),'may_seed_verified_history':layer=='verified',
            'output_sha256':{p.name:digest(p) for p in folder.glob('*.csv')}}
        atomic_json(folder/'manifest.json',metadata)
        atomic_json(folder/'active_manifest.json',{'research_manifest':'manifest.json','sha256':digest(folder/'manifest.json')})
        manifests[layer]=metadata
    return manifests


def load_approved_remediation_policy(root: Path | str) -> dict | None:
    """Load optional user-approved production remediation policy from configs/approved_remediation_policy.json."""
    path = Path(root).resolve() / 'configs/approved_remediation_policy.json'
    if not path.is_file():
        return None
    try:
        policy = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None
    if not isinstance(policy, dict) or policy.get('enabled') is not True:
        return None
    return policy


def matching_lifecycle_rule(policy: dict | None, board: str, symbol: str, day: str) -> dict | None:
    if not policy:
        return None
    for rule in policy.get('verified_exchange_lifecycle_rules', []):
        if (
            rule.get('board') == board
            and rule.get('symbol') == symbol
            and str(rule.get('effective_from', ''))[:10] <= day <= str(rule.get('effective_to', '9999-12-31'))[:10]
        ):
            return rule
    return None


def approved_quarantine_key_set(policy: dict | None) -> set[tuple[str, str, str]]:
    if not policy:
        return set()
    return {
        (str(ev['board']), str(ev['symbol']), str(ev['trading_date'])[:10])
        for ev in policy.get('approved_quarantine_events', [])
        if ev.get('approval_status') == 'USER_APPROVED'
        and ev.get('resolution_status', 'OPEN') == 'OPEN'
        and ev.get('quarantine_scope') == 'STOCK_DAY'
    }


def load_verified_events(root: Path, run: Path | None = None) -> list[dict]:
    """Load optional verified lifecycle/no-trade evidence events if present."""
    events: list[dict] = []
    candidates = []
    if run is not None:
        candidates.append(Path(run) / 'verified_events.json')
    candidates.append(Path(root) / 'data/eod_sync/evidence/verified_events.json')
    for path in candidates:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(loaded, list):
                events.extend(loaded)
            elif isinstance(loaded, dict) and isinstance(loaded.get('events'), list):
                events.extend(loaded['events'])
    return events


def classify_audit_frame(
    root: Path,
    run: Path,
    audit: pd.DataFrame,
    as_of: str | None = None,
    events: list[dict] | None = None,
) -> pd.DataFrame:
    """Run Availability Classification (TASK-A02) over a stock_day_audit DataFrame."""
    root = Path(root).resolve()
    run = Path(run).resolve()
    as_of_ts = as_of or datetime.now(timezone.utc).isoformat()
    ev_list = load_verified_events(root, run) if events is None else events
    raw_manifest_path = run / 'raw_manifest.json'
    raw_ref = posix_relpath(raw_manifest_path, root) if raw_manifest_path.is_file() and raw_manifest_path.is_relative_to(root) else 'raw_manifest.json'
    raw_sha = digest(raw_manifest_path) if raw_manifest_path.is_file() else ''
    rows = []
    for row in audit.itertuples(index=False):
        day = str(row.tradingDate)[:10]
        identity = {'board': str(row.board), 'symbol': str(row.symbol), 'trading_date': day}
        rows.append(resolve_stock_day(identity, str(row.result), ev_list, root, as_of_ts, raw_ref, raw_sha))
    return pd.DataFrame(rows).rename(columns={'trading_date': 'tradingDate'})


def build_pipeline_quality_artifacts(
    root: Path,
    run: Path,
    candidate: Path,
    audit: pd.DataFrame,
    ohlcv: pd.DataFrame,
    summary: pd.DataFrame,
    master: pd.DataFrame,
    indices: pd.DataFrame,
    daily: pd.DataFrame,
    regimes: pd.DataFrame,
    raw_integrity: bool = True,
    as_of: str | None = None,
    remediation_policy: dict | None = None,
    quarantined_rows: pd.DataFrame | None = None,
) -> dict:
    """Generate Availability Classification, Coverage Sidecar, Quarantine Registry, and Scoped Quality Gate artifacts."""
    from src.eod_sync.quality_audit import verified_historical_pairs

    root = Path(root).resolve()
    run = Path(run).resolve()
    candidate = Path(candidate).resolve()
    as_of_ts = as_of or datetime.now(timezone.utc).isoformat()
    ev_list = load_verified_events(root, run)
    policy = load_approved_remediation_policy(root) if remediation_policy is None else remediation_policy
    dual_no_trade_enabled = bool(
        policy and policy.get('dual_endpoint_no_trade_verification', {}).get('enabled') is True
    )
    approved_q_keys = approved_quarantine_key_set(policy)

    raw_manifest_path = run / 'raw_manifest.json'
    raw_ref = posix_relpath(raw_manifest_path, root) if raw_manifest_path.is_file() and raw_manifest_path.is_relative_to(root) else 'raw_manifest.json'
    raw_sha = digest(raw_manifest_path) if raw_manifest_path.is_file() else ''

    # 1. Build expected stock-days across retained history + target run
    catalog_symbols: set[str] = set()
    if (run / 'raw/catalog.csv').is_file():
        cat_df = pd.read_csv(run / 'raw/catalog.csv', dtype=str)
        catalog_symbols |= set(cat_df.loc[cat_df.stockType.eq('Stock'), 'symbol'])
    if (candidate / 'processed/stock_universe.csv').is_file():
        uni_df = pd.read_csv(candidate / 'processed/stock_universe.csv', dtype=str)
        catalog_symbols |= set(uni_df['symbol'])

    o_norm = ohlcv.assign(tradingDate=ohlcv.tradingDate.dt.strftime('%Y-%m-%d'))
    s_norm = summary.assign(tradingDate=summary.tradingDate.dt.strftime('%Y-%m-%d'))
    m_norm = master[master.board.isin(['HOSE', 'HNX', 'UPCOM'])].assign(tradingDate=master.tradingDate.dt.strftime('%Y-%m-%d'))
    if catalog_symbols:
        m_stocks = m_norm[m_norm.symbol.isin(catalog_symbols)][KEYS].drop_duplicates()
    else:
        m_stocks = m_norm[KEYS].drop_duplicates()

    audit_norm = audit.copy()
    audit_norm['tradingDate'] = audit_norm['tradingDate'].astype(str).str.slice(0, 10)

    expected = pd.concat([m_stocks, o_norm[KEYS], audit_norm[KEYS]], ignore_index=True).drop_duplicates().sort_values(KEYS).reset_index(drop=True)
    expected = expected.merge(o_norm[KEYS].drop_duplicates().assign(has_ohlcv=True), on=KEYS, how='left', validate='one_to_one')
    expected = expected.merge(s_norm[KEYS].drop_duplicates().assign(has_summary=True), on=KEYS, how='left', validate='one_to_one')
    valid_pairs = verified_historical_pairs(o_norm, s_norm)
    expected = expected.merge(valid_pairs.assign(pair_valid=True), on=KEYS, how='left', validate='one_to_one')
    expected['raw_status'] = 'EMPTY_UNRESOLVED'
    has_o = expected.has_ohlcv.eq(True)
    has_s = expected.has_summary.eq(True)
    expected.loc[has_o ^ has_s, 'raw_status'] = 'UNPAIRED_OR_CONFLICTING'
    expected.loc[has_o & has_s, 'raw_status'] = 'INVALID_OHLCV'
    expected.loc[expected.pair_valid.eq(True), 'raw_status'] = 'VALID'
    expected = expected.merge(audit_norm[KEYS + ['result']].drop_duplicates(KEYS), on=KEYS, how='left', validate='one_to_one')
    expected['raw_status'] = expected['result'].combine_first(expected['raw_status'])

    # Fast deterministic resolution: invoke resolve_stock_day per row when verified events exist for (board, symbol),
    # otherwise map directly using resolve_stock_day on each unique raw_status template.
    event_keys = {(e.get('board'), e.get('symbol')) for e in ev_list}
    templates = {
        st: resolve_stock_day({'board': 'HOSE', 'symbol': '__TPL__', 'trading_date': '2026-01-05'}, st, [], root, as_of_ts, raw_ref, raw_sha)
        for st in expected['raw_status'].unique()
    }
    res_rows = []
    for r in expected.itertuples(index=False):
        if (r.board, r.symbol) in event_keys:
            rec = resolve_stock_day(
                {'board': r.board, 'symbol': r.symbol, 'trading_date': r.tradingDate},
                r.raw_status,
                ev_list,
                root,
                as_of_ts,
                raw_ref,
                raw_sha,
            )
            rec['tradingDate'] = rec.pop('trading_date')
            res_rows.append(rec)
        else:
            tpl = templates[r.raw_status]
            res_rows.append({
                'board': r.board,
                'symbol': r.symbol,
                'tradingDate': r.tradingDate,
                'availability_status': tpl['availability_status'],
                'eligibility_status': tpl['eligibility_status'],
                'raw_status': r.raw_status,
                'evidence_source': tpl['evidence_source'],
                'evidence_reference': tpl['evidence_reference'],
                'evidence_sha256': tpl['evidence_sha256'],
                'effective_at': f'{r.tradingDate}T00:00:00+07:00',
                'observed_at': as_of_ts,
                'reason_code': tpl['reason_code'],
                'policy_version': POLICY_VERSION,
                'event_ids': '',
                'supersession': '',
            })
    full_resolution = pd.DataFrame(res_rows)

    # Apply approved dual-endpoint no-trade & verified exchange lifecycle rules when enabled in production policy
    if dual_no_trade_enabled:
        m_ref = m_norm.copy()
        m_ref['refPrice_num'] = pd.to_numeric(m_ref.get('refPrice'), errors='coerce')
        valid_master_keys = set(
            m_ref.loc[m_ref['refPrice_num'].gt(0), KEYS].itertuples(index=False, name=None)
        )
        full_resolution.loc[full_resolution['availability_status'].eq('VALID'), 'eligibility_status'] = 'ELIGIBLE'
        for rule in policy.get('verified_exchange_lifecycle_rules', []):
            r_mask = (
                full_resolution['board'].eq(rule['board'])
                & full_resolution['symbol'].eq(rule['symbol'])
                & full_resolution['tradingDate'].ge(str(rule['effective_from'])[:10])
                & full_resolution['tradingDate'].le(str(rule['effective_to'])[:10])
                & full_resolution['availability_status'].eq('EMPTY_UNRESOLVED')
            )
            if r_mask.any():
                full_resolution.loc[r_mask, 'availability_status'] = 'INELIGIBLE'
                full_resolution.loc[r_mask, 'eligibility_status'] = 'INELIGIBLE'
                full_resolution.loc[r_mask, 'evidence_source'] = rule.get('evidence_source', 'OFFICIAL_EXCHANGE_DOCUMENT')
                full_resolution.loc[r_mask, 'reason_code'] = rule.get('reason_code', 'VERIFIED_LIFECYCLE_INTERVAL')

        empty_mask = full_resolution['availability_status'].eq('EMPTY_UNRESOLVED')
        if empty_mask.any():
            in_master = np.array(
                [(r.board, r.symbol, r.tradingDate) in valid_master_keys for r in full_resolution.loc[empty_mask, KEYS].itertuples(index=False)],
                dtype=bool,
            )
            empty_idx = full_resolution.index[empty_mask]
            no_trade_idx = empty_idx[in_master]
            absent_idx = empty_idx[~in_master]
            if len(no_trade_idx):
                full_resolution.loc[no_trade_idx, 'availability_status'] = 'VERIFIED_NO_TRADE'
                full_resolution.loc[no_trade_idx, 'eligibility_status'] = 'ELIGIBLE'
                full_resolution.loc[no_trade_idx, 'evidence_source'] = 'DUAL_ENDPOINT_OHLC_SUMMARY_ZERO_MATCH_PLUS_MASTERDATA'
                full_resolution.loc[no_trade_idx, 'reason_code'] = 'DUAL_ENDPOINT_CONFIRMED_ZERO_MATCH_NO_RETURN_IMPUTED'
            if len(absent_idx):
                full_resolution.loc[absent_idx, 'availability_status'] = 'INELIGIBLE'
                full_resolution.loc[absent_idx, 'eligibility_status'] = 'INELIGIBLE'
                full_resolution.loc[absent_idx, 'evidence_source'] = 'ABSENT_SAME_DATE_MASTERDATA_AND_DUAL_ENDPOINT_EMPTY'
                full_resolution.loc[absent_idx, 'reason_code'] = 'NOT_LISTED_IN_SAME_DATE_MASTERDATA'

    target_days = sorted(audit_norm['tradingDate'].unique().tolist())
    target_resolution = full_resolution[full_resolution.tradingDate.isin(target_days)].copy()
    full_resolution.to_csv(candidate / 'stock_day_resolution.csv', index=False, encoding='utf-8-sig')
    target_resolution.to_csv(run / 'stock_day_resolution.csv', index=False, encoding='utf-8-sig')

    # 2. Quarantine Registry for invalid candles (apply approved events only when policy explicitly authorizes)
    ohlc_cols = ['open', 'high', 'low', 'close', 'volume', 'value']
    bad_rows = o_norm[invalid_ohlcv(o_norm)]
    if quarantined_rows is not None and len(quarantined_rows):
        q_norm = quarantined_rows.copy()
        if pd.api.types.is_datetime64_any_dtype(q_norm['tradingDate']):
            q_norm['tradingDate'] = q_norm['tradingDate'].dt.strftime('%Y-%m-%d')
        else:
            q_norm['tradingDate'] = q_norm['tradingDate'].astype(str).str.slice(0, 10)
        bad_rows = pd.concat([bad_rows, q_norm], ignore_index=True).drop_duplicates(KEYS)
    ohlcv_csv_path = candidate / 'processed/market_ohlcv_full.csv'
    ohlcv_ref = posix_relpath(ohlcv_csv_path, root) if ohlcv_csv_path.is_file() and ohlcv_csv_path.is_relative_to(root) else 'processed/market_ohlcv_full.csv'
    ohlcv_sha = digest(ohlcv_csv_path) if ohlcv_csv_path.is_file() else ''
    whole_events, field_events, approved_events = [], [], []
    for row in bad_rows.to_dict('records'):
        identity = {'board': str(row['board']), 'symbol': str(row['symbol']), 'trading_date': str(row['tradingDate'])[:10]}
        disputed = []
        if row['open'] > row['high']:
            disputed += ['open', 'high']
        if row['close'] > row['high']:
            disputed += ['close', 'high']
        if row['open'] < row['low']:
            disputed += ['open', 'low']
        if row['close'] < row['low']:
            disputed += ['close', 'low']
        if not disputed:
            disputed = list(ohlc_cols)
        orig_vals = {k: row[k] for k in ohlc_cols}
        w_ev = registry_event(identity, 'STOCK_DAY', ohlc_cols, orig_vals, ohlcv_ref, ohlcv_sha, 'INVALID_OHLC_ENVELOPE', as_of_ts)
        f_ev = registry_event(identity, 'FIELDS', sorted(set(disputed)), orig_vals, ohlcv_ref, ohlcv_sha, 'INVALID_OHLC_ENVELOPE', as_of_ts)
        if (identity['board'], identity['symbol'], identity['trading_date']) in approved_q_keys:
            w_ev['approval_status'] = 'USER_APPROVED'
            w_ev['approved_by'] = policy.get('approved_by', 'USER_APPROVED')
            approved_events.append(w_ev)
            q_res_mask = (
                full_resolution['board'].eq(identity['board'])
                & full_resolution['symbol'].eq(identity['symbol'])
                & full_resolution['tradingDate'].eq(identity['trading_date'])
            )
            full_resolution.loc[q_res_mask, 'availability_status'] = 'INVALID_DATA'
            full_resolution.loc[q_res_mask, 'eligibility_status'] = 'ELIGIBLE'
            full_resolution.loc[q_res_mask, 'reason_code'] = 'QUARANTINED_WHOLE_STOCK_DAY_USER_APPROVED'
        whole_events.append(w_ev)
        field_events.append(f_ev)

    if approved_events:
        full_resolution.to_csv(candidate / 'stock_day_resolution.csv', index=False, encoding='utf-8-sig')
        target_resolution = full_resolution[full_resolution.tradingDate.isin(target_days)].copy()
        target_resolution.to_csv(run / 'stock_day_resolution.csv', index=False, encoding='utf-8-sig')

    q_registry = {
        'policy_version': POLICY_VERSION,
        'scope': 'USER_APPROVED_PRODUCTION_QUARANTINE' if approved_events else 'OBSERVED_INVALID_CANDLE_REGISTRY',
        'production_approved': bool(approved_events and len(approved_events) == len(whole_events)),
        'events': approved_events,
        'whole_stock_day_events': whole_events,
        'field_experiment_events': field_events,
    }
    atomic_json(candidate / 'quarantine_registry.json', q_registry)
    atomic_json(run / 'quarantine_registry.json', q_registry)

    # 3. Dependency Map & Coverage Sidecar (TASK-A03)
    atomic_json(candidate / 'indicator_dependency_map.json', dependency_map())
    panel = pd.read_csv(candidate / 'processed/market_stock_daily.csv')
    panel['tradingDate'] = panel['tradingDate'].astype(str).str.slice(0, 10)
    sidecar = coverage_sidecar(
        full_resolution,
        panel,
        events=approved_events,
        provenance=raw_ref,
        listed_verified=bool(dual_no_trade_enabled),
    )
    sidecar.to_csv(candidate / 'coverage_sidecar.csv', index=False, encoding='utf-8-sig')
    target_sidecar = sidecar[sidecar.tradingDate.isin(target_days)].copy()
    target_sidecar.to_csv(run / 'coverage_sidecar.csv', index=False, encoding='utf-8-sig')

    # 4. Scoped Quality Gate (TASK-A05)
    idx_norm = indices.assign(tradingDate=indices.tradingDate.dt.strftime('%Y-%m-%d'))
    expected_cal = {b: sorted(g.tradingDate.unique().tolist()) for b, g in idx_norm.groupby('board')}
    plan_path = run / 'plan.json'
    if plan_path.is_file():
        planned_sessions = json.loads(plan_path.read_text(encoding='utf-8')).get('expected_sessions', [])
        for b in ('HOSE', 'HNX', 'UPCOM'):
            expected_cal[b] = sorted(set(expected_cal.get(b, [])) | set(planned_sessions))
    expected_cal['ALL'] = sorted({d for b in ('HOSE', 'HNX', 'UPCOM') for d in expected_cal.get(b, [])})

    daily_norm = daily.copy()
    daily_norm['tradingDate'] = pd.to_datetime(daily_norm['tradingDate']).dt.strftime('%Y-%m-%d')
    regimes_norm = regimes.copy()
    regimes_norm['tradingDate'] = pd.to_datetime(regimes_norm['tradingDate']).dt.strftime('%Y-%m-%d')

    gates = scoped_gates(
        sidecar,
        daily_norm,
        regimes_norm,
        raw_integrity=raw_integrity,
        expected_sessions=expected_cal,
        allow_approved_quarantine=bool(approved_events),
    )
    gates.to_csv(candidate / 'scoped_readiness.csv', index=False, encoding='utf-8-sig')
    target_gates = gates[gates.tradingDate.isin(target_days)].copy()
    target_gates.to_csv(run / 'scoped_readiness.csv', index=False, encoding='utf-8-sig')

    pub_counts = target_gates['publication_status'].value_counts().to_dict() if len(target_gates) else {}
    avail_counts = target_resolution['availability_status'].value_counts().to_dict() if len(target_resolution) else {}

    per_day_board_readiness: dict[str, dict[str, dict]] = {}
    for (day, board), grp in target_gates.groupby(['tradingDate', 'board']):
        v_inds = sorted(grp.loc[grp.publication_status.eq('VERIFIED'), 'indicator'].tolist())
        p_inds = sorted(grp.loc[grp.publication_status.eq('PROVISIONAL'), 'indicator'].tolist())
        b_inds = sorted(grp.loc[grp.publication_status.eq('BLOCKED'), 'indicator'].tolist())
        mr_rows = grp[grp.indicator.eq('market_regime')]
        mr_status = mr_rows.iloc[0]['result_status'] if len(mr_rows) else 'BLOCKED'
        per_day_board_readiness.setdefault(str(day), {})[str(board)] = {
            'verified_indicators': v_inds,
            'provisional_indicators': p_inds,
            'blocked_indicators': b_inds,
            'market_regime_status': mr_status,
            'publication_status': (
                'VERIFIED' if len(v_inds) == len(INDICATORS)
                else ('PROVISIONAL' if (p_inds or v_inds) else 'BLOCKED')
            ),
        }

    if len(target_gates) and target_gates.publication_status.eq('VERIFIED').all():
        overall_pub = 'VERIFIED'
    elif pub_counts.get('PROVISIONAL', 0) > 0 or pub_counts.get('VERIFIED', 0) > 0:
        overall_pub = 'PROVISIONAL'
    else:
        overall_pub = 'BLOCKED'

    quality_files = [
        candidate / 'stock_day_resolution.csv',
        candidate / 'coverage_sidecar.csv',
        candidate / 'scoped_readiness.csv',
        candidate / 'quarantine_registry.json',
        candidate / 'indicator_dependency_map.json',
    ]
    quality_hashes = {p.relative_to(candidate).as_posix(): digest(p) for p in quality_files if p.is_file()}

    return {
        'policy_version': POLICY_VERSION,
        'publication_status': overall_pub,
        'provisional_eligible': bool(pub_counts.get('PROVISIONAL', 0) > 0),
        'availability_counts': avail_counts,
        'scoped_publication_counts': pub_counts,
        'scoped_readiness_by_session': per_day_board_readiness,
        'quality_artifacts_sha256': quality_hashes,
    }
