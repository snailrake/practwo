import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
const {chromium}=process.env.PLAYWRIGHT_MODULE?await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href):createRequire(path.resolve('frontend/package.json'))('playwright');
const output=path.resolve(process.env.UI_EVIDENCE||'report/evidence');await fs.mkdir(output,{recursive:true});
const baseUrl=(process.env.APP_URL||'http://127.0.0.1:8000').replace(/\/+$/, '');
const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
const page=await browser.newPage({viewport:{width:1512,height:1100},deviceScaleFactor:1});
const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
const check=(name,condition)=>{checks.push({name,passed:!!condition});if(!condition)throw Error(name);};
const selectTab=async name=>{await page.getByRole('button',{name,exact:true}).click();await page.waitForTimeout(120);};
const run=async()=>{
 await page.waitForFunction(()=>document.querySelector('.calculation-status')?.dataset.ready==='true'||!!document.querySelector('main [role=alert]'));
};
const capture=async name=>{await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.join(output,name)});};
const importConfig=async(config)=>{
 await page.locator('input[type=file]').setInputFiles({name:'scenario.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(config))});
 await page.waitForTimeout(100);await run();
};
const resetScenario=async()=>{
 const button=page.getByRole('button',{name:'Сбросить сценарий',exact:true});
 if(!await button.isVisible()) await page.locator('.scenario-files summary').click();
 await button.click();await page.locator('.calculation-status[data-ready=true]').waitFor();
};
try{
 await page.goto(baseUrl);
 const {presets,table_case:tableCase}=await (await fetch(baseUrl+'/api/presets')).json();
 await page.locator('.calculation-status[data-ready=true]').waitFor();
 await selectTab('Все результаты');
 await page.locator('.profile canvas').waitFor();
 check('All results starts with the combined plot',await page.locator('canvas').count()===1);
 const inlineEditor = page.locator('.profile .equation-editor');
 check('System (4) is the default and displays all 13 source equations',await inlineEditor.locator('.source-equation').count()===13&&await page.getByLabel(/X\d+ начальное условие/).count()===13);
 check('System (4) opens with a nonzero X4 cubic coefficient',Number(await inlineEditor.getByRole('group',{name:'Первая часть X4',exact:true}).getByRole('textbox',{name:'Коэффициент a',exact:true}).inputValue())!==0);
 const x2 = inlineEditor.locator('.source-equation').nth(1);
 check('X2 shows both signed functions with the indices of the figure',await x2.getByRole('link',{name:'Уравнение X10',exact:true}).count()===1&&await x2.getByRole('link',{name:'Уравнение X11',exact:true}).count()===1);
 await x2.getByRole('link',{name:'Уравнение X11',exact:true}).click();
 check('A variable opens its equation',await page.locator('#definition-X11:focus').count()===1);
 await x2.getByRole('link',{name:'Внешний фактор F1',exact:true}).click();
 check('A factor opens its editable definition',await page.locator('#definition-F1:focus').count()===1);
 await selectTab('Внешние факторы');
 check('System (4) exposes F8 with four editable coefficients',await page.locator('.all-factors .factor-equation-row').count()===8&&await page.getByRole('group',{name:'F8',exact:true}).locator('input').count()===4);
 await selectTab('Лепестковые диаграммы');
 check('Four radars retain the 11 required characteristics, including alerting as X12',await page.locator('canvas').count()===4&&await page.locator('tbody tr').count()===11&&await page.getByRole('rowheader',{name:/X12.*Оповещение/}).count()===1);
 await selectTab('Все результаты');
 const scenarios=page.getByRole('group',{name:'Сценарий расчёта',exact:true});
 check('Two compact options with the cubic scenario active',await scenarios.locator('button').count()===2 &&
   await scenarios.getByRole('button',{name:'Кубические зависимости',exact:true}).getAttribute('aria-pressed')==='true');
 const coefficient = inlineEditor.getByRole('group',{name:'Первая часть X4',exact:true}).getByRole('textbox',{name:'Коэффициент a',exact:true});
 await coefficient.waitFor();
 const changedA = Number((Number(await coefficient.inputValue()) + .01).toFixed(2));
 const updated = page.waitForResponse(response => response.url().endsWith('/api/simulate') &&
   response.request().postDataJSON()?.plus[3]?.startsWith('('+changedA+')*X1**3'));
 await coefficient.fill(String(changedA));
 const updatedResponse = await updated;
 await page.locator('.calculation-status[data-ready=true]').waitFor();
 check('An edit under the combined plot reaches the solver with all formulas on one page',updatedResponse.ok() && await inlineEditor.locator('.equation-fields').count()===27 && await page.locator('.profile canvas').count()===1);
 const randomized=page.waitForResponse(response=>response.url().endsWith('/api/simulate') &&
   response.request().postDataJSON()?.name?.startsWith('Система (4) · случайный'));
 await inlineEditor.getByRole('button',{name:'Заполнить случайными значениями',exact:true}).click();
 const randomResponse=await randomized;
 await page.locator('.calculation-status[data-ready=true]').waitFor();
 check('Random example solves on the same page',randomResponse.ok());
 await inlineEditor.getByRole('button',{name:'Заполнить случайными значениями 2',exact:true}).click();
 await page.locator('.radar-overflow').last().waitFor({timeout:30000});
 check('The second random example shows an exceedance in all four quarters',await page.locator('.radar-overflow').count()===4);
 await selectTab('Все результаты');
 await scenarios.getByRole('button',{name:'Частный случай',exact:true}).click();
 await page.locator('.calculation-status[data-ready=true]').waitFor();
 await page.getByRole('button',{name:'Один график',exact:true}).click();
 await page.getByRole('heading',{name:'Временной профиль',exact:true}).waitFor();
 await page.waitForTimeout(250);
 check('Desktop first render with real Python results',await page.locator('canvas').count()===1);
 check('Four task-focused navigation sections',JSON.stringify(await page.locator('.tabs button').allTextContents())===JSON.stringify(['Все результаты','Зависимости','Внешние факторы','Лепестковые диаграммы']));
 check('Technical controls are collapsed initially',!(await page.getByLabel('rtol',{exact:true}).isVisible())&&!(await page.getByRole('button',{name:'Проверить расчёт',exact:true}).isVisible()));
 check('All eleven initial values accessible',await page.getByLabel(/X\d+ начальное условие/).count()===11);
 check('No extra sign convention selector',(await page.getByText('Соглашение о знаках',{exact:true}).count())===0);
 check('Reference visual language: white, square, monospace',await page.evaluate(()=>getComputedStyle(document.body).fontFamily.includes('Consolas')&&getComputedStyle(document.querySelector('button')).borderRadius==='0px'&&getComputedStyle(document.documentElement).backgroundColor==='rgb(255, 255, 255)'));
 check('Report available in DOCX and PDF',await page.getByRole('link',{name:'Отчёт DOCX ↓',exact:true}).count()===1&&await page.getByRole('link',{name:'PDF ↓',exact:true}).count()===1);
 await capture('ui-dynamics.png');
 check('Playback buttons are removed',await page.getByRole('button',{name:/^(Воспроизвести|Шаг вперёд|Шаг назад)$/}).count()===0);
 await page.getByLabel('Момент машинного времени').focus();await page.getByLabel('Момент машинного времени').press('Home');await page.getByLabel('Момент машинного времени').press('ArrowRight');
 check('Cursor slider works',+(await page.getByLabel('Момент машинного времени').inputValue())>0);
 await page.getByRole('button',{name:'0,5',exact:true}).click();
 check('Exact half-time snapshot',(await page.locator('output').innerText()).includes('0,5'));
 await page.getByRole('button',{name:'1',exact:true}).click();
 await page.getByRole('button',{name:'Все 11 графиков',exact:true}).click();
 await page.locator('.profile canvas').waitFor();
 check('All eleven characteristics share one plot',await page.locator('canvas').count()===1);
 await capture('ui-all-states.png');
 await selectTab('Внешние факторы');
 check('Seven factor equations and plots',await page.getByLabel(/Формула F/).count()===7&&await page.locator('.all-factors canvas').count()===7);
 check('Factor equations use rendered mathematics',await page.locator('.all-factors .equation-fields:has(.katex)').count()===7&&await page.locator('.katex-error').count()===0);
 await capture('ui-factors.png');
 await selectTab('Лепестковые диаграммы');
 check('Four separate quarter radars',await page.locator('canvas').count()===4);
 check('Quarter table includes all eleven rows',await page.locator('tbody tr').count()===11);
 await capture('ui-quarters.png');
 await page.getByText('Пределы показателей',{exact:true}).click();
 const limit = page.getByLabel('Предел X1',{exact:true});
 await limit.fill('0.1');
 const firstValues = await page.locator('tbody tr').first().innerText();
 await page.getByText('Выше заданного предела · X₁',{exact:false}).first().waitFor();
 check('Values beyond the configured limit remain in the table and the diagrams stay visible',
   await page.locator('tbody tr').first().innerText()===firstValues&&await page.locator('.radar-grid canvas').count()===4);
 await limit.fill('1');
 await page.locator('.radar-overflow').first().waitFor({state:'detached'});
 await selectTab('Все результаты');await page.getByText('Сравнение экспериментов',{exact:true}).click();await page.getByRole('button',{name:'Запомнить эталон',exact:true}).click();await selectTab('Лепестковые диаграммы');
 const initialX1=page.getByLabel('X1 начальное условие',{exact:true});
 if(!await initialX1.isVisible()) await page.getByText('Начальные условия Xᵢ(0)',{exact:true}).click();
 await initialX1.fill('0.71');
 check('Changed configuration visibly marked stale',await page.locator('.message[role=status]').isVisible());
 await run();check('New scenario calculated',!(await page.locator('.message[role=status]').count()));
 check('Comparison table includes differences',await page.getByRole('columnheader',{name:'Разность',exact:true}).isVisible());
 await capture('ui-comparison.png');
 await selectTab('Зависимости');
 await page.getByText('Все уравнения',{exact:true}).click();
 check('All 22 model functions editable',await page.getByLabel(/Функция (плюс|минус) X/).count()===22);
 check('All eleven equations correctly rendered',await page.locator('.equation .math-block .katex').count()===11&&await page.locator('.katex-error').count()===0);
 await capture('ui-equations.png');
 await page.getByLabel('Функция плюс X1',{exact:true}).fill("__import__('os')");await run();
 check('Unsafe expression rejected visibly',await page.getByRole('alert').isVisible());
 await resetScenario();
 await selectTab('Внешние факторы');await page.locator('.factor-equation-row').nth(4).getByText('Запись формулы',{exact:true}).click();await page.getByLabel('Формула F5',{exact:true}).fill('0');await run();
 check('Zero divisor rejected',await page.getByRole('alert').isVisible());
 const restored = page.waitForResponse(response => response.url().endsWith('/api/simulate') &&
   response.request().postDataJSON()?.name === tableCase.name);
 await resetScenario();
 const restoredResponse = await restored;
 if (!restoredResponse.ok()) throw Error(`Restoring the baseline returned HTTP ${restoredResponse.status()}`);
 const restoredTable = await restoredResponse.json();
 check('Reset restores the new table factor profiles and the original equations',
   JSON.stringify(restoredTable.config.factors)===JSON.stringify(tableCase.factors)&&
   JSON.stringify(restoredTable.config.plus)===JSON.stringify(presets[0].plus)&&
   JSON.stringify(restoredTable.config.minus)===JSON.stringify(presets[0].minus));
 await page.locator('.calculation-status[data-ready=true]').waitFor();
 const verified = page.waitForResponse(response => response.url().endsWith('/api/verify'), { timeout: 120000 });
 await selectTab('Все результаты');await page.getByRole('button',{name:'Один график',exact:true}).click();await page.getByText('Проверка расчёта',{exact:true}).click();await page.getByRole('button',{name:'Проверить расчёт',exact:true}).click();
 const verifiedResponse = await verified;
 if (!verifiedResponse.ok()) throw Error(`Numerical verification returned HTTP ${verifiedResponse.status()}`);
 await page.getByRole('heading',{name:'Все численные критерии выполнены'}).waitFor({timeout:120000});
 check('Live five-check numerical verification passes',await page.getByRole('cell',{name:'Пройдена',exact:true}).count()===5);
 await capture('ui-verification.png');
 const csvPromise=page.waitForEvent('download');await page.getByRole('button',{name:'CSV ↓',exact:true}).click();
 const csv=await csvPromise;await csv.saveAs(path.join(output,'ui-export.csv'));
 const csvText=await fs.readFile(path.join(output,'ui-export.csv'),'utf8');
 check('CSV has 19 columns and full interval',csvText.trim().split('\n').length===402&&csvText.trim().split('\n')[0].split(';').length===19);
 const jsonPromise=page.waitForEvent('download');await page.getByRole('button',{name:'Результат JSON ↓',exact:true}).click();
 const json=await jsonPromise;await json.saveAs(path.join(output,'ui-export.json'));
 check('JSON contains actual solver result',JSON.parse(await fs.readFile(path.join(output,'ui-export.json'),'utf8')).y.length===401);
 const legacy = JSON.parse(await fs.readFile(path.join(output,'ui-export.json'),'utf8')).config;
 delete legacy.radar_limits;
 await importConfig(legacy);
 check('Older scenarios receive the default limits and stay exportable',await page.getByRole('button',{name:'Результат JSON ↓',exact:true}).isEnabled());
 await selectTab('Все результаты');await page.getByLabel('Характеристика на основном графике',{exact:true}).selectOption('2');
 const [png]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:'Скачать Временной профиль X3',exact:true}).click()]);
 await png.saveAs(path.join(output,'ui-chart-export.png'));
 check('Graph PNG export has bytes',(await fs.stat(path.join(output,'ui-chart-export.png'))).size>10000);
 await page.getByLabel('X1 начальное условие',{exact:true}).fill('0.75');await run();
 check('Initial conditions editing recomputes',!(await page.getByRole('alert').count()));
 const [base]=presets;
 await importConfig(base);
 check('Scenario JSON import restores baseline',!(await page.getByRole('alert').count())&&!(await page.locator('.message[role=status]').count()));
 await importConfig(presets[3]);
 check('Volume experiment uses original model',!(await page.getByRole('alert').count()));
 await page.getByText('Дополнительные настройки',{exact:true}).click();await page.getByText('Решатель и точность',{exact:true}).click();await page.getByLabel('t_end',{exact:true}).fill('0.8');await run();
 check('Different intervals are not silently compared',await page.getByText('Для сравнения нужны одинаковая система и одинаковый интервал времени.',{exact:true}).isVisible());
 await importConfig(base);await page.getByText('Решатель и точность',{exact:true}).click();
 await page.getByText('Начальные условия Xᵢ(0)',{exact:true}).click();
 await page.setViewportSize({width:390,height:844});await page.waitForTimeout(250);
 check('Mobile has no horizontal page overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.screenshot({path:path.join(output,'ui-mobile.png'),fullPage:true});
 await page.getByRole('button',{name:'Все 11 графиков',exact:true}).click();
 await page.setViewportSize({width:320,height:800});
 check('Table expressions wrap their factors without splitting or offscreen scrolling',
   await page.locator('.equation-editor .equation-fields').evaluateAll(formulas=>
     formulas.length>=22&&formulas.every(el=>el.scrollWidth<=el.clientWidth+1))&&
   await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 for(const index of [2,3]){
   const row=page.locator('#definition-X'+index).locator('..');
   await row.locator('.calculation-details > summary').click();
   check('The exact analytical substitution for X'+index+' fits at 320 pixels',
     await row.locator('.calculation-example .math-block').evaluateAll(blocks=>
       blocks.length>=2&&blocks.every(block=>block.scrollWidth<=block.clientWidth+1)));
 }
 await selectTab('Зависимости');
 await page.locator('.all-equations > summary').click();
 check('Expanded analytical equations and normalization fit at 320 pixels',
   await page.locator('.all-equations[open] .math-block').evaluateAll(blocks=>
     blocks.length===12&&blocks.every(block=>block.scrollWidth<=block.clientWidth+1))&&
   await page.locator('.equation-scale').evaluateAll(scales=>
     scales.length===11&&scales.every(scale=>scale.querySelector('.katex').getBoundingClientRect().height<24)));
 await page.setViewportSize({width:390,height:844});
 await selectTab('Лепестковые диаграммы');
 check('Mobile radars and table fit viewport',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await capture('ui-mobile-quarters.png');
 const negative=structuredClone(base);negative.name='Boundary: negative characteristic';
 negative.plus=Array(11).fill('0');negative.minus=Array(11).fill('0');negative.plus[1]='-1';negative.scales=Array(11).fill(1);
 await importConfig(negative);
 check('Negative radar refused, values preserved',await page.getByText('Лепестковые диаграммы не строятся для отрицательных характеристик.',{exact:false}).isVisible());
 await page.getByText('Начальные условия Xᵢ(0)',{exact:true}).click();
 await page.getByLabel('X1 начальное условие',{exact:true}).fill('');
 await run();
 check('Empty numeric field rejected without crash',await page.getByRole('alert').isVisible());
 check('No uncaught JavaScript errors',errors.length===0);
}catch(e){await page.screenshot({path:path.join(output,'ui-failure.png'),fullPage:true});throw e;}
finally{await fs.writeFile(path.join(output,'browser-checks.json'),JSON.stringify({checks,errors},null,2));await browser.close();}
console.log(JSON.stringify({passed:checks.length,errors},null,2));
