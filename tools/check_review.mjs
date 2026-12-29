// A local browser rehearsal for the shipped fictional examples, using visible controls.
import assert from 'node:assert/strict';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { mkdirSync } from 'node:fs';
import { chromium } from 'playwright-core';

const [folder, screens] = process.argv.slice(2);
const start = {headless:true, args:['--disable-background-networking','--disable-component-update']};
const browser = process.env.REVIEW_BROWSER
  ? await chromium.launch({...start,executablePath:process.env.REVIEW_BROWSER})
  : await chromium.launch({...start,channel:'msedge'}).catch(()=>
    chromium.launch({...start,channel:'chrome'}).catch(()=>chromium.launch(start)));
const errors=[];
const attempts=[];
try {
  const page=await browser.newPage({viewport:{width:1390,height:940},reducedMotion:'reduce'});
  page.setDefaultTimeout(10000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(/^https?:/.test(r.url()))attempts.push(r.url());});
  await page.route(/^https?:/,r=>r.abort());
  const source=pathToFileURL(resolve(folder,'index.html')).href;
  const search=page.getByRole('searchbox');
  const top=page.getByRole('heading',{level:1});
  const packet=t=>page.getByRole('link',{name:t});
  async function shot(name) {
    if (!screens) return;
    mkdirSync(screens,{recursive:true});
    await page.screenshot({path:resolve(screens,name+'.png')});
  }
  async function fit() {
    const metrics=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);
    assert.ok(metrics[0]<=metrics[1],metrics.join(' > '));
  }
  await page.goto(source);
  assert.equal(await top.innerText(),'New required field');
  await fit();
  await shot('request');
  await search.focus();
  await search.fill('not a packet');
  assert.equal(await top.count(),0);
  await page.getByRole('button',{name:'Clear filters'}).click();
  assert.equal(await search.evaluate(x=>x===document.activeElement),true);
  await search.fill('strict');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(()=>document.activeElement.textContent.includes('Strict old client')),true);
  assert.equal(await page.evaluate(()=>getComputedStyle(document.activeElement).outlineStyle),'solid');
  await page.keyboard.press('Enter');
  assert.equal(await top.innerText(),'Strict old client');
  await page.getByText('No single deletion',{exact:false}).waitFor();
  assert.ok((await page.locator('main').innerText()).includes('"zone":"red"'));
  await page.reload();
  await page.getByRole('heading',{name:'Strict old client'}).waitFor();
  await shot('response');
  await packet('Clients').click();
  await page.getByText('Every valid single deletion passed',{exact:false}).waitFor();
  assert.equal(await page.getByRole('link',{name:'12-zone-absent'}).getAttribute('href'),'#p012');
  assert.ok((await page.locator('main').innerText()).includes('api-review verify . --require-evidence'));
  await page.getByText('Inspect client captures and source hashes').click();
  assert.ok((await page.locator('main').innerText()).includes('Unrecognized key'));
  await page.goBack();
  await page.getByRole('combobox').selectOption('sdk');
  await packet('JS integer loss').click();
  const text=await page.locator('main').innerText();
  for(const n of ['9007199254740993','9007199254740992','altered','rejected']) assert.ok(text.includes(n),n);
  await packet('Clients').click();
  await shot('loss');
  await page.getByRole('combobox').selectOption('rollback');
  await search.fill('/lot');
  await packet('Client first lot').click();
  const lot=await page.locator('main').innerText();
  assert.ok(lot.includes('Rollback breaks · Request /lot')&&lot.includes('Contract checks'));
  await search.fill('');
  await page.getByRole('combobox').selectOption('all');
  await packet('Zone absent').click();
  await page.getByRole('link',{name:'05-strict-old-client'}).click();
  await page.waitForURL(url=>url.hash==='#p005');
  await page.getByRole('heading',{name:'Strict old client'}).waitFor();
  await page.getByRole('link',{name:'12-zone-absent'}).click();
  await page.getByRole('heading',{name:'Zone absent'}).waitFor();
  await page.goBack();
  await page.getByRole('heading',{name:'Strict old client'}).waitFor();
  const low=await page.evaluate(()=>{
    function lum(c){
      const [r,g,b]=c.match(/[\d.]+/g).slice(0,3).map(v=>Number(v)/255)
        .map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
      return r*.2126+g*.7152+b*.0722;
    }
    const failures=[];
    for(const element of document.body.querySelectorAll('*')){
      if(!element.getClientRects().length||!Array.from(element.childNodes).some(n=>n.nodeType===3&&n.data.trim()))continue;
      let parent=element;
      while(parent&&getComputedStyle(parent).backgroundColor==='rgba(0, 0, 0, 0)')parent=parent.parentElement;
      const fg=lum(getComputedStyle(element).color);
      const bg=parent?lum(getComputedStyle(parent).backgroundColor):1;
      const ratio=(Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
      if(ratio<4.5)failures.push([element.textContent.slice(0,20),ratio.toFixed(2)]);
    }
    return failures;
  });
  assert.deepEqual(low,[]);
  for(const width of [920,820,390,320]){
    await page.setViewportSize({width,height:845});
    await page.evaluate(()=>scrollTo(0,0));
    await fit();
    if(width<=850){
      const visible=await page.evaluate(async()=>{
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        const queue=document.getElementById('queue');
        const box=queue.getBoundingClientRect();
        const current=queue.querySelector('[aria-current="page"]').getBoundingClientRect();
        return current.left>=box.left-1&&current.right<=box.right+1;
      });
      assert.ok(visible,'Selected packet is offscreen at '+width+'px');
    }
    if(width===390)await shot('narrow');
    if(width===320){
      await search.fill('previewOrder');
      await packet('Two directions').click();
      assert.equal(await top.innerText(),'Two directions');
      await fit();
      await packet('Packets').first().click();
      assert.equal(await search.evaluate(x=>x===document.activeElement),true);
    }
  }
  assert.deepEqual(errors,[]);
  assert.deepEqual(attempts,[]);
  console.log(JSON.stringify({browser:browser.version(),widths:[1390,920,820,390,320],
    keyboard:true,comparison:true,controls:true,selectedVisible:true,reload:true,contrastFailures:low,errors,attempts}));
} catch(e) {
  console.error(errors);
  throw e;
} finally {await browser.close();}
