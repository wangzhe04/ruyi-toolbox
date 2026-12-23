'use strict';
// 用工作台的真实代码走一遍：认登记 → 提交并等待 → 进项目历史 → 读全文 → 停止 → 换一个工作台进程再找回来。
// 只在开发时用，不联网，不碰真实的用户目录。
//
//   node audio-notes/scripts/verify-workbench.cjs <工作台仓库> <测试用的 .ruyi-toolbox 文件夹> <短录音> <长录音>
//
// 那个文件夹里要有组件管理器写好的 components/audio-notes.json（用 RUYI_TOOLBOX_HOME 和 RUYI_TOOLBOX_ROOT 装到测试位置）。
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const [repo, home, short, long] = process.argv.slice(2).map(p => path.resolve(p));
const lib = name => require(path.join(repo, 'dev-harness', 'lib', name));
lib('self-isolate-home');
const { loadServerInternals } = lib('server-internals'), { releaseEnvironment } = lib('release-checks'), { createRunner } = lib('harness');
const { ok, ...suite } = createRunner('AUDIO NOTES'), json = v => JSON.stringify(v).slice(0, 600);
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'rtb-notes-')), [data, cwd] = ['data', 'work'].map(n => path.join(root, n));
for (const dir of [data, cwd]) fs.mkdirSync(dir);
Object.assign(process.env, releaseEnvironment(path.join(root, 'profile'), data), { RUYI_TOOLBOX_HOME: home, RUYI_HYPERLINK: '1' });
fs.writeFileSync(path.join(data, 'config.json'), JSON.stringify({ privacyModeV1: 'off', toolbox: { autoDiscover: true, disabled: ['asr-shim', 'asr-stream'] }, desktopMcp: { enabled: false, autodetect: false },
  autoImportMcpServers: false, autoImportClaudeCodeMcp: false, externalMcpServers: [], stewardEnabledV1: false, schedulerEnabledV1: false, defaultWorkspace: cwd, permissionMode: 'acceptEdits' }));
const load = () => loadServerInternals(['RuyiHyperLink', 'createSession', 'readConfig', 'invokeAdaptiveMcpTool', 'collectBridgedTools', 'killAllMcpClients', 'flushWorkbenchLogs', 'scanToolboxComponents']);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  let app = load();
  try {
    const found = app.scanToolboxComponents().find(c => c.id === 'audio-notes');
    ok(found?.kind === 'mcp' && found.name === '长录音转写' && found.nameEn === 'Audio notes', 'the workbench reads the registration of the manager: ' + json(found?.run?.args));
    const session = await app.createSession({ title: 'notes', cwd }), config = await app.readConfig();
    session.mcpServers = ['toolbox-audio-notes'];
    const ctx = { session, sessionId: session.id, config, workingDir: cwd };
    const tool = (name, args) => app.invokeAdaptiveMcpTool('exec', 'toolbox_audio_notes__' + name, args, ctx);
    const ask = args => app.RuyiHyperLink.inspect(args, ctx, config);
    const ready = async () => {   // 电脑很忙时，组件可能要好几秒才起得来
      for (const end = Date.now() + 90000; Date.now() < end; await sleep(1000))
        if ((await app.collectBridgedTools(config)).tools.some(t => t.function.name.endsWith('notes_cancel'))) return true;
      return false;
    };
    const at = Date.now();
    ok(await ready(), 'its tools are there after ' + (Date.now() - at) + ' ms');
    const module = (await ask({ action: 'modules' })).modules.find(m => m.id === 'audio-notes');
    ok(module?.available && !module.errors.length && !(module.warnings || []).length && module.statusTool === 'notes_status' && module.cancelTool === 'notes_cancel', 'the declaration is accepted without a remark: ' + json(module));

    let done = await tool('notes_transcribe', { path: short });
    for (const end = Date.now() + 240000; done.state === 'running' && Date.now() < end;) done = await tool('notes_status', { id: done.id });   // 电脑很忙时，一次等不完
    ok(done.ok && done.state === 'done' && done.rlink?.profile === 'audio-notes' && done.rlink.artifacts.some(a => a.role === 'master' && a.kind === 'text'), 'one call submits, waits and delivers: ' + json(done));
    ok(done.rlink.timeline?.segments?.length === done.result.sentences && done.rlink.timeline.precision === 'segment', 'every sentence has its time');
    const text = await tool('notes_read', { id: done.id });
    ok(text.ok && /^\[00:00:0\d\] \S/.test(text.text), 'the text can be read: ' + json(text.text));
    const shelf = await ask({ action: 'library', profile: 'audio-notes' });
    ok(json(shelf).includes(done.id) || JSON.stringify(shelf).includes(done.id), 'it stands in the history of the project');
    const stored = fs.readdirSync(data, { recursive: true }).filter(f => /\.json$/.test(f) && fs.statSync(path.join(data, f)).isFile()).map(f => fs.readFileSync(path.join(data, f), 'utf8'));
    const words = text.text.split('\n')[0].slice(11, 23);
    ok(!stored.some(s => s.includes('ruyi.hyperlink') && s.includes(words)), 'the record of the workbench holds no spoken words');

    const running = await tool('notes_transcribe', { path: long, rlinkWait: 0 });
    ok(running.ok && running.state === 'running', 'a long one can go on by itself: ' + json(running));
    let live;
    for (const end = Date.now() + 90000; !(live?.progress > 0) && Date.now() < end; await sleep(1000)) live = await tool('notes_status', { id: running.id, rlinkWait: 0 });
    ok(live.state === 'running' && (live.progress > 0 || live.stage), 'its progress is visible: ' + json(live));
    await app.killAllMcpClients();
    app = load();
    await ready();
    const back = await app.invokeAdaptiveMcpTool('exec', 'toolbox_audio_notes__notes_status', { id: running.id, rlinkWait: 0 }, ctx);
    ok(back.ok && back.state === 'running', 'after a restart the same job goes on: ' + json(back));
    await sleep(3000);
    const began = Date.now(), stopped = await app.invokeAdaptiveMcpTool('exec', 'toolbox_audio_notes__notes_cancel', { id: running.id }, ctx);
    ok(stopped.state === 'cancelled' && Date.now() - began < 5000, 'and stops within five seconds (' + (Date.now() - began) + ' ms): ' + json(stopped));
  } catch (error) {
    ok(false, 'unexpected: ' + (error.stack || error));
  } finally {
    await Promise.resolve(app.killAllMcpClients?.()).catch(() => {});
    await Promise.resolve(app.flushWorkbenchLogs?.()).catch(() => {});
    await sleep(500);
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5 });
    suite.finish ? suite.finish() : suite.done ? suite.done() : null;
    setTimeout(() => process.exit(process.exitCode || 0), 500);
  }
})();
