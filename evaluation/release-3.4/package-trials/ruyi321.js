const {EVAL,SRC,WORKBENCH,MODELS,PYTHON}=require('../paths.cjs');
// Ruyi 3.2.1 (tag v3.2.1) with privacy protection on, and the components registered in the invented profile.
//   node ruyi321.js <toolbox home> <component> <model> <stream model|-> <wav>
process.chdir(WORKBENCH+'');
require(WORKBENCH+'/dev-harness/lib/self-isolate-home');
const fs = require('node:fs'), path = require('node:path'), os = require('node:os'), http = require('node:http');
const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'ruyi-cm013-'))), data = path.join(root, 'data'); fs.mkdirSync(data);
Object.assign(process.env, require(WORKBENCH+'/dev-harness/lib/release-checks').releaseEnvironment(path.join(root, 'home'), data));
const [home, id, model, live, wav] = process.argv.slice(2); process.env.RUYI_TOOLBOX_HOME = path.join(root, 'toolbox');
// The registrations exactly as the manager wrote them, only on free ports: the recognisers of the owner of this computer use the usual ones.
fs.mkdirSync(path.join(root, 'toolbox', 'components'), { recursive: true });
for (const f of fs.readdirSync(path.join(home, 'components')).filter(f => f.endsWith('.json'))) { const r = JSON.parse(fs.readFileSync(path.join(home, 'components', f), 'utf8')); if (r.service) r.service.port += 11000; fs.writeFileSync(path.join(root, 'toolbox', 'components', f), JSON.stringify(r)); }
if (process.env.CM012_LOCALAPPDATA) process.env.LOCALAPPDATA = process.env.CM012_LOCALAPPDATA;   // AMD keeps its compiled kernels there
const app = require(WORKBENCH+'/dev-harness/lib/server-internals').loadServerInternals(['PrivacyCore', 'ToolboxHooks', 'toolboxServices', 'handleAudioApiRoutes', 'toolboxStatusView', 'mutateConfig', 'readConfig'], { withEval: true });
const vault = require(WORKBENCH+'/dev-harness/lib/privacy-test-fixture').fixture().vault;
app.PrivacyCore.configHooks.sealLocal = vault.sealLocal; app.PrivacyCore.configHooks.openLocal = vault.openLocal;
(async () => {
  const routes = http.createServer((req, res) => { app.handleAudioApiRoutes(req, res, new URL(req.url, 'http://x').pathname).catch(e => { if (!res.headersSent) { res.writeHead(e.statusCode || 500, { 'content-type': 'application/json' }); res.end(JSON.stringify({ code: e.code, error: e.message })); } }); });
  await new Promise(go => routes.listen(0, '127.0.0.1', go));
  const call = async (method, url, body, type) => { const r = await fetch('http://127.0.0.1:' + routes.address().port + url, { method, body, headers: type ? { 'content-type': type } : {} }); return { status: r.status, body: await r.json().catch(() => null) }; };
  try {
    await app.mutateConfig(c => { Object.assign(c, { privacyModeV1: 'off', credentialEncryptionV1: true, stewardEnabledV1: false, schedulerEnabledV1: false, autoImportMcpServers: false, autoImportClaudeCodeMcp: false }); return {}; });
    await app.ToolboxHooks.reconcile();
    await app.mutateConfig(c => { Object.assign(c, { asrProviderId: 'toolbox-' + id, asrModel: model, ...(live !== '-' ? { asrStreamProviderId: 'toolbox-' + id, asrStreamModel: live } : {}), privacyModeV1: 'enhanced' }); return {}; });
    const view = app.toolboxStatusView(await app.readConfig()).components.filter(c => !c.bundled).map(c => ({ id: c.id, version: c.version, state: c.state, sendsOut: c.rules.sendsOut, storesText: c.rules.storesText, stated: c.rules.stated, licences: c.rules.licences?.length, withheld: c.withheld }));
    console.log('PROTECTION', (await app.readConfig()).privacyModeV1, JSON.stringify(view));
    if (model !== '-') {
      const sound = fs.readFileSync(wav), t = Date.now(), whole = await call('POST', '/api/audio/transcribe?filename=a.wav', sound, 'audio/wav');
      console.log('CLIP', whole.status, JSON.stringify(whole.body), Date.now() - t, 'ms');
      if (live !== '-') {
        const open = await call('POST', '/api/audio/stream/sessions', '{}', 'application/json'); console.log('LIVE open', open.status, open.body?.code || 'ok');
        if (open.status === 200) { const base = '/api/audio/stream/sessions/' + open.body.id, pcm = sound.subarray(44); let last; for (let i = 0; i < pcm.length; i += 32000) last = await call('POST', base + '/audio', pcm.subarray(i, i + 32000), 'audio/l16'); const end = await call('POST', base + '/finish', '', 'application/octet-stream'); console.log('LIVE', last.status, JSON.stringify(last.body?.partial), JSON.stringify((end.body?.finals || []).map(f => f.text))); }
      }
    }
    console.log('SERVICES', JSON.stringify([...app.toolboxServices].map(([k, v]) => [k, v.state, v.error || ''])));
  } catch (e) { console.log('ERR', e.stack); process.exitCode = 1; }
  finally { await app.ToolboxHooks.stopAll().catch(() => {}); routes.close(); setTimeout(() => process.exit(), 500); }
})();
