'use strict';
// Optional real-model smoke test. Use a short synthetic speech sample, no personal audio.
// node scripts/verify-hyperlink.cjs <workbench checkout> <venv python> <local 0.6B model directory> <test.wav> [old asr-shim root]
const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), os = require('node:os');
const { execFileSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const [workbench, python, modelDir, input, legacy] = process.argv.slice(2).map(p => path.resolve(p));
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

async function verify() {
  for (const dir of [data, project, components]) fs.mkdirSync(dir, { recursive: true });
  fs.copyFileSync(input, sample);
  Object.assign(process.env, releaseEnvironment(home, data), {
    RUYI_TOOLBOX_HOME: path.dirname(components), RUYI_TOOLBOX_COMPONENTS_DIR: components,
    HF_HOME: path.join(home, 'hf'), HF_HUB_OFFLINE: '1', TRANSFORMERS_OFFLINE: '1',
    RUYI_HYPERLINK: '1', RUYI_ASR_MODEL: 'qwen3-asr-0.6b', RUYI_ASR_DEVICE: 'cpu',
    OMP_NUM_THREADS: '6', PYTHONDONTWRITEBYTECODE: '1',
    TMPDIR: home, TEMP: home, TMP: home,
  });
  app = loadServerInternals(['toolboxFreePort', 'ToolboxHooks', 'readConfig', 'TOOL_HANDLERS',
    'transcribeAudioViaProvider', 'flushWorkbenchLogs']);
  const port = await app.toolboxFreePort();
  assert(port >= 1024);
  const cwd = legacy || path.resolve(__dirname, '..');
  execFileSync(python, ['-B', '-m', 'ruyi_asr_shim', 'register', '--port', String(port),
    '--model', 'qwen3-asr-0.6b', '--model-dir', modelDir, '--cwd', cwd],
  { cwd, windowsHide: true, timeout: 30000, stdio: 'pipe' });
  assert.ok(fs.existsSync(path.join(components, 'asr-shim.json')));
  const provider = { id: 'toolbox-asr-shim', type: 'openai-compat', label: 'Fixture ASR',
    baseUrl: 'http://127.0.0.1:' + port + '/v1', apiKey: '', model: 'qwen3-asr-0.6b',
    models: [{ id: 'qwen3-asr-0.6b', caps: ['asr'] }] };
  fs.writeFileSync(path.join(data, 'config.json'), JSON.stringify({
    privacyModeV1: 'off', credentialEncryptionV1: true, providers: [provider],
    asrProviderId: provider.id, asrModel: provider.model,
    desktopMcp: { enabled: false, autodetect: false }, externalMcpServers: [],
    stewardEnabledV1: false, schedulerEnabledV1: false, autoImportMcpServers: false,
  }));
  const config = await app.readConfig();
  const ctx = { workingDir: project, config, session: { id: 'test-asr', cwd: project } };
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
  }
  console.log(JSON.stringify({ provider: result.providerId, model: r.resolvedModel || result.model,
    transcriptBytes: Buffer.byteLength(result.text), precision: r.timeline.precision,
    windows: r.timeline.segments.length, sourceMs: r.timeline.durationMs, inferenceMs: result.durationMs }));
}

verify().catch(err => { console.error(err); process.exitCode = 1; }).finally(async () => {
  await app?.ToolboxHooks.stopAll();
  await app?.flushWorkbenchLogs();
  if (path.dirname(root) === temp && path.basename(root).startsWith('ruyi-asr-rlink-')) {
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 });
  }
});
