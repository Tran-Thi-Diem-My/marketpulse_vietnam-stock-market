import { test,expect } from '@playwright/test';

test('real session evidence, six verified cases, exact-date navigation, export and mobile layout',async({page,request,context})=>{
  const casesResponse=await request.get('/api/market/regime/cases');expect(casesResponse.ok()).toBe(true);
  const pack=(await casesResponse.json()).data;
  expect(pack.caseCount).toBe(6);expect(pack.publishedSessionsVerified).toBe(1000);
  for(const item of pack.cases){
    expect(item.verification.calculation).toBe('PASS');expect(item.verification.ruleConsistency).toBe('PASS');
    expect(item.explanation.validation.independentEconomicValidation).toBe('NOT_AVAILABLE');
  }
  const quiet=(await(await request.get('/api/market/regime/explain?board=ALL&date=2026-11-17')).json()).data;
  expect(quiet.publishedRegime).toBe('QUIET');expect(quiet.quietDimensions.direction).toBe('DOWN');
  expect(quiet.signals.contradicting).toHaveLength(2);expect(quiet.rules[4].state).toBe('TRUE');
  expect(quiet.rules[4].children[2].right).toBe(.8);
  expect((await request.get('/api/market/regime/explain?board=../../data')).status()).toBe(400);
  const future=await request.get('/api/market/regime/explain?board=ALL&date=2026-11-19');
  expect(future.status()).toBe(503);expect((await future.json()).data).toBeNull();
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('/');await page.getByLabel('Phạm vi EOD').selectOption('ALL');
  const card=page.getByText('Trạng thái thị trường',{exact:true}).locator('..').locator('..');
  await expect(card).toContainText('AAR và Dispersion dưới Q25',{timeout:60000});
  await card.getByRole('button',{name:/Chi tiết:/}).click();
  const view=page.getByRole('region',{name:'Giải thích và kiểm chứng Market Regime'});
  await expect(view.getByRole('heading',{name:'Quiet — Biến động tương đối thấp và thanh khoản suy yếu',exact:true})).toBeVisible({timeout:60000});
  await expect(page.getByLabel('Nguồn dữ liệu EOD')).toHaveCount(0);
  await expect(view).toContainText('không chứng minh một trạng thái kinh tế độc lập',{timeout:60000});
  await expect(view.getByText('Hướng thị trường:',{exact:false})).toContainText('Giảm');
  await expect(view.getByRole('button',{name:/QUIET|Quiet/})).toHaveCount(1);
  const download=page.waitForEvent('download');await view.getByRole('button',{name:'Tải bằng chứng JSON'}).click();
  expect((await download).suggestedFilename()).toBe('regime_ALL_2026-11-17.json');
  await context.grantPermissions(['clipboard-read','clipboard-write']);
  await view.getByRole('button',{name:'Sao chép khung kiểm chứng'}).click();
  await expect(view.getByLabel('Khung kiểm chứng')).toContainText('QUIET');
  await page.evaluate(()=>window.scrollTo(0,0));
  await page.screenshot({path:'test-results/regime-evidence-quiet.png',fullPage:true,animations:'disabled'});
  const narrow=pack.cases.find((c:any)=>c.id==='NARROW_RALLY');
  await view.getByRole('button',{name:new RegExp(`Narrow Rally ${narrow.explanation.board}`)}).click();
  await expect(view.getByRole('heading',{name:'Narrow Rally — Tăng phân hóa',exact:true})).toBeVisible({timeout:60000});
  await expect(page.getByLabel('Phiên EOD')).toHaveValue(narrow.explanation.tradingDate);
  await expect(view).toContainText('nhánh kích hoạt');
  const rejected=pack.cases.find((c:any)=>c.id==='UNCLASSIFIED');
  await view.getByRole('button',{name:new RegExp(`UNCLASSIFIED ${rejected.explanation.board}`)}).click();
  await expect(view.getByRole('heading',{name:'UNCLASSIFIED — Chưa đủ điều kiện gán nhãn',exact:true})).toBeVisible({timeout:60000});
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/regime-evidence-mobile.png',fullPage:true,animations:'disabled'});
  expect(errors).toEqual([]);
});
