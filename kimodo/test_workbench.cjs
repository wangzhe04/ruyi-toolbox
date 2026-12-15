// Run the actual discovery and motion adapters from an adjacent Workbench checkout.
// The test registry is supplied by the caller. Never start the live Workbench server.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { spawnSync } = require('node:child_process');
const [src, home, clip, library] = process.argv.slice(2);
process.env.RUYI_TOOLBOX_HOME = path.resolve(home);
const load = name => fs.readFileSync(path.join(src, name), 'utf8');
const code = load('04-permission-runtime.js');
const discovery = code.slice(code.indexOf('const TOOLBOX_COMPONENT_MAX ='), code.indexOf('function mcpRuntimeCommon('));
const enabled = new Function('fs', 'os', 'path', 'MCP_DROPIN_CACHE_MS', 'safeJsonParse', 'logEvent',
  discovery + '\nreturn enabledToolboxComponents;')(fs, os, path, 2000, JSON.parse, console.error);
const items = enabled({});
assert.equal(enabled({ toolbox: { autoDiscover: false } }).length, 0);
assert(!enabled({ toolbox: { disabled: ['kimodo'] } }).some(x => x.id === 'kimodo'));
const server = items.find(x => x.kind === 'mcp' && x.id === 'kimodo').run;
const packet = (id, method, params = {}) => JSON.stringify({jsonrpc:'2.0', id, method, params}) + '\n';
const result = spawnSync(server.command, server.args, {
  cwd: server.cwd, env: {...process.env, ...server.env}, encoding: 'utf8', timeout: 20000,
  input: packet(1, 'initialize', {protocolVersion: '2025-03-26'}) + packet(2, 'tools/list')
});
assert.equal(result.status, 0, result.stderr);
const names = JSON.parse(result.stdout.trim().split('\n')[1]).result.tools.map(t => t.name);
assert(names.includes('kimodo_generate'));
assert(names.includes('motion_compose'));
console.log(names);
const worker = items.find(x => x.kind === 'worker' && x.id === 'motion-reference');
assert.equal(worker.protocol, 'ruyi.motion.v1');
async function exerciseMotion() {
  const motion = new Function('require', load('11f-motion-reference.js') + '\nreturn MotionReference;')(require);
  let source = path.resolve(clip);
  if (library) {
    const result = await motion.search('walks', path.resolve(library), {
      allowed: async () => true, check() {}, rank: async () => ({status:'unavailable'})
    });
    assert(result.matches.length > 0, 'No matching motion report');
    source = result.matches[0].motion;
    console.log('motion_search', result.mode, source);
  }
  const built = await motion.build({seconds: 1, fps: 24}, {
    run: worker.run, source, audit() {}, check() {},
    kill: pid => process.kill(pid),
    publish(files, summary) {
      assert.equal(summary.frameCount, 24);
      assert(files['animation.blend'].length > 10000);
      return {ok:true, files:Object.keys(files)};
    }
  });
  assert(built.ok, JSON.stringify(built));
  console.log(built);
}
if (clip) exerciseMotion().catch(e => {console.error(e); process.exitCode = 1;});
