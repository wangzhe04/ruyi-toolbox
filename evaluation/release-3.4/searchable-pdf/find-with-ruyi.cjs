const {EVAL,SRC,WORKBENCH,MODELS,PYTHON}=require('../paths.cjs');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'); const repo=WORKBENCH; process.chdir(repo);
const lib=n=>require(path.join(repo,'dev-harness','lib',n)); lib('self-isolate-home');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'rtb-pdf-')),data=path.join(root,'data'),cwd=path.join(root,'work'); for(const d of[data,cwd])fs.mkdirSync(d);
Object.assign(process.env,lib('release-checks').releaseEnvironment(path.join(root,'profile'),data),{RUYI_TOOLBOX_HOME:path.join(root,'tb')}); fs.copyFileSync(EVAL+'pdf/try.pdf',path.join(cwd,'合同 可搜索.pdf'));
const app=lib('server-internals').loadServerInternals(['toolCall']); const ctx={sessionId:'s',turnSeq:1,workingDir:cwd,session:{cwd},config:{}};
(async()=>{ const s=await app.toolCall('file_search',{pattern:'66,560.59|98,225.41'},ctx); console.log(JSON.stringify(s.matches.map(m=>[m.relativePath,m.document,m.text||m.preview])).slice(0,400), s.documentsNotSearched||'all searched'); const r=await app.toolCall('file_read',{path:'合同 可搜索.pdf',as:'text'},ctx); console.log(r.ok,r.hint||'no hint',r.content.slice(0,80)); process.exit(); })();
