'use strict';
const $ = key => document.getElementById(key);
const rows = JSON.parse($('data').textContent);
const action = {pass_example:'Pass',hold:'Hold',repair:'Repair',review:'Review'};
const dir = {server_request:'Request',client_response:'Response'};
const profile = {plain:'Plain',validated:'Generated Zod',strict:'Strict response'};
const verdict = {compatible_example:'Example passes',invalid_example:'Invalid origin',
                 unknown:'Policy unresolved',breaking_example:'Example breaks'};
function el(tag,cls,...children) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.append(...children);
  return node;
}
const para = text => el('p','',text);
function link(title,url) {
  const a=el('a','',title); a.href=url; return a;
}
function table(cols,data) {
  const head=el('tr','',...cols.map(c=>el('th','',c)));
  const body=data.map(row=>el('tr','',...row.map(cell=>el('td','',cell))));
  const box=el('div','scroll',el('table','',el('thead','',head),el('tbody','',...body)));
  box.tabIndex=0;
  return box;
}
function title(row) {
  const s=row.name.replace(/^\d+-/,'').replaceAll('-',' ');
  return (s.charAt(0).toUpperCase()+s.slice(1)).replace(/\bjs\b/i,'JS');
}
function filterRows() {
  const query=$('search').value.trim().toLowerCase();
  const f=$('filter').value;
  return rows.filter(r => {
    const d=r.decision;
    const conditions={request:d.affected.includes('server_request'),response:d.affected.includes('client_response'),
      sdk:r.runtime.length,rollback:r.rollback.length,gaps:r.gaps.length};
    return (f==='all'||r.action===f||Object.hasOwn(conditions,f)&&conditions[f]) &&
      [r.name,title(r),d.operation,r.versions.previous.path,r.versions.proposed.path,
       ...[...r.wire,...r.runtime,...r.invalid,...r.rollback].map(x=>x.path),
       ...r.warnings.map(x=>x.id)].some(x=>x.toLowerCase().includes(query));
  });
}
let selected;
function queue(list) {
  $('count').textContent=list.length+' of '+rows.length;
  $('empty').hidden=list.length!==0;
  $('queue').replaceChildren(...list.map(r=>{
    const a=link(el('small','',r.id.replace(/^0/,'')),'#p'+r.id);
    a.append(el('b','',title(r)),el('span',r.action,action[r.action]));
    if (r===selected) a.setAttribute('aria-current','page');
    a.onclick=ev=>{
      if (ev.metaKey||ev.ctrlKey||ev.shiftKey) return;
      ev.preventDefault();
      if (location.hash!==a.hash) history.pushState(null,'',a.hash);
      select(r,true);
    };
    return a;
  }));
  revealSelection();
}
function revealSelection() {
  const current=$('queue').querySelector('[aria-current]');
  if (current && innerWidth<=850) {
    const left=current.getBoundingClientRect().left-$('queue').getBoundingClientRect().left;
    $('queue').scrollLeft+=left-4;
  }
}
function select(row,focus=false) {
  selected=row;
  queue(filterRows());
  $('detail').replaceChildren();
  if (!row) return;
  document.title=title(row)+' · API compatibility review';
  render(row);
  if (focus) {
    $('detail').focus({preventScroll:true});
    if (innerWidth<=850) $('detail').scrollIntoView();
    else scrollTo(0,0);
  }
}
function changed() {
  const list=filterRows();
  if (list.includes(selected)) queue(list);
  else {
    if (list.length) history.replaceState(null,'','#p'+list[0].id);
    select(list[0]);
  }
}
function clearFilters() {
  $('search').value=''; $('filter').value='all';
}
$('filter').onchange=changed;
$('search').oninput=changed;
$('reset').onclick=()=>{clearFilters();changed();$('search').focus();};
function jump() {
  const [,id,section]=location.hash.match(/^#p(\d+)(?:-(\w+))?$/)||[];
  if (location.hash==='#packets') {
    $('search').focus();return;
  }
  const row=rows.find(r=>r.id===id)||rows[0];
  if (!filterRows().includes(row)) clearFilters();
  if (row!==selected) select(row);
  if (section) $('p'+row.id+'-'+section)?.scrollIntoView();
  else scrollTo(0,0);
}
function render(r) {
  const main=$('detail'),d=r.decision,v=r.versions,ev=r.evidence;
  const prefix='p'+r.id+'-';
  const folder='cases/'+r.id+'/';
  const list=link('Packets','#packets');list.id='toList';
  main.append(el('div','split',el('div','cap','Packet '+r.id+'  /  ',el('code','',d.operation)),list),
    el('div','title',el('h1','',title(r)),el('span','flag '+r.action,action[r.action])),
    el('div','line',el('code','','POST '+v.proposed.path),
    v.previous.version+' → '+v.proposed.version,el('strong','',verdict[d.status]),
    r.complete?'All tools observed':'Evidence gaps'));
  const links=el('nav','');links.id='sections';links.setAttribute('aria-label','Report sections');
  for (const [s,text] of [['wire','Wire checks'],['clients','Clients'],['rollout','Rollout'],['proof','Evidence']]) {
    links.append(link(text,'#'+prefix+s));
  }
  main.append(links);
  function section(key,name) {
    const node=el('section','');node.id=prefix+key;
    if (name) node.append(el('h2','',name));main.append(node);return node;
  }
  const wire=section('wire');
  function note(where,label,desc,cls='') {
    const node=el('div','issue '+cls,el('h3','',label),para(desc));where.append(node);
    return node;
  }
  if (r.gaps.length) note(wire,'Evidence gaps',r.gaps.join(' · '),'review');
  if (r.rollback.length) {
    const reverse=r.rollback.map(w=>dir[w.direction]+' '+(w.path||'/')).join(' · ');
    wire.append(el('p','links',link('Rollback breaks · '+reverse,'#'+prefix+'rollout')));
  }
  for (const x of r.invalid) note(wire,'Invalid '+x.origin.replace('_',' ')+' · '+(x.path||'/'),x.reason);
  for (const p of r.policy) note(wire,'Owner decision',p,'review');
  function endpoint(key,label) {
    const ok=d.checks[key];
    return el('div','',el('small','',label),el('b',ok?'good':'bad',ok?'✓ Accepted':'× Rejected'));
  }
  function path(name,from,to) {
    return el('div','trace',endpoint(from,name[0]),el('span','arrow','→'),endpoint(to,name[1]));
  }
  wire.append(el('div','direction',
    path(['Previous request','Proposed server'],'old_request','new_request'),
    path(['Proposed response','Previous contract'],'new_response','old_response')));
  function witness(where,w,back=false) {
    const node=note(where,(back?'Rollback · ':'')+dir[w.direction]+' · '+(w.path||'/')+' · '+w.rule,w.reason);
    node.append(el('div','pair',
      el('div','',el('small','','Failing example'),el('pre','',w.witness)),
      el('div','',el('small','','Passing control'),el('pre','',w.control??'No local control found'))),
      el('p','sub',w.reduction==='bounded'?'Reduction limit reached':'No single deletion preserves this failure and a valid producer.'),
      para(w.migration));
  }
  for (const w of r.wire) witness(wire,w);
  const sample=el('details','sample',el('summary','','Original request and reply'),
    el('small','','Request'),el('pre','',r.sample.request),el('small','','Response'),el('pre','',r.sample.response));
  sample.open=!r.wire.length;wire.append(sample);
  const clients=section('clients','Client behavior');
  const records=[...(ev.sdk.observations??[]),...Object.values(ev.clients??{}).flatMap(c=>c.observations??[])];
  const describe=o=>Object.hasOwn(profile,o.profile)?profile[o.profile]:o.profile;
  if (r.invalid.length) clients.append(para('The origin is invalid. These captures cannot establish a client regression.'));
  if (!records.length) clients.append(para('No SDK replay available.'));
  if (records.length) {
    const status=(o,n)=>{
      const obs=o[n];
      const f=r.runtime.find(x=>x.side===o.side&&x.profile===o.profile&&x.boundary===n);
      const t=f?.problem||obs?.outcome||'unavailable';
      return el('span',f?'bad':t==='rejected'?'review':'',t+(obs?.isolated?' (isolated)':''));
    };
    clients.append(table(['Build','Profile','Request','Response'],
      records.map(o=>[o.side,describe(o),status(o,'request'),status(o,'response')])));
    for (const o of records) {
      if (o.direct?.body && o.direct.body!==o.response.body) {
        note(clients,'Direct generated parser · '+o.side,
          'The parser returns '+o.direct.body+'. The SDK returns '+o.response.body+'.','note');
      }
    }
    if (ev.sdk.typeChecks) {
      const typed=el('details','',el('summary','','TypeScript request compilation'));
      for (const [side,check] of Object.entries(ev.sdk.typeChecks)) {
        typed.append(para(side+' · '+check.outcome));
        for (const issue of check.diagnostics)typed.append(el('pre','','TS'+issue.code+' · '+issue.message));
      }
      clients.append(typed);
    }
    if(records.some(o=>o.response?.isolated)) clients.append(el('p','sub','Isolated means the request failed preflight. The response was replayed separately.'));
    const grouped=new Map();
    for (const [index,f] of r.runtime.entries()) {
      const k=JSON.stringify([f.boundary,f.path,f.problem,f.reason,f.received,f.migration,r.reproductions[index]]);
      if(!grouped.has(k)) grouped.set(k,[]);
      grouped.get(k).push(f);
    }
    for (const items of grouped.values()) {
      const f=items[0];
      const proof=r.reproductions[r.runtime.indexOf(f)];
      const problem=note(clients,'Observed '+f.boundary+' · '+f.problem+' '+(f.path||'/'),f.reason);
      problem.append(el('p','sub',items.map(item=>item.side+' '+item.profile).join(' · ')));
      if(f.problem==='altered') {
        const received=records.find(o=>o.side===f.side&&o.profile===f.profile)[f.boundary];
        problem.append(el('div','pair changed',el('div','',el('small','','Wire'),el('pre','',r.sample[f.boundary])),
          el('div','',el('small','','Altered by SDK'),el('pre','',received.body))));
      }
      if (f.problem==='rejected') problem.append(el('small','','Rejected input'),el('pre','',f.witness));
      problem.append(el('p','sub',proof.explanation+' Checked '+proof.checked+' deletions.'));
      for (const [key,label] of [['controls','Passing control'],['smaller','Smaller failure']]) {
        for(const name of proof[key]) {
          const target=rows.find(x=>x.name===name);
          if(target) problem.append(el('p','links',label,link(name,'#p'+target.id)));
        }
      }
      problem.append(para(f.migration));
    }
    const detail=el('details','',el('summary','','Inspect client captures and source hashes'));
    for (const o of records) {
      const node=el('div','sdk',el('h3','',o.side+' · '+describe(o)));
      if (o.unavailable) node.append(para(o.unavailable));
      else {
        for (const k of ['request','response']) {
          const x=o[k];
          node.append(el('small','',k+' · '+(x?.outcome??'missing')),
            el('pre','',x?.body??x?.issues?.map(i=>i.message).join('\n')??'Missing capture'));
        }
        node.append(el('p','sub','SHA-256 '+o.sourceHash));
      }
      detail.append(node);
    }
    clients.append(detail);
  }
  const rollout=section('rollout','Deployment order');
  rollout.append(para('Contract checks for the same packet. A passing row can still have a client failure.'));
  rollout.append(table(['Client','Server','Same packet','Break'],r.deployments.map(w=>
    [w.client,w.server,verdict[w.status],w.affected.map(k=>dir[k]).join(' + ')||'—'])));
  note(rollout,'Rollout',r.rollout.forward,'note');
  for (const w of r.rollback) witness(rollout,w,true);
  note(rollout,'Rollback',r.rollout.rollback,'note');
  const proof=section('proof','Evidence');
  for(const w of r.warnings) {
    const warning=note(proof,(w.level===3?'Structural error':'Structural warning')+' · '+w.id,w.text,'review');
    if(w.location?.path)warning.append(el('p','sub',w.location.path+' · '+d.operation));
    if (w.related?.length) {
      const more=el('p','links','Related witnesses');
      for(const n of w.related) {
        const item=rows.find(x=>x.name===n);
        if(item) more.append(link(n,'#p'+item.id));
      }
      warning.append(more);
    } else warning.append(para(w.next));
  }
  const tools=[['Python',r.environment.python],['jsonschema',r.environment.jsonschema],
    ['oasdiff',ev.diff.version??ev.diff.status],['openapi-core',ev.http.version??ev.http.status],
    ...Object.entries(ev.sdk.versions??{'SDK':ev.sdk.status})];
  for(const [name,c] of Object.entries(ev.clients??{})) {
    tools.push([name,c.versions?c.versions.previous+' → '+c.versions.proposed:c.status]);
  }
  proof.append(table(['Tool','Version or status'],tools),el('p','sub','Input SHA-256 '+r.input));
  if(ev.http.checks) proof.append(el('p','sub','Prepared HTTP · '+Object.entries(ev.http.checks)
    .map(([k,b])=>k+' '+(b?'✓':'×')).join('  ')));
  const files=el('p','links');
  for (const [file,name] of [['previous','Previous'],['proposed','Proposed'],['sample','Sample'],['report','Report JSON'],['evidence','Tool output']]) {
    files.append(link(name,folder+file+'.json'));
  }
  const cmd='api-review review '+folder.slice(0,-1)+' --evidence '+folder+'evidence.json';
  const copy=el('button','','Copy command');copy.id='copy';
  const code=el('pre','',cmd);
  const message=el('div','');message.id='copyStatus';message.setAttribute('role','status');
  copy.onclick=async()=>{
    try{await navigator.clipboard.writeText(cmd);message.textContent='Command copied.';}
    catch{const range=document.createRange();range.selectNodeContents(code);
      getSelection().removeAllRanges();getSelection().addRange(range);
      message.textContent='Command selected. Copy it with your keyboard.';}
  };
  proof.append(files,el('div','split',el('h3','','Replay this single packet'),copy),code,message,
    el('h3','','Verify the collection and linked controls'),
    para('Run both commands from the review folder. The collection check reproduces cross-packet evidence from the saved captures.'),
    el('pre','',r.complete&&rows.every(x=>x.complete)?'api-review verify . --require-evidence':'api-review verify .'));
  main.append(el('footer','','Only this example and the listed builds were checked. Release decisions remain with the owner.'));
}
window.addEventListener('hashchange',jump);
window.addEventListener('resize',revealSelection);
jump();
