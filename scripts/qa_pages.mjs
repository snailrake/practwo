import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
const {chromium}=process.env.PLAYWRIGHT_MODULE?await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href):createRequire(path.resolve('frontend/package.json'))('playwright');
const url=process.env.PAGES_URL||'http://127.0.0.1:8002/pages-dist/';
const output=path.resolve(process.env.PAGES_EVIDENCE||'report/evidence/pages');await fs.mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
const context=await browser.newContext({viewport:{width:1366,height:1000},deviceScaleFactor:1});
let coreRequests=0;
await context.route('**/pydantic_core-*.whl', route=>++coreRequests===1 ? route.abort() : route.continue());
const page=await context.newPage();page.setDefaultTimeout(180000);
const checks=[],errors=[],requests=[];let environment={},loadMs=0,largestDifference=0;
page.on('pageerror',e=>errors.push(e.message));context.on('request',r=>requests.push(r.url()));
const check=(name,condition)=>{checks.push({name,passed:!!condition});if(!condition)throw Error(name);};
const tab=async name=>{await page.getByRole('button',{name,exact:true}).click();await page.waitForTimeout(150);};
const run=async()=>{await page.waitForFunction(()=>document.querySelector('.calculation-status')?.dataset.ready==='true'||!!document.querySelector('main [role=alert]'));};
const exportResult=async()=>{
 const wait=page.waitForEvent('download');await page.getByRole('button',{name:'Результат JSON ↓',exact:true}).click();
 const file=await wait;const filePath=path.join(output,'last-result.json');await file.saveAs(filePath);return JSON.parse(await fs.readFile(filePath,'utf8'));
};
const importConfig=async c=>{
 await page.locator('input[type=file]').setInputFiles({name:'scenario.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(c))});
 await page.waitForTimeout(100);await run();
 if ((await exportResult()).config.name !== c.name) throw Error('Imported scenario did not become current');
};
try{
 const start=performance.now();await page.goto(url);
 const retry=page.getByRole('button',{name:'Повторить загрузку',exact:true});
 await page.locator('.calculation-status[data-ready=true]').or(retry).waitFor();
 check('The initial solve recovers after an interrupted package request',coreRequests>=2&&!await retry.isVisible());
 await tab('Все результаты');
 await page.locator('.profile canvas').waitFor();
 check('All results starts with the combined plot',await page.locator('canvas').count()===1);
 const scenarios=page.getByRole('group',{name:'Сценарий расчёта',exact:true});
 const cubic=scenarios.getByRole('button',{name:'Кубические зависимости',exact:true});
 const special=scenarios.getByRole('button',{name:'Частный случай',exact:true});
 check('Exactly two scenarios, with cubic dependencies selected on load',
  await scenarios.locator('button').count()===2&&await cubic.getAttribute('aria-pressed')==='true');
 const system4 = await exportResult();
 check('Browser Python starts with the 13 equations of system (4)',system4.y[0].length===13&&system4.factors[0].length===8&&await page.locator('.source-equation').count()===13);
 check('System (4) has editable cubic functions and 8 cubic factor profiles',system4.equation_fields.plus[3].coefficients[0]!==0&&system4.equation_fields.factors.every(f=>f.coefficients[0]!==0));
 check('The worker serves the updated cubic example without a version-independent model request',
  system4.config.additive_cubics===true&&system4.equation_fields.minus[0].additive_arguments.join(' ')==='X10 X11 F3 F4'&&
  !requests.some(u=>new URL(u).pathname.endsWith('/python/model.zip')));
 const [nativeSystem4]=JSON.parse(await fs.readFile('report/evidence/system4-experiments.json','utf8'));
 check('The cubic example matches native Python for all 13 trajectories',
  system4.fingerprint===nativeSystem4.fingerprint && system4.t.length===nativeSystem4.t.length &&
  system4.y.every((row,j)=>row.every((value,i)=>Math.abs(value-nativeSystem4.y[j][i])<1e-9)));
 check('All 11 selected results use the original figure indices',JSON.stringify(system4.profile_indices)===JSON.stringify([0,1,2,3,4,5,7,8,9,10,11]));
 const input=page.getByRole('group',{name:'Вычитаемая часть X4',exact:true}).getByLabel('Коэффициент a₂ при F3',{exact:true});
 await input.fill('0.02');
 const edited=await exportResult();
 check('One independent coefficient changes only its term in browser Python',
  edited.equation_fields.minus[3].coefficients.every((v,i)=>v===(i===1?.02:system4.equation_fields.minus[3].coefficients[i]))&&
  Math.abs(edited.minus[0][3]-system4.minus[0][3]-.01*system4.factors[0][2]**3)<1e-12&&
  edited.y.at(-1)[3]!==system4.y.at(-1)[3]);
 await special.click();await run();
 const table=await exportResult();
 check('Switching to the table loads its own complete configuration',
  await special.getAttribute('aria-pressed')==='true'&&
  await page.locator('.equation-editor h3[id^="definition-X"]').count()===11&&table.config.factors.length===7);
 await page.getByRole('button',{name:'Один график',exact:true}).click();
 await page.getByRole('heading',{name:'Временной профиль',exact:true}).waitFor();loadMs=performance.now()-start;
 check('Static site starts a real Python computation',page.workers().length>0&&requests.some(u=>u.includes('/runtime/pyodide.mjs')));
 await page.screenshot({path:path.join(output,'pages-dynamics.png')});
 const native=JSON.parse(await fs.readFile('report/evidence/experiments.json','utf8'));
 check('The new table example preserves the original formulas and inputs except factor profiles',
   ['initial','scales','plus','minus'].every(key=>
     JSON.stringify(table.config[key])===JSON.stringify(native[0].config[key]))&&
   Math.abs(table.factors[0][6]-.35)<1e-14&&Math.abs(table.factors.at(-1)[6]-1)<1e-14);
 for(let i=0;i<native.length;i++){
  await importConfig(native[i].config);
  const result=await exportResult();
  const sameGrid=result.t.length===native[i].t.length&&result.t.every((v,j)=>Math.abs(v-native[i].t[j])<1e-14);
  const error=sameGrid?Math.max(...result.y.flatMap((row,j)=>row.map((v,k)=>Math.abs(v-native[i].y[j][k])/(1+Math.abs(native[i].y[j][k]))))):Infinity;
  largestDifference=Math.max(largestDifference,error);
  check('Table dataset '+(i+1)+' matches native Python on the full grid',sameGrid&&error<1e-9&&result.fingerprint===native[i].fingerprint);
  if(i===0) check('The start example uses the same radar limits as the original example',
    JSON.stringify(table.radar_scales)===JSON.stringify(result.radar_scales));
 }
 const baseline=table;
 await importConfig(edited.config);
 check('The cubic experiment can be exported and imported in the static build',
  await cubic.getAttribute('aria-pressed')==='true'&&(await exportResult()).fingerprint===edited.fingerprint);
 await page.locator('.scenario-files summary').click();
 await page.getByRole('button',{name:'Сбросить сценарий',exact:true}).click();await run();
 check('Reset restores the entire cubic scenario in the static build',(await exportResult()).fingerprint===system4.fingerprint);
 await special.click();await run();
 check('The table scenario is restored exactly after switching back',(await exportResult()).fingerprint===baseline.fingerprint);
 check('Four task-focused navigation sections',JSON.stringify(await page.locator('.tabs button').allTextContents())===JSON.stringify(['Все результаты','Зависимости','Внешние факторы','Лепестковые диаграммы']));
 check('Technical controls are collapsed initially',!(await page.getByLabel('rtol',{exact:true}).isVisible())&&!(await page.getByRole('button',{name:'Проверить расчёт',exact:true}).isVisible()));
 await page.getByRole('button',{name:'Все 11 графиков',exact:true}).click();
 await page.locator('.profile canvas').waitFor();
 check('All eleven characteristics share one plot',await page.locator('canvas').count()===1);
 await tab('Внешние факторы');check('Seven factor equations and charts are available',await page.locator('.all-factors canvas').count()===7&&await page.getByLabel(/Формула F/).count()===7);
 await tab('Зависимости');await page.getByText('Все уравнения',{exact:true}).click();check('Twenty-two editable functions and eleven rendered equations',await page.getByLabel(/Функция (плюс|минус) X/).count()===22&&await page.locator('.equation .math-block .katex').count()===11&&await page.locator('.katex-error').count()===0);
 await tab('Лепестковые диаграммы');check('Four quarter radars are computed',await page.locator('canvas').count()===4&&baseline.quarters.every((q,i)=>q.t===(i+1)/4));
 await page.screenshot({path:path.join(output,'pages-quarters.png')});
 await tab('Все результаты');await page.getByText('Проверка расчёта',{exact:true}).click();await page.getByRole('button',{name:'Проверить расчёт',exact:true}).click();
 await page.getByRole('heading',{name:'Все численные критерии выполнены',exact:true}).waitFor();
 check('All five numerical checks run in browser Python',await page.getByRole('cell',{name:'Пройдена',exact:true}).count()===5);
 await page.screenshot({path:path.join(output,'pages-verification.png')});
 const analytic=structuredClone(baseline.config);analytic.name='Аналитический тест WebAssembly';
 analytic.initial=Array(11).fill(1);analytic.scales=Array(11).fill(1);analytic.plus=Array(11).fill('0');analytic.minus=Array(11).fill('0');analytic.minus[0]='0.7*X1';
 await importConfig(analytic);const computed=await exportResult();
 check('Arbitrary imported equations are actually integrated',Math.abs(computed.y.at(-1)[0]-Math.exp(-0.7))<1e-8&&computed.y.at(-1).slice(1).every(v=>v===1));
 await tab('Зависимости');await page.getByText('Все уравнения',{exact:true}).click();await page.getByLabel('Функция плюс X1',{exact:true}).fill("__import__('os')");await run();
 check('Unsafe expressions are refused by the browser Python model',await page.getByRole('alert').isVisible());
 await importConfig(baseline.config);await tab('Внешние факторы');await page.locator('.factor-equation-row').nth(4).getByText('Запись формулы',{exact:true}).click();await page.getByLabel('Формула F5',{exact:true}).fill('0');await run();
 check('Zero denominator is refused without hidden epsilon',await page.getByRole('alert').isVisible());
 await importConfig(baseline.config);
 for(const kind of ['docx','pdf']){
  const href=await page.getByRole('link',{name:kind==='docx'?'Отчёт DOCX ↓':'PDF ↓',exact:true}).getAttribute('href');
  const response=await context.request.get(href);const bytes=await response.body();
  const file=await fs.readFile('report/Практическая_работа_2_Химический_выброс.'+kind);
  check('Pages build '+kind+' is exactly the final report',response.ok()&&createHash('sha256').update(bytes).digest('hex')===createHash('sha256').update(file).digest('hex'));
 }
 const manifest=await(await context.request.get(new URL('runtime-manifest.json',url).href)).json();
 for(const [name,hash] of Object.entries(manifest.python_sources_sha256)){
  const source=(await fs.readFile('backend/'+name,'utf8')).replaceAll('\r\n','\n');
  check('Python source packaged for Pages matches repository: '+name,createHash('sha256').update(source).digest('hex')===hash);
 }
 // A fresh instance of the same production worker reports its actual interpreter.
 const workerURL=page.workers()[0].url();
 environment=await page.evaluate(async({workerURL,baseURL})=>{
  const worker=new Worker(workerURL,{type:'module'});
  try{return await new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>reject(Error('Runtime inspection timeout')),180000);
   worker.onerror=e=>{clearTimeout(timer);reject(Error(e.message));};
   worker.onmessage=({data})=>{if(data.id!==1)return;clearTimeout(timer);data.ok?resolve(data.result):reject(Error(data.error));};
   worker.postMessage({id:1,operation:'environment',payload:'{}',baseURL});
  });}finally{worker.terminate();}
 },{workerURL,baseURL:new URL('.',url).href});
 check('Actual WebAssembly interpreter and SciPy are present',environment.platform==='emscripten'&&environment.scipy===manifest.packages.scipy);
 await tab('Все результаты');await page.getByRole('button',{name:'Один график',exact:true}).click();
 const csvWait=page.waitForEvent('download');await page.getByRole('button',{name:'CSV ↓',exact:true}).click();
 const csv=await csvWait;await csv.saveAs(path.join(output,'pages-export.csv'));
 const csvText=await fs.readFile(path.join(output,'pages-export.csv'),'utf8');
 check('CSV includes full output grid and all 19 columns',csvText.trim().split('\n').length===402&&csvText.trim().split('\n')[0].split(';').length===19);
 for(const width of [1280,800,390]){
  await page.setViewportSize({width,height:900});await page.waitForTimeout(150);
  check('Page fits width '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 }
 await page.screenshot({path:path.join(output,'pages-mobile.png'),fullPage:true});
 await cubic.click();await run();
 await tab('Лепестковые диаграммы');
 const quarterSection=page.locator('.quarter-radars');
 const randomButton=number=>quarterSection.getByRole('button',{
  name:'Заполнить случайными значениями'+(number===1?'':' '+number),exact:true});
 check('All random example buttons are available above the radars on mobile',
  (await Promise.all([1,2,3].map(number=>randomButton(number).isVisible()))).every(Boolean) &&
  await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 const sample=async number=>{
  await randomButton(number).click();
  await page.waitForFunction(()=>document.querySelector('.quarter-radars .button-row')?.getAttribute('aria-busy')==='false');
  await run();
  return exportResult();
 };
 const standard=await sample(1), nextStandard=await sample(1);
 check('The first random button changes the computed result on repeated clicks',
  standard.fingerprint!==nextStandard.fingerprint);
 const overflowing=await sample(2), nextOverflowing=await sample(2);
 check('The second button changes the result without moving the X5 limit',
  overflowing.fingerprint!==nextOverflowing.fingerprint && [overflowing,nextOverflowing].every(result=>
   JSON.stringify(result.radar_scales)===JSON.stringify(system4.radar_scales) &&
   result.quarters.length===4 && result.quarters.every(q=>q.values[4]>result.radar_scales[4])));
 const similar=await sample(3), nextSimilar=await sample(3);
 const profileSpread=result=>{
  const unit=result.quarters.map(q=>{
   const profile=result.profile_indices.map(i=>q.values[i]), norm=Math.hypot(...profile);
   return profile.map(v=>v/norm);
  });
  return Math.max(...unit.flatMap(a=>unit.map(b=>Math.hypot(...a.map((v,i)=>v-b[i])))));
 };
 check('The third button samples new results with similar quarter profiles',
  similar.fingerprint!==nextSimilar.fingerprint && profileSpread(system4)>.5 &&
  [similar,nextSimilar].every(result=>profileSpread(result)<.23 &&
   JSON.stringify(result.radar_scales)===JSON.stringify(system4.radar_scales)));
 await page.screenshot({path:path.join(output,'pages-random-profiles.png'),fullPage:true});
 check('No API server is used',requests.every(u=>!new URL(u).pathname.includes('/api/')));
 check('All browser assets are self-hosted',requests.filter(u=>u.startsWith('http')).every(u=>new URL(u).origin===new URL(url).origin));
 check('No uncaught JavaScript errors',errors.length===0);
}catch(e){await page.screenshot({path:path.join(output,'pages-failure.png'),fullPage:true});throw e;}
finally{
 await fs.writeFile(path.join(output,'checks.json'),JSON.stringify({url,checks,errors,environment,load_ms:loadMs,max_scaled_difference:largestDifference},null,2));
 await browser.close();
}
console.log(JSON.stringify({passed:checks.length,load_ms:loadMs,max_scaled_difference:largestDifference,environment},null,2));
