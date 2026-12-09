import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
const {chromium}=createRequire(path.resolve('frontend/package.json'))('playwright');
const url=process.env.REVIEW_URL||'http://127.0.0.1:8020/';
const output=path.resolve(process.env.REVIEW_EVIDENCE||'report/evidence/review');
await fs.mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
const page=await browser.newPage({viewport:{width:1366,height:950}});
page.setDefaultTimeout(180000);
const checks=[],errors=[],crops={};
page.on('pageerror',e=>errors.push(e.message));
const check=(name,passed)=>{checks.push({name,passed:!!passed});if(!passed)throw Error(name);};
const ready=()=>page.locator('.calculation-status[data-ready=true]').waitFor();
const tab=async name=>{await page.getByRole('button',{name,exact:true}).click();await page.waitForTimeout(200);};
async function exported(){
 const download=page.waitForEvent('download');
 await page.getByRole('button',{name:'Результат JSON ↓',exact:true}).click();
 const file=await download;const filePath=path.join(output,'result.json');await file.saveAs(filePath);
 return JSON.parse(await fs.readFile(filePath,'utf8'));
}
async function importConfig(config){
 await page.locator('input[type=file]').setInputFiles({name:'scenario.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(config))});
 await page.waitForTimeout(700);await ready();
}
async function showRow(index){
 const row=page.locator('.equation-row').nth(index);
 await row.evaluate(el=>window.scrollBy(0,el.getBoundingClientRect().top-24));
 await page.waitForTimeout(200);return row;
}
async function cropBounds(name,first,last){
 const main=await page.locator('main').boundingBox();
 const a=await first.boundingBox(),b=await last.boundingBox();
 crops[name]=[Math.max(0,Math.floor(Math.min(main.x,a.x)-4)),Math.max(0,Math.floor(a.y-4)),Math.ceil(main.x+main.width),Math.min(page.viewportSize().height,Math.ceil(Math.max(a.y+a.height,b.y+b.height)+4))];
}
async function radarVertices(result, maximum){
 const indices=result.profile_indices;
 return page.locator('.radar-grid canvas').evaluateAll((canvases,{values,limits,maximum})=>
   canvases.map((canvas,quarter)=>{
     const {width,height}=canvas;
     const cell=canvas.closest('.radar-cell');
     const scale=width/canvas.clientWidth;
     const radius=Number(cell.dataset.plotRadius)*scale;
     const centerY=Number(cell.dataset.plotCenterY)*scale;
     const context=canvas.getContext('2d');
     const colorAt=(axis,value,rgb)=>{
       const angle=Math.PI/2+2*Math.PI*axis/limits.length;
       const x=Math.round(width/2+Math.cos(angle)*radius*value/maximum);
       const y=Math.round(centerY-Math.sin(angle)*radius*value/maximum);
       const {data}=context.getImageData(x-3,y-3,7,7);
       for(let i=0;i<data.length;i+=4){
         if(data[i+3]>220&&rgb.every((color,j)=>Math.abs(data[i+j]-color)<17)) return true;
       }
       return false;
     };
     return {red:limits.map((limit,axis)=>colorAt(axis,limit,[182,55,59])),
       firstGreen:colorAt(0,values[quarter][0],[36,94,85])};
   }),{ values:result.quarters.map(q=>indices.map(i=>q.values[i])),limits:indices.map(i=>result.radar_scales[i]),maximum });
}
async function radarPng(filename){
 const download=page.waitForEvent('download');
 await page.getByRole('button',{name:'Скачать Лепестковая диаграмма четверти 1',exact:true}).click();
 const target=path.join(output,filename);
 await (await download).saveAs(target);
 return (await fs.readFile(target)).subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]));
}
async function hoverRadarVertex(quarter,axis,value,maximum,count,name){
 const canvas=page.locator('.radar-grid canvas').nth(quarter);
 await canvas.scrollIntoViewIfNeeded();
 const box=await canvas.boundingBox();
 const geometry=await canvas.evaluate(el=>el.closest('.radar-cell').dataset);
 const radius=Number(geometry.plotRadius)*value/maximum;
 const angle=Math.PI/2+2*Math.PI*axis/count;
 await page.mouse.move(box.x+box.width/2+Math.cos(angle)*radius,box.y+Number(geometry.plotCenterY)-Math.sin(angle)*radius);
 const tip=page.locator('.radar-point-tooltip').filter({hasText:name});
 await tip.waitFor({timeout:4000});
 return tip.innerText();
}
try{
 await page.goto(url);
 await ready();
 const scenarios=page.getByRole('group',{name:'Сценарий расчёта',exact:true});
 const cubic=scenarios.getByRole('button',{name:'Кубические зависимости',exact:true});
 const special=scenarios.getByRole('button',{name:'Частный случай',exact:true});
 check('Only the two requested scenarios are visible, with the cubic model active',
   await scenarios.locator('button').count()===2 && await cubic.getAttribute('aria-pressed')==='true');
 check('The combined chart and all 13 source equations open without a separate step',
   await page.locator('.overview-chart canvas').count()===1 && await page.locator('.equation-editor .source-equation').count()===13);
 await page.getByRole('button',{name:'Система (4)',exact:true}).click();
 const enter=page.getByRole('button',{name:'Перейти к расчёту',exact:true});
 await enter.waitFor();
 const general=page.locator('.general-system');
 const generalFormulas=await general.locator('.source-equation annotation').allTextContents();
 check('The system reference shows 13 general equations and a compact return button',
   generalFormulas.length===13 && await general.locator('input, canvas').count()===0 &&
   await enter.evaluate(el=>el.offsetWidth<220 && el.offsetHeight<=40));
 await cropBounds('general',general.locator('.general-heading'),general.locator('.general-equation').nth(4));
 await page.screenshot({path:path.join(output,'general.png')});
 await page.setViewportSize({width:390,height:900});await page.evaluate(()=>document.fonts.ready);
 check('The general equations and entry button fit a phone', await enter.isVisible() &&
   await general.locator('.math-block').evaluateAll(blocks=>blocks.every(el=>el.scrollWidth<=el.clientWidth+1)));
 await page.screenshot({path:path.join(output,'general-mobile.png')});
 await page.setViewportSize({width:1366,height:950});
 await enter.click();await ready();
 const base=await exported();
 check('The general view uses the same ordered arguments as the solver',
   JSON.stringify(generalFormulas)===JSON.stringify(base.source_equations.map(({tex})=>'\\displaystyle '+tex
     .replaceAll('\\left[','\\bigl[').replaceAll('\\right]','\\bigr]').replaceAll('\\left(','(').replaceAll('\\right)',')')
     .replaceAll(',',',\\allowbreak '))));
 await page.evaluate(()=>scrollTo(0,0));
 const legend=page.locator('.profile-legend');
 check('All 11 curves have their indexed name in the legend',
   await legend.locator('button').count()===11 && (await legend.getByRole('button',{name:/X₁ .*Время испарения/}).count())===1);
 const evaporation=legend.getByRole('button',{name:/X₁ .*Время испарения/});
 await evaporation.click();
 check('A legend entry toggles its curve',await evaporation.getAttribute('aria-pressed')==='false');
 await evaporation.click();
 await page.evaluate(()=>scrollTo(0,0));
 const chartCanvas=page.locator('.overview-chart-anchor canvas');
 const curvePoint=await chartCanvas.evaluate(canvas=>{
   const x=Math.round(canvas.width*.51);
   const pixels=canvas.getContext('2d').getImageData(x,0,1,canvas.height).data;
   const purpleRows=[];
   for(let y=0;y<canvas.height;y++){
     const i=y*4;
     if(pixels[i]===119 && pixels[i+1]===61 && pixels[i+2]===138 && pixels[i+3]===255) purpleRows.push(y);
   }
   return purpleRows.length ? {x:x*canvas.clientWidth/canvas.width,
     y:purpleRows[Math.floor(purpleRows.length/2)]*canvas.clientHeight/canvas.height} : null;
 });
 if(!curvePoint) throw Error('The X4 curve must have a visible point');
 const visible=legend.locator('button[aria-pressed=true] b');
 await chartCanvas.click({position:curvePoint});
 check('Clicking the X4 curve isolates exactly that series',(await visible.allTextContents()).join(',')==='X₄');
 await chartCanvas.click({position:curvePoint});
 check('Clicking the same curve position restores every series',await visible.count()===11);
 await page.setViewportSize({width:1366,height:1050});
 await page.evaluate(()=>scrollTo(0,0));
 await cropBounds('overview',page.locator('.tabs'),legend);
 await page.screenshot({path:path.join(output,'overview.png')});
 await page.setViewportSize({width:1366,height:950});
 const part=page.getByRole('group',{name:'Вычитаемая часть X1',exact:true});
 const x1Inputs=['X10','X11','F3','F4'];
 check('The X1 minus part has 13 coefficient fields and shows all four arguments in every power',
   await part.locator('.equation-fields input').count()===13 && await part.locator('select').count()===0 &&
   await part.locator('.equation-fields a').evaluateAll((links,inputs)=>
     inputs.every(name=>links.filter(link=>link.getAttribute('href')==='#definition-'+name).length===4),x1Inputs) &&
   base.equation_fields.minus[0].additive_arguments.join(' ')===x1Inputs.join(' '));
 const stateRows=page.locator('.equation-editor > .equation-row').filter({has:page.locator('h3[id^="definition-X"]')});
 const expectedCounts=[4,13,16,7,13,4,10,7,7,13,10,13,4,7,7,7,10,4,10];
 check('All 19 parts in figure (4) have 3n + 1 visible fields',
   await stateRows.count()===13 && await stateRows.locator('.equation-fields').count()===19 &&
   JSON.stringify(await stateRows.locator('.equation-fields').evaluateAll(parts=>parts.map(node=>node.querySelectorAll('input').length)))===
     JSON.stringify(expectedCounts));
 const x2=page.getByRole('group',{name:'Первая часть X2',exact:true});
 const x2Inputs=['X3','X7','X8','X9','F1'];
 check('The long X2 cubic follows the figure argument order',
   await x2.locator('.polynomial-degree').evaluateAll((terms,inputs)=>
     terms.length===3&&terms.every(node=>[...node.querySelectorAll('a')].map(link=>link.hash).join(' ')===
       inputs.map(name=>'#definition-'+name).join(' ')),x2Inputs));
 const indexedCoefficient=x2.getByRole('textbox',{name:'Коэффициент a₁ при X3',exact:true});
 await indexedCoefficient.focus();
 await page.keyboard.press('Tab');
 await page.keyboard.press('Shift+Tab');
 check('Keyboard focus identifies the indexed coefficient inside the formula',
   await indexedCoefficient.evaluate(el=>el===document.activeElement && el.matches(':focus-visible') &&
     getComputedStyle(el.parentElement,'::after').content.includes('a₁ при X3')) &&
   await x2.locator('.number-slot small').count()===0);
 await indexedCoefficient.blur();
 for(const [width,height] of [[1366,768],[390,900],[320,900]]){
  await page.setViewportSize({width,height});await page.evaluate(()=>document.fonts.ready);
  for(const index of [1,3]){
   const row=await showRow(index);
   check('X'+(index+1)+' formulas fit without clipping or overlap at '+width,
    await row.evaluate(el=>{
     const box=el.getBoundingClientRect();
     return [...el.querySelectorAll('.math-block,.equation-fields,.polynomial-degree')].every(node=>node.scrollWidth<=node.clientWidth+1) &&
      [...el.querySelectorAll('.polynomial-term')].every(node=>{
       const term=node.getBoundingClientRect();
       return term.left>=box.left-1&&term.right<=box.right+1 &&
        [...node.querySelectorAll('input,.katex')].every(item=>{
         const child=item.getBoundingClientRect();
         return child.left>=term.left-1&&child.right<=term.right+1;
        });
      });
    }));
   await row.screenshot({path:path.join(output,'x'+(index+1)+'-'+width+'.png')});
  }
 }
 await page.setViewportSize({width:1366,height:950});
 check('Default normalization equals the declared radar bounds',JSON.stringify(base.config.scales)===JSON.stringify(base.config.radar_limits));
 const t=base.t,y=base.y,indices=base.profile_indices;
 const values=y.flatMap(r=>indices.map(i=>r[i]));const span=Math.max(...values)-Math.min(...values);
 const deviations=indices.map(i=>Math.max(...t.map((time,j)=>Math.abs(y[j][i]-(y[0][i]+time*(y.at(-1)[i]-y[0][i])))))/span);
 check('All 11 computed curves bend by at least seven percent of the common vertical span',deviations.every(v=>v>.07));
 check('Every state stays positive and below its selected maximum on the whole output grid',y.every(row=>row.every((v,i)=>v>0&&v<base.config.scales[i])));
 const factors=Array.from({length:8},(_,i)=>{
  const f=base.factors.map(row=>row[i]);
  return Math.max(...t.map((time,j)=>Math.abs(f[j]-(f[0]+time*(f.at(-1)-f[0])))))/(Math.max(...f)-Math.min(...f));
 });
 check('All eight cubic factor curves have visible curvature',factors.every(v=>v>.15));
 for(const [width,height] of [[1366,768],[1280,650],[390,900]]){
  await page.setViewportSize({width,height});await tab('Все результаты');
  const row=await showRow(3);const input=row.getByRole('textbox',{name:'Коэффициент a',exact:true}).first();
  await input.click();
  const field=await input.boundingBox();
  if(width>800){
   await page.locator('.overview-mini').waitFor();
   const graph=await page.locator('.overview-mini').boundingBox(),main=await page.locator('main').boundingBox();
   const settings=await page.locator('.sidebar .scope-note').boundingBox();
   check('The preview uses the left column without covering formulas at '+width,graph.x+graph.width<=main.x-8&&graph.y>=0&&graph.y+graph.height<=height&&field.y>=0&&field.y+field.height<=height);
   check('The preview leaves sidebar settings accessible at '+width,graph.y>=settings.y+settings.height);
   check('Focusing X4 highlights its actual curve at '+width,await page.locator('.overview-mini').getAttribute('data-active-state')==='X4'&&(await page.locator('.overview-mini h3').textContent()).startsWith('X₄'));
  }else{
   check('Mobile keeps the full height for formulas',await page.locator('.overview-mini').count()===0&&await page.getByRole('button',{name:'График ↗',exact:true}).isVisible());
   const toolbar=await page.locator('.overview-show-toolbar').boundingBox();
   check('The mobile graph action stays above the active coefficient',toolbar.y>=0&&toolbar.y+toolbar.height<=field.y);
   await page.evaluate(() => document.fonts.ready);
   check('All 13 structural equations wrap inside the phone viewport',
    await page.locator('.source-equation .math-block').evaluateAll(
     blocks=>blocks.length===13&&blocks.every(block=>block.scrollWidth<=block.clientWidth+1)));
   check('The full cubic expressions fit a phone without lateral scrolling',
    await stateRows.locator('.equation-fields').evaluateAll(rows=>rows.every(row=>row.scrollWidth<=row.clientWidth+1)));
   await page.getByRole('button',{name:'График ↗',exact:true}).click();
   check('Mobile opens a readable chart on demand',await page.getByRole('dialog').isVisible()&&await page.locator('canvas').count()===1);
   await page.getByRole('button',{name:'Закрыть',exact:true}).click();
   await page.waitForFunction(()=>document.activeElement?.matches('.overview-show-toolbar button'),null,{timeout:5000});
  }
  check('Exactly one combined plot at '+width,await page.locator('canvas').count()===1);
  check('No page overflow at '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:path.join(output,'sidebar-'+width+'.png')});
 }
 await page.setViewportSize({width:320,height:900});await showRow(1);
 check('The longest equation and its cubic fields wrap at 320 pixels',
   await x2.locator('.equation-fields').evaluate(el=>el.scrollWidth<=el.clientWidth+1) &&
   await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await tab('Зависимости');
 await page.locator('.all-equations > summary').click();
 check('The full list of structural equations also wraps at 320 pixels',
   await page.locator('.all-equations[open] .math-block').evaluateAll(blocks=>
     blocks.length===14&&blocks.every(block=>block.scrollWidth<=block.clientWidth+1)));
 await tab('Все результаты');
 await page.setViewportSize({width:1366,height:950});
 const row=await showRow(3),input=row.getByRole('textbox',{name:'Коэффициент a',exact:true}).first();
 await input.click();await page.locator('.overview-mini').waitFor();
 const before=await page.evaluate(()=>scrollY);
 await page.getByRole('button',{name:'Развернуть',exact:true}).click();
 check('Expanded chart is a modal with one canvas',await page.getByRole('dialog').isVisible()&&await page.locator('canvas').count()===1&&await page.getByRole('dialog').evaluate(el=>el.matches(':modal')));
 await page.screenshot({path:path.join(output,'expanded.png')});
 await page.keyboard.press('Escape');
 await page.getByRole('dialog').waitFor({state:'detached'});
 await page.waitForFunction(()=>document.activeElement?.matches('.overview-mini-actions button:first-child'),null,{timeout:5000});
 check('Closing restores focus and the place in the formulas',await page.getByRole('button',{name:'Развернуть',exact:true}).evaluate(el=>el===document.activeElement)&&Math.abs(await page.evaluate(()=>scrollY)-before)<2);
 await page.getByRole('button',{name:'Скрыть мини-график',exact:true}).click();
 await page.getByRole('button',{name:'Показать график',exact:true}).waitFor();
 check('The preview can be hidden without moving the form',await page.locator('.overview-mini').count()===0&&await page.getByRole('button',{name:'Показать график',exact:true}).isVisible()&&Math.abs(await page.evaluate(()=>scrollY)-before)<2);
 await page.getByRole('button',{name:'Показать график',exact:true}).click();
 await page.locator('.overview-mini').waitFor();
 await input.fill('-');
 await page.getByText('Допишите коэффициент',{exact:true}).last().waitFor();
 check('An unfinished number marks the preview as stale',await page.locator('.overview-mini').getAttribute('data-current')==='false'&&await page.getByRole('button',{name:'Результат JSON ↓',exact:true}).isDisabled());
 await input.fill('19.10');await input.press('Tab');await page.waitForTimeout(900);await ready();
 const edited=await exported();
 check('Editing the visible coefficient runs a new solution',edited.config.plus[3]!==base.config.plus[3]&&edited.y.at(-1)[3]!==base.y.at(-1)[3]);
 await page.getByRole('button',{name:'Система (4)',exact:true}).click();
 await enter.click();await ready();
 check('Returning to the general view preserves the current example', (await exported()).fingerprint===edited.fingerprint);
 await importConfig(base.config);await showRow(3);
 await page.locator('.overview-mini').waitFor();
 check('The left preview works after replacing a scenario',await page.locator('.overview-mini').isVisible());
 await page.locator('.source-equation').nth(1).getByRole('link',{name:'Уравнение X7',exact:true}).click();
 await page.locator('.overview-mini[data-active-state=X7]').waitFor({timeout:5000});
 check('Additional X7 also has an active preview',await page.locator('#definition-X7:focus').count()===1&&await page.locator('.overview-mini').getAttribute('data-active-state')==='X7');
 await page.locator('.source-equation').nth(3).getByRole('link',{name:'Делитель X4',exact:true}).click();
 await page.locator('#divisor-X4:focus').waitFor();
 await page.locator('.overview-mini').waitFor({state:'detached',timeout:5000});
 check('A normalization link still opens its sidebar setting',await page.locator('#divisor-X4').isVisible()&&await page.locator('.overview-mini').count()===0);
 await showRow(3);
 await page.locator('.source-equation').nth(3).getByRole('link',{name:'Внешний фактор F4',exact:true}).click();
 await page.locator('.overview-mini[data-active-state=""]').waitFor({timeout:5000});
 check('Factor navigation returns to the full set of preview curves',await page.locator('#definition-F4:focus').count()===1&&await page.locator('.overview-mini').getAttribute('data-active-state')==='');
 await page.evaluate(()=>scrollTo(0,0));await page.waitForTimeout(200);
 const original=await page.locator('.overview-chart').boundingBox(),main=await page.locator('main').boundingBox();
 check('Returning to the top restores the large graph in the main column',await page.locator('.overview-mini').count()===0&&original.x>=main.x&&original.width>700&&await page.locator('canvas').count()===1);
 await showRow(3);await page.locator('.equation-row').nth(3).getByRole('textbox',{name:'Коэффициент a',exact:true}).first().click();
 await page.locator('.overview-mini').waitFor();
 await cropBounds('combined',page.locator('.overview-chart'),page.locator('.equation-row').nth(3));
 await page.screenshot({path:path.join(output,'combined.png')});
 const calc=page.locator('.equation-row').nth(3).locator('.calculation-details');
 await calc.locator('summary').click();await page.setViewportSize({width:1366,height:1700});await showRow(3);
 check('The worked calculation is available under X4',await calc.locator('.calculation-slope').isVisible());
 await page.locator('.equation-row').nth(3).screenshot({path:path.join(output,'calculation.png')});
 await page.setViewportSize({width:1366,height:950});
 await tab('Внешние факторы');
 check('All eight editable factor rows and adjacent plots are present',await page.locator('.factor-equation-row').count()===8&&await page.locator('canvas').count()===8);
 await page.locator('.all-factors').scrollIntoViewIfNeeded();await page.evaluate(()=>scrollTo(0,0));
 await cropBounds('factors',page.locator('.tabs'),page.locator('.factor-equation-row').nth(2));
 await page.screenshot({path:path.join(output,'factors.png')});
 await tab('Лепестковые диаграммы');await page.evaluate(()=>scrollTo(0,0));
 const radarBase=await exported();
 const firstScale=page.getByText('Общая шкала 0–1,5 отн. ед.',{exact:true});
 check('Four quarter diagrams share a relative scale and a two-profile legend',
   await page.locator('canvas').count()===4&&await firstScale.isVisible()&&
   await page.getByRole('group',{name:'Обозначения лепестковых диаграмм'}).locator('span').count()===2);
 check('The compact limit editor is directly above the four diagrams',
   await page.locator('.quarter-radars > .radar-limits ~ .radar-grid').count()===1 &&
   await page.locator('.radar-limits').count()===1);
 const originalVertices=await radarVertices(radarBase,1.5);
 check('All unequal limits appear at their actual radii on every chart',
   new Set(radarBase.radar_scales).size>1 && originalVertices.every(quarter=>quarter.red.every(Boolean)&&quarter.firstGreen));
 await cropBounds('radars',page.locator('.tabs'),page.locator('.radar-grid'));
 await page.screenshot({path:path.join(output,'radars.png')});
 await page.getByText('Пределы показателей',{exact:true}).click();
 check('Radar limits have their own R labels',await page.locator('.radar-limit-input').count()===11);
 const firstLimit=page.getByLabel('Предел X1',{exact:true});
 check('Limit controls fit five typed characters',await firstLimit.getAttribute('maxlength')==='5'&&
   await firstLimit.evaluate(el=>el.getBoundingClientRect().width<=65&&el.inputMode==='decimal'));
 await firstLimit.fill('0,125');
 await page.locator('.radar-overflow').first().waitFor();
 await ready();
 const radarEdited=await exported();
 const moved=await radarVertices(radarEdited,1.5);
 const previous=await radarVertices(radarBase,1.5);
 check('Only the edited red vertex moves, leaving green vertices outside it on all four diagrams',
   await firstScale.isVisible()&&await page.locator('.radar-overflow').count()===4&&
   moved.every(quarter=>quarter.red.every(Boolean)&&quarter.firstGreen) &&
   previous.every(quarter=>!quarter.red[0]&&quarter.red.slice(1).every(Boolean)));
 check('Measurement limits preserve numeric trajectories, right-hand sides and ODE divisors',
   radarEdited.radar_scales[0]===.125&&['t','y','factors','plus','minus','derivatives'].every(key=>
     JSON.stringify(radarEdited[key])===JSON.stringify(radarBase[key])) &&
   JSON.stringify(radarEdited.config.scales)===JSON.stringify(radarBase.config.scales));
 const value=radarEdited.quarters[0].values[0];
 for(const point of [value,.125]){
   const text=await hoverRadarVertex(0,0,point,1.5,radarEdited.profile_indices.length,radarEdited.state_names[0]);
   check('The '+(point===value?'green':'red')+' vertex shows its value, limit and percentage',text.includes('X₁')&&
     text.includes('Расчётное значение '+value.toLocaleString('ru-RU',{maximumFractionDigits:6}))&&text.includes('Предел 0,125')&&
     text.includes((value/.125*100).toLocaleString('ru-RU',{maximumFractionDigits:2})+'% от предела'));
 }
 check('The cubic scenario radar exports a PNG',await radarPng('radar-export.png'));
 await firstLimit.fill('-1');
 check('Invalid limit draft keeps the accepted value and names the valid range',
   await firstLimit.getAttribute('aria-invalid')==='true'&&await page.getByText(/Действует предел 0,125/).isVisible()&&
   (await radarVertices(radarEdited,1.5)).every(quarter=>quarter.red[0]));
 await firstLimit.fill('2,25');
 await page.getByText('Общая шкала 0–2,5 отн. ед.',{exact:true}).waitFor();
 await ready();
 check('An outlying limit expands the common range without clipping the profile',
   (await radarVertices(await exported(),2.5)).every(quarter=>quarter.red.every(Boolean)&&quarter.firstGreen));
 await firstLimit.fill('1');
 await firstScale.waitFor();
 await ready();
 await page.locator('.radar-overflow').first().waitFor({state:'detached'});
 await tab('Все результаты');await page.getByText('Проверка расчёта',{exact:true}).click();
 await page.getByRole('button',{name:'Проверить расчёт',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('.verification-result h3')||document.querySelector('main [role=alert]'));
 const alert=await page.locator('main [role=alert]').allTextContents();
 if(alert.length)throw Error('Numerical verification: '+alert.join(' '));
 check('The new default passes all five numerical checks',await page.getByRole('cell',{name:'Пройдена',exact:true}).count()===5);
 await page.locator('.verification-details').scrollIntoViewIfNeeded();
 await page.locator('.verification-details > section').screenshot({path:path.join(output,'verification.png')});
 const [tableReference]=JSON.parse(await fs.readFile('report/evidence/experiments.json','utf8'));
 const native=page.workers().length===0;
 let release=()=>{};
 let staleRequest;
 if(native){
  staleRequest=page.waitForRequest(request=>request.url().endsWith('/api/simulate')&&request.postDataJSON()?.plus[3]?.startsWith('(19.1)*'));
  const delayed=new Promise(resolve=>{release=resolve;});
  await page.route('**/api/simulate',async route=>{
   if(route.request().postDataJSON()?.plus[3]?.startsWith('(19.1)*')){await delayed;await route.continue().catch(()=>{});}
   else await route.continue();
  });
 }
 const cubicInput=page.getByRole('group',{name:'Первая часть X4',exact:true}).getByRole('textbox',{name:'Коэффициент a',exact:true});
 await cubicInput.fill('19.10');
 if(staleRequest) await staleRequest;
 try{
  await special.click();
  check('The new scenario cannot export the previous result during a switch',
   await page.locator('.calculation-status').getAttribute('data-ready')==='false' &&
    await page.locator('.profile-legend').count()===0);
 }finally{release();}
 await ready();
 const table=await exported();
 check('The special case loads table expressions, 11 states and its own seven factors',
  table.config.initial.length===11 && table.config.factors.length===7 &&
  ['initial','scales','plus','minus'].every(key=>JSON.stringify(table.config[key])===JSON.stringify(tableReference.config[key])) &&
  Math.abs(table.factors[0][6]-.35)<1e-14 && Math.abs(table.factors.at(-1)[6]-1)<1e-14 &&
  table.profile_indices.map(i=>i+1).join(' ')==='1 2 3 4 5 6 7 8 9 10 11');
 await tab('Лепестковые диаграммы');
 check('The table scenario plots its own values and limits on the same reference scale',
   await firstScale.isVisible()&&(await radarVertices(table,1.5)).every(quarter=>quarter.firstGreen&&quarter.red.every(Boolean)));
 for(const [axis,index] of table.profile_indices.entries()){
  for(const vertex of [table.quarters[0].values[index],table.radar_scales[index]]){
   await hoverRadarVertex(0,axis,vertex,1.5,table.profile_indices.length,table.state_names[index]);
  }
 }
 check('Close vertices in the table scenario still show their own characteristic',true);
 check('The table scenario radar exports a PNG',await radarPng('radar-table-export.png'));
 await tab('Все результаты');
 await importConfig(edited.config);
 check('Importing exported data restores the saved independent coefficients and model',
   await cubic.getAttribute('aria-pressed')==='true'&&(await exported()).fingerprint===edited.fingerprint);
 await page.locator('.scenario-files summary').click();
 await page.getByRole('button',{name:'Сбросить сценарий',exact:true}).click();await ready();
 check('Reset restores the cubic baseline across the whole model',(await exported()).fingerprint===base.fingerprint);
 await importConfig(table.config);
 check('A table export imports back into the table scenario',
   await special.getAttribute('aria-pressed')==='true'&&(await exported()).fingerprint===table.fingerprint);
 await cubic.click();await ready();
 check('Switching back restores the cubic baseline and its characteristic indices',
   (await exported()).fingerprint===base.fingerprint &&
   base.profile_indices.map(i=>i+1).join(' ')==='1 2 3 4 5 6 8 9 10 11 12');
 check('No uncaught browser errors',errors.length===0);
 await fs.writeFile(path.join(output,'metrics.json'),JSON.stringify({state_departures:deviations,factor_departures:factors,crops},null,2));
}catch(e){await page.screenshot({path:path.join(output,'failure.png')});throw e;}
finally{await fs.writeFile(path.join(output,'checks.json'),JSON.stringify({url,checks,errors},null,2));await browser.close();}
console.log(JSON.stringify({passed:checks.length,url}));
