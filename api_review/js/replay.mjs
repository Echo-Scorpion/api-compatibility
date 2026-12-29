// Independent browser consumer of fictional inventory data. No expected traces enter this process.
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { buildSync } from 'esbuild';
import { chromium } from 'playwright-core';

const require = createRequire(import.meta.url);
const { controls, seeds } = JSON.parse(readFileSync(0, 'utf8'));
function browserClient(React, createRoot, flushSync) {
  const mount = document.querySelector('main');
  const root = createRoot(mount);
  const commits = [];
  const frames = [];
  let step;
  function read() {
    const value = key => mount.querySelector('[data-' + key + ']').textContent;
    return [step, ...['key', 'state', 'revision', 'available'].map(value)];
  }
  function Stock({current}) {
    React.useLayoutEffect(() => { commits.push(read()); });
    return React.createElement('article', null, ...Object.entries(current).map(([key, value]) =>
      React.createElement('span', {key, ['data-' + key]: ''}, value)));
  }
  function render(current) {
    flushSync(() => root.render(React.createElement(Stock, {current})));
  }
  function rowValue(row, mode) {
    if (!row || typeof row !== 'object' ||
        (mode !== 'accept-extra' && Object.keys(row).some(
          key => !['part','revision','on_hand','held','bin'].includes(key))) ||
        typeof row.part !== 'string' || typeof row.revision !== 'string' ||
        !/^(0|[1-9][0-9]*)$/.test(row.revision) ||
        typeof row.on_hand !== 'string' || !/^[0-9]+[.][0-9]{2}$/.test(row.on_hand) ||
        !Number.isSafeInteger(row.held) || row.held < 0 ||
        ('bin' in row && row.bin !== null && typeof row.bin !== 'string')) return null;
    const presence = !('bin' in row) ? 'omitted' : row.bin === null ? 'null' : 'value';
    const cents = BigInt(row.on_hand.replace('.', '')) - BigInt(row.held) * 100n;
    const amount = cents < 0n ? -cents : cents;
    const whole = amount / 100n;
    const fraction = String(amount % 100n).padStart(2,'0');
    const available = (cents < 0n ? '-' : '') + whole + (fraction === '00' ? '' : '.' + fraction);
    return {part:row.part, presence, available, revision:BigInt(row.revision).toString()};
  }
  function columnCodec(row) {
    const tag = !('bin' in row) ? 0 : row.bin === null ? 1 : 2;
    const bytes = JSON.stringify([1,row.part,row.on_hand,row.held,row.revision,tag,row.bin ?? '']);
    const [version,part,on_hand,held,revision,presence,bin] = JSON.parse(bytes);
    if (version !== 1 || ![0,1,2].includes(presence)) throw Error('Unknown row format');
    return {part,on_hand,held,revision,...(presence ? {bin:presence === 1 ? null : bin} : {})};
  }
  function stage(name, inputs) {
    const decoded = Object.fromEntries(Object.entries(inputs).map(([k,row]) =>
      [k, name === 'columns-v1' ? columnCodec(row) : JSON.parse(JSON.stringify(row))]));
    const {initial, other, current} = decoded;
    if (name === 'round-revision') current.revision = String(Number(current.revision));
    if (name === 'missing-as-null') initial.bin = null;
    if (name === 'null-as-missing') delete current.bin;
    if (name === 'wrong-held') current.held += 1;
    const value = row => {
      const v = rowValue(row,name);
      if (v && name === 'wrong-available' && row === current) v.available = String(row.held);
      return v;
    };
    const values = Object.fromEntries(Object.entries(decoded).map(([k,row]) => [k,value(row)]));
    // One committed record per key. An interrupted stage does not advance the checkpoint.
    localStorage.setItem('committed/' + name, JSON.stringify(initial));
    localStorage.setItem('pending/' + name, JSON.stringify(current));
    if (name === 'torn-write') {
      localStorage.setItem('committed/' + name, JSON.stringify({...initial,revision:current.revision}));
    }
    return {decoded,values,value,initial,other,current};
  }
  const visible = (key,state,v) => ({key,state,revision:v?.revision ?? '',available:v?.available ?? ''});
  window.exercise = async (name, inputs) => {
    commits.length = frames.length = 0;
    const {decoded,values,value,initial,other,current} = stage(name,inputs);
    let selected;
    let model;
    function select(key, generation) {
      selected = {key,generation};
      model = visible(key,'loading');
    }
    function deliver(key, generation, row, kind = 'reply') {
      const same = key === selected.key && generation === selected.generation;
      if (!same && !(
        (name === 'accept-same-key' && key === selected.key && kind === 'reply') ||
        (name === 'accept-wrong-key' && key !== selected.key && kind === 'reply') ||
        (name === 'late-error' && kind === 'error') ||
        (name === 'late-cleanup' && kind === 'cleanup' && generation === 2) ||
        (name === 'cleanup' && kind === 'cleanup' && generation === 3)
      )) return;
      const rightItem = row && row.part === (key === 'A' ? '0007' : '0008');
      const v = row && (name === 'wrong-item' || rightItem) ? value(row) : null;
      model = visible(selected.key, kind !== 'reply' ? kind : v ? 'current' : 'incompatible', v);
    }
    const schedule = [
      ['select A1', () => select('A',1)],
      ['A1 reply', () => deliver('A',1,initial)],
      ['refresh A2', () => select('A',2)],
      ['select B3', () => select('B',3)],
      ['return A4', () => {
        select('A',4);
        // Control for a transient stale commit corrected before the next frame.
        if (name === 'flash-cached') render(visible('A','current',values.initial));
      }],
      ['B3 cleanup', () => deliver('B',3,null,'cleanup')],
      ['A2 late reply', () => deliver('A',2,initial)],
      ['A4 reply', () => deliver('A',4,current)],
      ['B3 late reply', () => deliver('B',3,other)],
      ['B3 late failure', () => deliver('B',3,null,'error')],
      ['A2 late cleanup', () => deliver('A',2,null,'cleanup')],
      ['A5 incompatible', () => {select('A',5); deliver('A',5,{...current,zone:'N'});}],
      ['recover A6', () => {select('A',6); deliver('A',6,current);}],
      ['A7 wrong item', () => {select('A',7); deliver('A',7,other);}],
      ['recover A8', () => {select('A',8); deliver('A',8,current);}],
      ['access revoked', () => {
        selected = {key:'A',generation:9};
        if (name !== 'retain-revoked') model = visible('A','revoked');
      }]
    ];
    for (const [nameOfStep,update] of schedule) {
      step = nameOfStep;
      update();
      render(model);
      // Fault after React's layout effect but before the next paint. Restore after one frame.
      const flash = name === 'stale-frame' && step === 'return A4';
      const number = mount.querySelector('[data-available]');
      if (flash) number.textContent = values.initial.available;
      await new Promise(resolve => requestAnimationFrame(() => { frames.push(read()); resolve(); }));
      if (flash) await new Promise(resolve => requestAnimationFrame(() => {
        number.textContent = model.available;
        resolve();
      }));
    }
    return {decoded,values,commits,frames};
  };
  window.reapply = name => {
    const key = 'committed/' + name;
    const interrupted = JSON.parse(localStorage.getItem(key));
    const pending = JSON.parse(localStorage.getItem('pending/' + name));
    if (name === 'mixed-restoration') pending.on_hand = interrupted.on_hand;
    localStorage.setItem(key, JSON.stringify(pending));
    localStorage.removeItem('pending/' + name);
    return interrupted;
  };
  window.reopen = async (name,interrupted) => {
    commits.length = frames.length = 0;
    let restored;
    const view = granted => {
      if (!granted && name !== 'restart-revoked') return visible('A','revoked');
      restored = JSON.parse(localStorage.getItem('committed/' + name));
      const v = rowValue(restored,name);
      return visible('A',v ? 'current' : 'incompatible',v);
    };
    const sample = () => new Promise(resolve=>requestAnimationFrame(()=>{
      frames.push(read());resolve();
    }));
    // The last live event revoked access. Simulate an explicit regrant only
    // after sampling the first restart commit and animation frame.
    step = 'restart without access';
    render(view(false));
    await sample();
    step = 'restart';
    const model=view(true);
    const stale=visible('A','current',rowValue(interrupted,name));
    if (name === 'restart-cached') render(stale);
    render(model);
    const paint = value => {
      for(const key of ['revision','available']) {
        mount.querySelector('[data-'+key+']').textContent=value[key];
      }
    };
    if (name === 'restart-frame') paint(stale);
    await sample();
    if (name === 'restart-frame') await new Promise(resolve=>requestAnimationFrame(()=>{
      paint(model);resolve();
    }));
    return {restored,reopened:read(),restart_commits:commits,restart_frames:frames};
  };
}
const source = [
  "import React from 'react';",
  "import {createRoot} from 'react-dom/client';",
  "import {flushSync} from 'react-dom';",
  '(' + browserClient.toString() + ')(React, createRoot, flushSync);'
].join('\n');
const bundle = buildSync({
  stdin: {contents: source, resolveDir: process.cwd()},
  write: false, bundle: true, platform:'browser', define:{'process.env.NODE_ENV':'"production"'}
}).outputFiles[0].text;
const start = { headless:true, args:['--disable-background-networking','--disable-component-update'] };
const browser = process.env.REVIEW_BROWSER
  ? await chromium.launch({...start, executablePath: process.env.REVIEW_BROWSER})
  : await chromium.launch({...start, channel:'msedge'}).catch(() =>
      chromium.launch({...start, channel:'chrome'}).catch(() => chromium.launch(start)));
try {
  const page = await browser.newPage({serviceWorkers:'block'});
  const home = 'https://fictional.invalid/';
  await page.route('**/*', route => route.request().url() === home
    ? route.fulfill({contentType:'text/html',body:'<!doctype html><main></main>'}) : route.abort());
  const startPage = async () => {
    await page.goto(home);
    await page.addScriptTag({content:bundle});
  };
  await startPage();
  const runs = {};
  for (const name of [...Object.keys(controls), ...seeds]) {
    runs[name] = await page.evaluate(([k,v]) => window.exercise(k,v), [name,controls[name] ?? controls.json]);
  }
  await startPage();
  for (const [name,trace] of Object.entries(runs)) {
    trace.interrupted = await page.evaluate(k => window.reapply(k), name);
  }
  await startPage();
  for (const [name,trace] of Object.entries(runs)) {
    Object.assign(trace, await page.evaluate(([k,prior]) => window.reopen(k,prior),[name,trace.interrupted]));
  }
  const versions = {
    browser:browser.version(), react:require('react/package.json').version,
    playwright:require('playwright-core/package.json').version, node:process.version
  };
  writeFileSync('observed.json', JSON.stringify({versions,runs}));
} finally {
  await browser.close();
}
