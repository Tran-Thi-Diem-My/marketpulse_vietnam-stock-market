"""Explicit storage operations. Default local check cannot call AWS or SSI."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
from src.eod_sync.core import atomic_json,digest,resolve_manifest_path,normalize_manifest_dict
from src.eod_sync.object_storage import GoogleDriveObjectStore,LocalObjectStore,configured_store,json_bytes,sha256
from src.eod_sync.storage_artifacts import upload_bundle,restore_bundle,commit_channel,verify_bundle,current_channel

OUT=ROOT/'report/eod_stageC_storage_20261125'


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def progress(value):
    atomic_json(OUT/'local_migration_progress.json',value)
    print(json.dumps(value),flush=True)


def migrate(store,plan):
    use_pack=isinstance(store,GoogleDriveObjectStore)
    identifier='baseline-'+sha256(json.dumps(plan,sort_keys=True).encode())[:20]
    boot_manifest_key=f'bootstrap/{identifier}/storage-manifest.json'
    try:
        existing_boot=store.get(boot_manifest_key)
        ref={'key':boot_manifest_key,'sha256':sha256(existing_boot.body)}
        verify_bundle(store,ref)
        print(json.dumps({'phase':'REUSE_VERIFIED_BOOTSTRAP','bundle':ref}),flush=True)
    except FileNotFoundError:
        files={e['path']:e['sha256'] for e in plan['files']}
        ref=upload_bundle(store,'bootstrap',identifier,ROOT,files,
            {'prepared_at':plan['prepared_at_utc'],'selection':plan['selection'],
             'source_code_sha256':plan['source_code_sha256'],'scope':'BASELINE_TRANSFER_NOT_NEW_FINANCIAL_CERTIFICATION'},
            progress,pack_archive=use_pack)
    channels={}
    for channel,pointer in [('historical',plan['historical_pointer']),('provisional',plan['provisional_pointer'])]:
        source=resolve_manifest_path(ROOT,pointer['release'],ROOT/'data/eod_sync')
        release_id=pointer.get('release_id',source.name)
        rel_manifest_key=f'{channel}/releases/{release_id}/storage-manifest.json'
        try:
            existing_rel=store.get(rel_manifest_key)
            release_ref={'key':rel_manifest_key,'sha256':sha256(existing_rel.body)}
            verify_bundle(store,release_ref)
            print(json.dumps({'phase':'REUSE_VERIFIED_RELEASE','channel':channel,'bundle':release_ref}),flush=True)
        except FileNotFoundError:
            names={p.relative_to(source).as_posix():digest(p) for p in source.rglob('*') if p.is_file()}
            release_ref=upload_bundle(store,channel+'/releases',release_id,source,names,
                {'source_pointer':pointer,'scope':'MIGRATE_EXISTING_ACTIVE_ONLY_NOT_POLICY_OVERRIDE'},
                progress,pack_archive=use_pack)
        channels[channel]={'bundle':release_ref,'source_release':pointer['release']}
    return ref,channels


def prepare_replay_checkpoint(run):
    """Preserve old raw-only manifests; derive an explicit expanded-input checkpoint."""
    run=Path(run)
    manifest=run/'raw_manifest.json'
    stored=normalize_manifest_dict(read(manifest),run)
    root_names=['universe_daily.csv','universe_audit.json','plan.json','rule_config.json']
    inputs=[p for p in (run/'raw').rglob('*') if p.is_file()]
    inputs += [run/n for n in root_names if (run/n).is_file()]
    actual={p.relative_to(run).as_posix():digest(p) for p in inputs}
    if stored==actual:return run,{'derived':False}
    missing=set(actual)-set(stored)
    if (not missing or not missing.issubset(root_names) or set(stored)-set(actual)
            or any(actual[k]!=v for k,v in stored.items())):
        raise ValueError('Checkpoint integrity mismatch; derivation refused')
    derived=run.with_name(run.name+'_storage_replay_'+uuid4().hex[:6])
    shutil.copytree(run,derived)
    # These are the verified original bytes plus explicitly recorded root inputs.
    atomic_json(derived/'raw_manifest.json',dict(sorted(actual.items())))
    lineage={'derived':True,'reason':'LEGACY_RAW_ONLY_MANIFEST_EXPANDED_INPUT_CLOSURE',
             'source_run':run.name,'source_manifest_sha256':digest(manifest),
             'derived_manifest_sha256':digest(derived/'raw_manifest.json'),
             'added_input_sha256':{k:actual[k] for k in sorted(missing)},
             'source_manifest_unchanged':True}
    atomic_json(derived/'storage_replay_lineage.json',lineage)
    return derived,lineage


def local_check(plan,run_pipeline,reuse_mirror=None):
    marker=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid4().hex[:6]
    mirror=Path(reuse_mirror).resolve() if reuse_mirror else ROOT/'.tmp'/('eod_storage_mirror_'+marker)
    runtime=ROOT/'.tmp'/('eodC-'+uuid4().hex[:8])
    store=LocalObjectStore(mirror)
    original={n:(ROOT/'data/eod_sync'/n).read_bytes() for n in ['active.json','provisional_active.json']}
    if reuse_mirror:
        identifier='baseline-'+sha256(json.dumps(plan,sort_keys=True).encode())[:20]
        key='bootstrap/'+identifier+'/storage-manifest.json'
        ref={'key':key,'sha256':sha256(store.get(key).body)};verify_bundle(store,ref)
        channels={}
        for channel in ('historical','provisional'):
            active=current_channel(store,channel)
            if active is None:raise ValueError('Mirror does not have both committed channels')
            pointer=json.loads(active.body)
            channels[channel]={'bundle':pointer['storage_bundle'],'local_activation':{'pointer':pointer,'etag':active.etag}}
    else:
        ref,channels=migrate(store,plan)
        # Only the isolated local object mirror receives active manifests.
        for channel,data in channels.items():
            data['local_activation']=commit_channel(store,channel,data['bundle'],expected_etag=None,
                legacy_historical=channel=='historical')
    restored=restore_bundle(store,ref,runtime,progress)
    mismatches=[e['path'] for e in plan['files'] if digest(runtime/e['path'])!=e['sha256']]
    if mismatches:raise ValueError('Clean runtime migration checksum mismatch')
    from src.eod_active import active_base,provisional_base
    assert active_base(runtime).name==Path(plan['historical_pointer']['release'].replace('\\','/')).name
    assert provisional_base(runtime).name==Path(plan['provisional_pointer']['release']).name
    result={'status':'PASS_LOCAL_ONLY','remote_cloud_test_performed':False,
        'mirror':str(mirror.relative_to(ROOT)),'runtime':str(runtime.relative_to(ROOT)),
        'bootstrap_bundle':ref,'channels':channels,'restore':restored,'checksum_mismatches':mismatches,
        'source_pointers_unchanged':all((ROOT/'data/eod_sync'/n).read_bytes()==b for n,b in original.items())}
    atomic_json(OUT/'local_migration_result.json',result)
    if run_pipeline:
        # Reuse the real pipeline with a hard-fail factory if any network collection is attempted.
        from scripts.sync_daily_ohlcv import execute_sync
        from src.eod_sync.core import VN
        def forbid_ssi(*args,**kwargs):raise AssertionError('Offline storage acceptance must not instantiate SSI client')
        replay=resolve_manifest_path(runtime,plan['provisional_pointer']['input_run'],runtime/'data/eod_sync/runs')
        replay,lineage=prepare_replay_checkpoint(replay)
        print('CLEAN_RUNTIME_OFFLINE_EOD_REPLAY',flush=True)
        code,status=execute_sync(runtime,now=datetime(2026,11,25,22,30,tzinfo=VN),replay=replay,
                                 client_factory=forbid_ssi,publish_provisional=False)
        result['offline_pipeline']={'exit_code':code,'status':status,'network_client_factory_called':False,
                                    'checkpoint_lineage':lineage}
        # Source financial gates must still block this corpus, even though storage restore worked.
        if status.get('status')!='PARTIAL':raise ValueError('Unexpected financial publication status after restore')
        import pandas as pd
        candidate=resolve_manifest_path(runtime,status['candidate'],runtime/'data/eod_sync/candidates')
        source=resolve_manifest_path(ROOT,plan['provisional_pointer']['release'],ROOT/'data/eod_sync/provisional/releases')
        for name in ['market_indicators_daily.csv','market_regimes_daily.csv']:
            pd.testing.assert_frame_equal(pd.read_csv(candidate/'processed'/name),pd.read_csv(source/'processed'/name),
                check_dtype=False,rtol=1e-10,atol=1e-10)
        result['offline_pipeline']['financial_outputs_equal_source_provisional']=True
        result['source_pointers_unchanged']=all((ROOT/'data/eod_sync'/n).read_bytes()==b for n,b in original.items())
        atomic_json(OUT/'local_migration_result.json',result)
    print(json.dumps({'stage':'LOCAL_ACCEPTANCE','result':result['status'],
        'checksum_mismatches':len(mismatches),'source_pointers_unchanged':result['source_pointers_unchanged']}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['local-check','upload-bootstrap','inspect-cloud'])
    parser.add_argument('--plan',type=Path,default=OUT/'bootstrap_plan.json')
    parser.add_argument('--config',type=Path,default=ROOT/'configs/eod_storage.example.json')
    parser.add_argument('--offline-pipeline',action='store_true')
    parser.add_argument('--reuse-local-mirror',type=Path,help='Resume verification/restore from an already staged local mirror')
    args=parser.parse_args()
    load_dotenv(ROOT/'.env')
    if args.action=='local-check':return local_check(read(args.plan),args.offline_pipeline,args.reuse_local_mirror)
    config=read(args.config)
    if args.action=='upload-bootstrap':
        if config.get('backend') not in ('aws_s3','google_drive_api') or not all(config.get(k) is True for k in
                ['account_configuration_approved','remote_writes_enabled','ssi_storage_authorized']):
            raise PermissionError('Upload requires explicit cloud account and SSI storage approval in reviewed configuration')
        store=configured_store(config)
        ref,channels=migrate(store,read(args.plan))
        try:
            cur_boot=store.get('bootstrap/active.json')
            store.put('bootstrap/active.json',json_bytes({'bootstrap_bundle':ref}),if_match=cur_boot.etag)
        except FileNotFoundError:
            store.put('bootstrap/active.json',json_bytes({'bootstrap_bundle':ref}),if_absent=True)
        for ch_name,ch_data in channels.items():
            cur_ch=current_channel(store,ch_name)
            ch_data['remote_activation']=commit_channel(
                store,
                ch_name,
                ch_data['bundle'],
                expected_etag=cur_ch.etag if cur_ch else None,
                legacy_historical=(ch_name=='historical'),
            )
        res_payload={'bootstrap':ref,'channels':channels,'production_active_manifests_changed':True}
        atomic_json(OUT/'remote_migration_result.json',res_payload)
        print(json.dumps(res_payload),flush=True)
    else:
        store=configured_store(config)
        if not hasattr(store,'inspect_private_configuration'):raise ValueError('Choose approved cloud configuration for inspection')
        print(json.dumps(store.inspect_private_configuration()))


if __name__=='__main__':main()
