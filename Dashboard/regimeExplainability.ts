import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const run=promisify(execFile);
const cache=new Map<string,{stamp:string;data:unknown}>();
const pending=new Map<string,Promise<unknown>>();
export class ExplainabilityInputError extends Error {}
export function explainQuery(query:Record<string,unknown>) {
  const board=query.board??'ALL', date=query.date??'';
  if(typeof board!=='string'||!['HOSE','HNX','UPCOM','ALL'].includes(board)||typeof date!=='string'
    ||(date&&(!/^\d{4}-\d{2}-\d{2}$/.test(date)||Number.isNaN(Date.parse(date))
    ||new Date(`${date}T00:00:00Z`).toISOString().slice(0,10)!==date))) throw new ExplainabilityInputError('Sàn hoặc ngày giải thích không hợp lệ.');
  return {board,date};
}
export async function regimeExplainability(query:Record<string,unknown>, cases=false) {
  const {board,date}=explainQuery(query), key=cases?'cases':`${board}:${date}`;
  const stamp=['data/eod_sync/active.json','data/processed/market_regimes_daily.csv','data/processed/market_regime_methodology.json',
    'src/regime_explainability.py','src/regime_case_studies.py','src/market_regime_classifier.py'].map(file=>{
    try{const s=fs.statSync(path.join(root,file));return `${s.mtimeMs}:${s.size}`;}catch{return 'missing';}
  }).join('|');
  if(cache.get(key)?.stamp===stamp)return cache.get(key)!.data;
  if(pending.has(key))return pending.get(key)!;
  const job=(async()=>{
    const python=process.env.VIETPULSE_PYTHON||path.join(root,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
    const args=['-X','utf8',path.join(root,'scripts/export_regime_explainability.py'),'--board',board];
    if(date)args.push('--date',date);
    if(cases)args.push('--cases');
    const {stdout}=await run(python,args,{cwd:root,encoding:'utf8',windowsHide:true,timeout:60000,maxBuffer:5*1024*1024});
    const data=JSON.parse(stdout);if(cache.size>=32)cache.delete(cache.keys().next().value!);cache.set(key,{stamp,data});return data;
  })();
  pending.set(key,job);try{return await job;}finally{pending.delete(key);}
}
