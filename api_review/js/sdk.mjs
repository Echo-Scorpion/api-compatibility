// Invoked from a disposable directory. The only transport is an injected mock.
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';

globalThis.fetch = async () => { throw new Error('Remote fetch is disabled'); };
const { createClient } = await import('@hey-api/openapi-ts');
const { default: ts } = await import('typescript');
const { z } = await import('zod');
const require = createRequire(import.meta.url);
const { docs, tasks } = JSON.parse(fs.readFileSync(0, 'utf8'));
const versions = { node: process.version };
for (const pkg of ['@hey-api/openapi-ts', 'typescript', 'zod']) {
  const file = path.resolve('../../node_modules', pkg, 'package.json');
  versions[pkg] = JSON.parse(fs.readFileSync(file, 'utf8')).version;
}
function treeHash(directory) {
  const hash = createHash('sha256');
  for (const file of fs.readdirSync(directory, {recursive: true}).filter(f => f.endsWith('.ts')).sort()) {
    hash.update(file.replaceAll('\\','/')).update('\0');
    hash.update(fs.readFileSync(path.join(directory, file))).update('\0');
  }
  return hash.digest('hex');
}
const units = new Map();
for (const [key, doc] of Object.entries(docs)) {
  if (!/^[0-9a-f]{64}$/.test(key)) throw new Error('Unexpected input identity');
  const input = './schema-' + units.size + '.json';
  if (createHash('sha256').update(doc).digest('hex') !== key) throw new Error('Contract changed');
  fs.writeFileSync(input, doc);
  for (const mode of ['plain','validated']) {
    const dir = 'gen/' + units.size;
    const config = { input, output: './' + dir, telemetry: false };
    if (mode === 'validated') {
      config.plugins = ['@hey-api/client-fetch', '@hey-api/typescript', 'zod',
                        {name:'@hey-api/sdk',validator:'zod'}];
    }
    await createClient(config);
    units.set(key + mode, {dir, hash: treeHash(dir)});
  }
}
const entry = [...units.values()].map(({dir}) => dir + '/sdk.gen.ts');
// Type-check the unchanged literal in each client separately. Never execute these files.
const probes = new Map();
for (const task of tasks) {
  task.typeChecks = {};
  for (const [index,side] of ['previous','proposed'].entries()) {
    const unit = units.get(task.documents[index] + 'plain');
    const file = 'gen/probe-' + task.i + '-' + side + '.ts';
    const src = "import * as client from './" + path.basename(unit.dir) + "/sdk.gen.js';\n"
      + 'client[' + JSON.stringify(task.operation) + ']({body:' + task.request + '});';
    fs.writeFileSync(file,src);
    entry.push(file);
    const check = {outcome:'compiled', diagnostics:[]};
    task.typeChecks[side] = check;
    probes.set(path.resolve(file),check);
  }
}
const program = ts.createProgram(entry, {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  moduleResolution: ts.ModuleResolutionKind.Node10,
  esModuleInterop: true, skipLibCheck: true, strict: true,
  rootDir: 'gen', outDir: 'out', noEmitOnError: false,
});
const errors=[];
for (const diag of ts.getPreEmitDiagnostics(program)) {
  const probe = diag.file && probes.get(path.resolve(diag.file.fileName));
  const message = ts.flattenDiagnosticMessageText(diag.messageText,' ').replaceAll(process.cwd(),'.');
  if (!probe) errors.push(message);
  else {
    probe.outcome='diagnostic';
    probe.diagnostics.push({code:diag.code,message:message.slice(0,500)});
  }
}
if (errors.length) throw new Error(errors.slice(0,3).join(' | '));
const result = program.emit();
if (result.emitSkipped || result.diagnostics.length) {
  throw new Error(result.diagnostics.slice(0,3).map(d =>
    ts.flattenDiagnosticMessageText(d.messageText, ' ')).join(' | ') || 'TypeScript compilation failed');
}

function issue(error) {
  if (!Array.isArray(error?.issues)) throw error;
  return error.issues.map(i => ({code:i.code, path:i.path, keys:i.keys ?? [], message:i.message}));
}
function strictTop(model) {
  if (typeof model.strict === 'function') return model.strict();
  if (model.options && model.options.every(x => typeof x.strict === 'function')) {
    return z.union(model.options.map(x => x.strict()));
  }
  throw new Error('Strict object profile does not cover this response');
}
async function run(task, side, profile) {
  const key = task.documents[side === 'previous' ? 0 : 1];
  const unit = units.get(key + (profile === 'plain' ? 'plain' : 'validated'));
  const base = './out/' + path.basename(unit.dir) + '/';
  const sdk = require(base + 'sdk.gen.js');
  const name = task.operation;
  if (!Object.hasOwn(sdk,name) || typeof sdk[name] !== 'function') {
    throw new Error('No generated SDK function for this operationId');
  }
  const opts = {
    baseUrl: 'https://fictional.invalid', body: JSON.parse(task.request), throwOnError: true,
  };
  let direct;
  if (profile !== 'plain') {
    const model = require(base + 'zod.gen.js')['z' + name[0].toUpperCase() + name.slice(1) + 'Response'];
    if (!model) throw new Error('Missing generated response schema');
    if (profile === 'strict') {
      const closed = strictTop(model);
      opts.responseValidator = value => closed.parseAsync(value);
    } else {
      const parsed = await model.safeParseAsync(JSON.parse(task.response));
      direct=parsed.success ? {outcome:'accepted',body:JSON.stringify(parsed.data)}
                            : {outcome:'rejected',issues:issue(parsed.error)};
    }
  }
  let sent = null;
  opts.fetch = async req => {
    sent = {method:req.method,path:new URL(req.url).pathname,body:await req.text()};
    return new Response(task.response, {status:200, headers:{'content-type':'application/json'}});
  };
  let request, response;
  async function invoke(isolated) {
    try {
      const result=await sdk[name](isolated ? {...opts,requestValidator:async () => {}} : opts);
      if (!sent || result.response?.status !== 200) throw new Error('Replay missed the mock');
      response = {outcome:'accepted', body:JSON.stringify(result.data), isolated};
    } catch (error) {
      if (!sent && !isolated) {
        request = {outcome:'rejected', issues:issue(error)};
        // Keep the isolated 200 replay visible even when the request never left the SDK.
        await invoke(true);
      } else {
        if (!sent) throw error;
        response = {outcome:'rejected', issues:issue(error), isolated};
      }
    }
  }
  await invoke(false);
  request ??= {outcome:'sent', ...sent};
  return {side,profile,sourceHash:unit.hash,request,response,direct};
}

const cases = [];
for (const task of tasks) {
  const observations = [];
  for (const side of ['previous','proposed']) {
    for (const profile of ['plain','validated','strict']) {
      try {
        observations.push(await run(task,side,profile));
      } catch (e) {
        observations.push({side,profile,unavailable:String(e.message).split('\n')[0].slice(0,200)});
      }
    }
  }
  cases.push({i:task.i,input:task.input,documents:task.documents,status:'observed',
      typeChecks:task.typeChecks,observations});
}
fs.writeFileSync('observed.json', JSON.stringify({versions,cases}));
