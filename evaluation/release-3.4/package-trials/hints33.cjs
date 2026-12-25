'use strict';
// node hints33.cjs <workbench> <toolbox home> <scan.pdf>: what file_read and file_search of Ruyi 3.3 say about a scan while the real component is registered.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'); const [repo,home,scan]=process.argv.slice(2).map(p=>path.resolve(p)); process.chdir(repo);
const lib=n=>require(path.join(repo,'dev-harness','lib',n)); lib('self-isolate-home');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'rtb-hint-')),data=path.join(root,'data'),cwd=path.join(root,'work'); for(const d of[data,cwd])fs.mkdirSync(d);
Object.assign(process.env,lib('release-checks').releaseEnvironment(path.join(root,'profile'),data),{RUYI_TOOLBOX_HOME:home}); fs.copyFileSync(scan,path.join(cwd,'扫描.pdf'));
const app=lib('server-internals').loadServerInternals(['toolCall']); const ctx={sessionId:'sess_h',turnSeq:1,workingDir:cwd,session:{cwd},config:{},provider:{id:'x',vision:false}};
(async()=>{ const r=await app.toolCall('file_read',{path:'扫描.pdf'},ctx); console.log('READ',r.hint); const s=await app.toolCall('file_search',{pattern:'合同'},ctx); console.log('SEARCH',String(s.documentsHint).slice(String(s.documentsHint).indexOf('Most'))); process.exit(); })();
