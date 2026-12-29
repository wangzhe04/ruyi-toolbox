'use strict';
// 用工作台的真实代码走一遍：认登记 → 提交并等待 → 进项目历史 → 读文字 → 停止 → 换一个工作台进程再找回来。
// 只在开发时用，不联网，不碰真实的用户目录。
//
//   node scan-text/scripts/verify-workbench.cjs <工作台仓库> <测试用的 .ruyi-toolbox 文件夹> <几页的扫描件> <很多页的扫描件> [一页画着线的表格]
//
// 给了最后那一页，就再走一遍表格草稿：交付、复制到项目里、用工作台自己的读文件工具读出来。
// 那个文件夹里要有组件管理器写好的 components/scan-text.json（用 RUYI_TOOLBOX_HOME 和 RUYI_TOOLBOX_ROOT 装到测试位置）。
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const [repo, home, short, long, table] = process.argv.slice(2).map(p => path.resolve(p));
const lib = name => require(path.join(repo, 'dev-harness', 'lib', name));
lib('self-isolate-home');
const { loadServerInternals } = lib('server-internals'), { releaseEnvironment } = lib('release-checks'), { createRunner } = lib('harness');
const { ok, ...suite } = createRunner('SCAN TEXT'), json = v => JSON.stringify(v).slice(0, 600);
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'rtb-scan-')), [data, cwd] = ['data', 'work'].map(n => path.join(root, n));
for (const dir of [data, cwd]) fs.mkdirSync(dir);
Object.assign(process.env, releaseEnvironment(path.join(root, 'profile'), data), { RUYI_TOOLBOX_HOME: home, RUYI_HYPERLINK: '1' });
fs.writeFileSync(path.join(data, 'config.json'), JSON.stringify({ privacyModeV1: 'off', toolbox: { autoDiscover: true, disabled: ['asr-shim', 'asr-stream'] }, desktopMcp: { enabled: false, autodetect: false },
  autoImportMcpServers: false, autoImportClaudeCodeMcp: false, externalMcpServers: [], stewardEnabledV1: false, schedulerEnabledV1: false, defaultWorkspace: cwd, permissionMode: 'acceptEdits' }));
const load = () => loadServerInternals(['RuyiHyperLink', 'createSession', 'readConfig', 'invokeAdaptiveMcpTool', 'collectBridgedTools', 'killAllMcpClients', 'flushWorkbenchLogs', 'scanToolboxComponents', 'toolCall']);
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  let app = load();
  try {
    const found = app.scanToolboxComponents().find(c => c.id === 'scan-text');
    ok(found?.kind === 'mcp' && found.name === '扫描件识字' && found.nameEn === 'Scan text', 'the workbench reads the registration of the manager: ' + json(found?.run?.args));
    const session = await app.createSession({ title: 'scans', cwd }), config = await app.readConfig();
    session.mcpServers = ['toolbox-scan-text'];
    const ctx = { session, sessionId: session.id, config, workingDir: cwd };
    const tool = (name, args) => app.invokeAdaptiveMcpTool('exec', 'toolbox_scan_text__' + name, args, ctx);
    const ask = args => app.RuyiHyperLink.inspect(args, ctx, config);
    const ready = async () => {   // 电脑很忙时，组件可能要好几秒才起得来
      for (const end = Date.now() + 90000; Date.now() < end; await sleep(1000))
        if ((await app.collectBridgedTools(config)).tools.some(t => t.function.name.endsWith('scan_cancel'))) return true;
      return false;
    };
    const at = Date.now();
    ok(await ready(), 'its tools are there after ' + (Date.now() - at) + ' ms');
    const module = (await ask({ action: 'modules' })).modules.find(m => m.id === 'scan-text');
    ok(module?.available && !module.errors.length && !(module.warnings || []).length && module.statusTool === 'scan_status' && module.cancelTool === 'scan_cancel', 'the declaration is accepted without a remark: ' + json(module));

    fs.copyFileSync(short, path.join(root, 'copy.pdf'));
    let done = await tool('scan_read', { paths: [short] });
    for (const end = Date.now() + 240000; done.state === 'running' && Date.now() < end;) done = await tool('scan_status', { id: done.id });   // 电脑很忙时，一次等不完
    ok(done.ok && done.state === 'done' && done.rlink?.profile === 'scan-text' && done.rlink.artifacts.some(a => a.role === 'master' && a.kind === 'text'), 'one call submits, waits and delivers: ' + json(done));
    ok(done.rlink.checks.some(c => c.name === 'text_accuracy' && c.status === 'not_checked'), 'the receipt says that nobody has checked the text');
    const text = await tool('scan_text', { id: done.id });
    ok(text.ok && /^== 第 \d+ 页 ==\n+\S/.test(text.text), 'the text can be read: ' + json(text.text));
    const shelf = await ask({ action: 'library', profile: 'scan-text' });
    ok(json(shelf).includes(done.id) || JSON.stringify(shelf).includes(done.id), 'it stands in the history of the project');
    const stored = fs.readdirSync(data, { recursive: true }).filter(f => /\.json$/.test(f) && fs.statSync(path.join(data, f)).isFile()).map(f => fs.readFileSync(path.join(data, f), 'utf8'));
    const words = text.text.split('\n').find(s => s.length >= 12 && !s.startsWith('==')).slice(0, 12);
    ok(!stored.some(s => s.includes('ruyi.hyperlink') && s.includes(words)), 'the record of the workbench holds none of the words of the page');

    let several = await tool('scan_read', { paths: [short, path.join(root, 'nothing.pdf'), path.join(root, 'copy.pdf')] });
    for (const end = Date.now() + 300000; several.state === 'running' && Date.now() < end;) several = await tool('scan_status', { id: several.id });
    ok(several.ok && several.state === 'done' && several.documents.map(d => d.state).join() === 'done,failed,done' && several.rlink?.artifacts.length === 2, 'several files are one job, and one that is missing does not stop the others: ' + json(several));
    ok((await tool('scan_text', { id: several.id, file: 3 })).text.startsWith('==== 第 3 份'), 'one of them can be read alone');

    if (table) {
      let draft = await tool('scan_read', { paths: [table], tableDraft: true });
      for (const end = Date.now() + 300000; draft.state === 'running' && Date.now() < end;) draft = await tool('scan_status', { id: draft.id });
      const book = draft.rlink?.artifacts.find(a => a.role === 'draft');
      ok(draft.ok && draft.state === 'done' && book?.type === 'document.xlsx', 'a scan with a table gives a draft: ' + json(draft));
      ok(draft.quality_gate !== 'pass' && draft.warnings?.some(w => w.kind === 'table_draft'), 'the workbench never counts it as passed: ' + json([draft.quality_gate, draft.warnings]));
      ok(/草稿，请对着「对照」页核对/.test(draft.hint) && /1,000/.test(draft.hint), 'and the model is told what to say: ' + json(draft.hint));
      const file = draft.hint.match(/Table drafts: (.+?\.xlsx)/)?.[1], copied = await app.toolCall('file_copy', { from: file, to: path.join(cwd, 'table.xlsx') }, { ...ctx, turnSeq: 1, canPoll: () => true });
      ok(copied.ok && fs.existsSync(path.join(cwd, 'table.xlsx')), 'the workbook can be copied into the project: ' + json(copied));
      const read = await app.toolCall('file_read', { path: path.join(cwd, 'table.xlsx') }, { ...ctx, turnSeq: 1, canPoll: () => true });
      ok(read.ok && /草稿，请对着「对照」页核对/.test(JSON.stringify(read)), 'and the file tool of the workbench reads it: ' + json(read));
      fs.appendFileSync(file, 'x');   // 用户在 Excel 里改了它，存了盘
      const edited = await tool('scan_status', { id: draft.id });
      ok(edited.ok && edited.state === 'done' && edited.quality_gate === 'fail' && edited.conflicts?.some(w => w.kind === 'draft_unchanged' && /改过/.test(w.reason)), 'a draft that was edited does not block the job, and it is not called intact: ' + json([edited.ok, edited.state, edited.quality_gate, edited.conflicts, edited.error]));
      ok((await tool('scan_text', { id: draft.id })).ok, 'and its text can still be read');
    }

    const running = await tool('scan_read', { paths: [long], rlinkWait: 0 });
    ok(running.ok && running.state === 'running', 'a long one can go on by itself: ' + json(running));
    let live;
    for (const end = Date.now() + 90000; !(live?.progress > 0) && Date.now() < end; await sleep(1000)) live = await tool('scan_status', { id: running.id, rlinkWait: 0 });
    ok(live.state === 'running' && (live.progress > 0 || live.stage), 'its progress is visible: ' + json(live));
    await app.killAllMcpClients();
    app = load();
    await ready();
    const back = await app.invokeAdaptiveMcpTool('exec', 'toolbox_scan_text__scan_status', { id: running.id, rlinkWait: 0 }, ctx);
    ok(back.ok && back.state === 'running', 'after a restart the same job goes on: ' + json(back));
    await sleep(3000);
    const began = Date.now(), stopped = await app.invokeAdaptiveMcpTool('exec', 'toolbox_scan_text__scan_cancel', { id: running.id }, ctx);
    ok(stopped.state === 'cancelled' && Date.now() - began < 5000, 'and stops within five seconds (' + (Date.now() - began) + ' ms): ' + json(stopped));
  } catch (error) {
    ok(false, 'unexpected: ' + (error.stack || error));
  } finally {
    await Promise.resolve(app.killAllMcpClients?.()).catch(() => {});
    await Promise.resolve(app.flushWorkbenchLogs?.()).catch(() => {});
    await sleep(500);
    try {   // 电脑很忙时，刚停下的程序还占着文件夹：多等一会儿。删不掉也不改变上面的结论
      fs.rmSync(root, { recursive: true, force: true, maxRetries: 30, retryDelay: 200 });
    } catch (error) {
      console.log('left behind: ' + root + ' (' + error.code + ')');
    }
    suite.finish ? suite.finish() : suite.done ? suite.done() : null;
    setTimeout(() => process.exit(process.exitCode || 0), 500);
  }
})();
