'use strict';
// Optional real-model smoke test. Use a short synthetic speech sample, no personal audio.
// node scripts/verify-hyperlink.cjs <workbench checkout> <venv python> <local 0.6B model directory> <test.wav> [old asr-shim root]
// With the current shim, append [--current-shim <dir>] [--sync <disposable registry> <jobId> <cues.srt> <0,56,...> [--sound-ms=33]].
// Use only an explicitly trusted Kimodo registry and a composed single master.
const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), os = require('node:os');
const { execFileSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const args = process.argv.slice(2);
const [workbench, python, modelDir, input] = args.splice(0,4).map(p => path.resolve(p));
const current = args[0] === '--current-shim' ? path.resolve(args.splice(0,2)[1]) : undefined;
const legacy = !current && args[0] && !args[0].startsWith('--') ? path.resolve(args.shift()) : undefined;
const waveform = /^--sound-ms=\d{1,4}$/.test(args.at(-1)) ? Number(args.pop().split('=')[1]) : undefined;
const sync = args.length === 5 && args[0] === '--sync' && !legacy;
assert(!args.length || sync, 'Unexpected options');
assert(waveform===undefined || (sync && waveform<=1000));
const [,registry,jobId,srt,frames] = args;
if (sync) {
  assert.match(jobId,/^[0-9a-f]{32}$/);
  assert.match(frames,/^\d+(,\d+){1,23}$/);
  assert(srt.toLowerCase().endsWith('.srt') && fs.statSync(srt).size < 1024*1024);
}
assert(input && fs.statSync(input).size < 25 * 1024 * 1024 && input.toLowerCase().endsWith('.wav'));
const lib = path.join(workbench, 'dev-harness', 'lib');
const { releaseEnvironment } = require(path.join(lib, 'release-checks'));
const { loadServerInternals } = require(path.join(lib, 'server-internals'));
const temp = path.resolve(os.tmpdir()), root = fs.mkdtempSync(path.join(temp, 'ruyi-asr-rlink-'));
const data = path.join(root, 'data'), project = path.join(root, 'project');
const home = path.join(root, 'home'), sample = path.join(project, 'test.wav');
const components = path.join(home, '.ruyi-toolbox', 'components');
const digest = value => createHash('sha256').update(value).digest('hex');
let app;

async function verifySync(ctx, audioRef, transcript, secret) {
  const sourceFrames = frames.split(',').map(Number);
  const subtitle = path.join(project,'test.srt');
  fs.copyFileSync(srt, subtitle);
  const {hyperlink,hyperlink_select,file_read} = app.TOOL_HANDLERS;
  const captions = await file_read.handler({path:subtitle,hyperlinkAsset:true},ctx);
  assert.equal(captions.ok,true);
  const motion = await app.invokeAdaptiveMcpTool('exec','toolbox_kimodo__kimodo_status',{id:jobId},ctx);
  assert.equal(motion.ok,true, motion.code);
  const {run,digest,artifacts} = motion.rlink;
  const clips = artifacts.filter(a=>a.role==='master' && a.type==='motion.clip');
  assert.equal(clips.length,1);
  const {ref,sha256,frames:count,fps} = clips[0];
  const durationMs = transcript.timeline.durationMs;
  assert.equal(Math.round(count*1000/fps),durationMs);
  const track = 'voice-motion';
  const read = (action,params={})=>hyperlink.handler({track,action,...params},ctx);
  const save = (expectedRevision,params)=>hyperlink_select.handler({track,expectedRevision,run,digest,ref,...params},ctx);
  const layers = [{ref,atMs:125},{ref:captions.rlink.artifacts[0].ref,atMs:0,lane:'cc'},
    {ref:audioRef,atMs:0,outMs:durationMs},{ref:transcript.artifacts[0].ref,atMs:0,dependsOn:[2]}];
  const initial = await save(0,{layers});
  assert.equal(initial.revision,1, initial.code);
  const anchors = sourceFrames.map((sourceFrame,cueIndex)=>({motionIndex:0,sourceFrame,cueIndex,edge:'start'}));
  const suggestion = {mode:'anchors',cueLayer:1,anchors};
  const automatic = await read('suggest',{suggestion:{cueLayer:3}});
  assert.equal(automatic.precision,'chunk');
  const preview = await read('suggest',{revision:1,suggestion});
  assert.equal(preview.ok,true,preview.code);
  assert.equal(preview.precision,'cue');
  assert.equal(preview.maxErrorMs,0);
  assert.equal(preview.shifts.length,1);
  assert.equal(preview.shifts[0].motionSha256,sha256);
  assert.equal(preview.shifts[0].deltaMs,-125);
  assert.deepEqual(Array.from(preview.anchors,p=>p.cueMs),sourceFrames.map(n=>Math.round(n*1000/fps)));
  const varied = anchors.map((a,i)=>i===1?{...a,offsetMs:15}:a);
  const conflict = await read('suggest',{suggestion:{...suggestion,anchors:varied}});
  assert.equal(conflict.code,'rlink.timing');
  assert.equal(conflict.minimumErrorMs,8);
  const patch = {preserveLayers:true,suggestion:{...suggestion,proposalId:preview.proposalId}};
  assert.equal((await save(1,patch)).revision,2);
  assert.equal((await save(2,patch)).code,'rlink.conflict');
  assert.equal((await read('suggest',{suggestion})).affected.length,0);
  assert.equal((await read('timeline',{revision:1})).tracks[0].atMs,125);
  const view = await read('timeline',{startMs:0,endMs:durationMs});
  assert.equal(view.revision,2);
  assert.equal(view.tracks[1].cues.length,anchors.length);
  assert.equal(view.tracks[3].cues.length,transcript.timeline.segments.length);
  assert.deepEqual(Array.from(view.tracks,t=>t.atMs),[0,0,0,0]);
  assert(!JSON.stringify([view,preview,automatic]).includes(secret));
  console.log(JSON.stringify({frames:count,fps,durationMs,motionSha256:sha256,
    anchors:sourceFrames,deltaMs:preview.shifts[0].deltaMs,maxErrorMs:preview.maxErrorMs,
    decoderPrecision:automatic.precision,cuePrecision:preview.precision,revision:view.revision}));
  if (waveform!==undefined) {
    const track='waveform-only';
    const inspect=(action,options={})=>hyperlink.handler({action,track,...options},ctx);
    const write=(expectedRevision,options)=>hyperlink_select.handler({track,expectedRevision,run,digest,ref,...options},ctx);
    assert.equal((await write(0,{layers:[{ref,atMs:125},{ref:audioRef,atMs:0}]})).revision,1);
    const options={...suggestion,toleranceMs:waveform};
    const plan=await inspect('suggest',{suggestion:options});
    assert.equal(plan.precision,'energy');
    const starts=Array.from(plan.anchors,p=>p.cueMs);
    const errors=starts.map((t,i)=>t-Math.round(sourceFrames[i]*1000/fps));
    assert(errors.every(t=>Math.abs(t)<=waveform));
    const events=await inspect('suggest',{suggestion:{cueLayer:1}});
    assert.equal(events.precision,'energy');
    assert(events.items.some(i=>i.event==='sound_start'));
    assert(!events.items.some(i=>i.event.startsWith('voice_')));
    const approved={preserveLayers:true,suggestion:{...options,proposalId:plan.proposalId}};
    assert.equal((await write(1,approved)).revision,2);
    const measured=await inspect('timeline');
    assert.equal(measured.tracks.length,2);
    assert.equal(measured.tracks[1].cueCount,anchors.length);
    assert.equal(measured.tracks[1].type,'audio');
    assert.equal(measured.tracks[0].atMs,plan.shifts[0].toMs);
    assert.equal((await inspect('suggest',{suggestion:options})).affected.length,0);
    console.log(JSON.stringify({source:'PCM',precision:plan.precision,starts,errors,maxErrorMs:plan.maxErrorMs,
      deltaMs:plan.shifts[0].deltaMs,revision:measured.revision}));
  }
}

async function verify() {
  for (const dir of [data, project, components]) fs.mkdirSync(dir, { recursive: true });
  fs.copyFileSync(input, sample);
  if (sync) fs.copyFileSync(path.resolve(registry,'components','kimodo.json'),path.join(components,'kimodo.json'));
  for (const key of Object.keys(process.env)) if (/KEY|TOKEN|AUTH|SECRET|PASSWORD|CREDENTIAL/i.test(key)) delete process.env[key];
  Object.assign(process.env, releaseEnvironment(home, data), {
    RUYI_TOOLBOX_HOME: path.dirname(components), RUYI_TOOLBOX_COMPONENTS_DIR: components,
    HF_HOME: path.join(home, 'hf'), HF_HUB_OFFLINE: '1', TRANSFORMERS_OFFLINE: '1',
    RUYI_HYPERLINK: '1', RUYI_ASR_MODEL: 'qwen3-asr-0.6b', RUYI_ASR_DEVICE: 'cpu',
    OMP_NUM_THREADS: '6', PYTHONDONTWRITEBYTECODE: '1',
    TMPDIR: home, TEMP: home, TMP: home,
  });
  app = loadServerInternals(['toolboxFreePort', 'ToolboxHooks', 'readConfig', 'TOOL_HANDLERS',
    'transcribeAudioViaProvider', 'flushWorkbenchLogs','invokeAdaptiveMcpTool','killAllMcpClients']);
  const port = await app.toolboxFreePort();
  assert(port >= 1024);
  const cwd = legacy || current || path.resolve(__dirname, '..');
  execFileSync(python, ['-B', '-m', 'ruyi_asr_shim', 'register', '--port', String(port),
    '--model', 'qwen3-asr-0.6b', '--model-dir', modelDir, '--cwd', cwd],
  { cwd, windowsHide: true, timeout: 30000, stdio: 'pipe' });
  assert.ok(fs.existsSync(path.join(components, 'asr-shim.json')));
  const provider = { id: 'toolbox-asr-shim', type: 'openai-compat', label: 'Fixture ASR',
    baseUrl: 'http://127.0.0.1:' + port + '/v1', apiKey: '', model: 'qwen3-asr-0.6b',
    models: [{ id: 'qwen3-asr-0.6b', caps: ['asr'] }] };
  fs.writeFileSync(path.join(data, 'config.json'), JSON.stringify({
    privacyModeV1: 'off', credentialEncryptionV1: true, providers: [provider],toolbox:{autoDiscover:true},
    asrProviderId: provider.id, asrModel: provider.model,
    desktopMcp: { enabled: false, autodetect: false }, externalMcpServers: [],
    stewardEnabledV1: false, schedulerEnabledV1: false, autoImportMcpServers: false,
  }));
  const config = await app.readConfig();
  const ctx = { workingDir: project, config, session: { id: 'test-asr', cwd: project } };
  if (sync) ctx.session.mcpServers = ['toolbox-kimodo'];
  const audio = fs.readFileSync(sample);
  await app.ToolboxHooks.ensureForProvider(provider.id);
  const entry = app.ToolboxHooks.statusView(config).components.find(c => c.id === 'asr-shim');
  assert(entry?.owned && entry.state === 'running', 'ASR service unavailable or not owned by this test');
  const old = await app.transcribeAudioViaProvider(provider, provider.model,
    { audio, contentType: 'audio/wav', filename: 'test.wav' });
  assert.equal(old.rlink, undefined);
  assert(old.ok && old.text?.trim(), old.failure?.code || 'expected synthetic speech');
  const result = await app.TOOL_HANDLERS.audio_transcribe.handler({ path: sample }, ctx);
  assert(result.ok && result.untrusted, result.error);
  assert(result.text === old.text, 'legacy and HyperLink transcript differ');
  const r = result.rlink;
  assert.equal(r.schema, 'ruyi.hyperlink.v1');
  assert.equal(r.profile, 'asr');
  assert(r.run && r.digest && r.state === 'done', 'missing project receipt');
  assert.equal(r.sources[0].sha256, digest(audio));
  assert.equal(r.artifacts[0].sha256, digest(result.text));
  const inspection = await app.TOOL_HANDLERS.hyperlink.handler({action:'observe',run:r.run,startMs:0,endMs:1},ctx);
  if (legacy) assert.equal(inspection.code,'rlink.timing');
  else {
    assert.equal(inspection.ok,true);
    assert.equal(inspection.source,r.sources[0].sha256);
    assert.equal(inspection.transcript.sha256,r.artifacts[0].sha256);
    assert.equal(inspection.segments.length,1);
    assert.equal(inspection.segments[0].startByte,0);
    assert(!JSON.stringify(inspection).includes(result.text));
  }
  assert.equal(r.timeline.precision, legacy ? 'unavailable' : 'chunk');
  if (!legacy) {
    const registered=await app.TOOL_HANDLERS.file_read.handler({path:sample,hyperlinkAsset:true},ctx);
    assert(registered.ok,JSON.stringify(registered));
    const ref=registered.rlink.artifacts[0].ref;
    const graph=await app.TOOL_HANDLERS.hyperlink.handler({action:'impact',ref},ctx);
    assert(graph.edges.some(e=>e.kind==='matching_content' && e.to===r.run));
    const select=await app.TOOL_HANDLERS.hyperlink_select.handler({track:'voice',expectedRevision:0,run:r.run,
      ref:r.artifacts[0].ref,digest:r.digest,layers:[{ref,atMs:100,outMs:r.timeline.durationMs},
        {ref:r.artifacts[0].ref,atMs:100,dependsOn:[0]},{event:'beat',atMs:101}]},ctx);
    assert(select.ok,JSON.stringify(select));
    const timeline=await app.TOOL_HANDLERS.hyperlink.handler({action:'timeline',track:'voice',startMs:100,endMs:110},ctx);
    assert.equal(timeline.tracks[1].cues[0].endMs,110);
    assert.equal(timeline.tracks[1].cues[0].endByte,r.timeline.segments[0].endByte);
    assert(!JSON.stringify(timeline).includes(result.text));
    assert(r.timeline.segments.length > 0);
    assert.equal(r.timeline.segments.at(-1).endMs, r.timeline.durationMs);
    assert.equal(r.timeline.segments.at(-1).endByte, Buffer.byteLength(result.text));
    if (sync) await verifySync(ctx,ref,r,result.text);
  }
  console.log(JSON.stringify({ provider: result.providerId, model: r.resolvedModel || result.model,
    transcriptBytes: Buffer.byteLength(result.text), precision: r.timeline.precision,
    windows: r.timeline.segments.length, sourceMs: r.timeline.durationMs, inferenceMs: result.durationMs }));
}

verify().catch(err => { console.error(err); process.exitCode = 1; }).finally(async () => {
  await app?.killAllMcpClients();
  await app?.ToolboxHooks.stopAll();
  await app?.flushWorkbenchLogs();
  if (path.dirname(root) === temp && path.basename(root).startsWith('ruyi-asr-rlink-')) {
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 });
  }
});
