const {EVAL,SRC,WORKBENCH,MODELS,PYTHON}=require('../paths.cjs');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'); const repo=WORKBENCH; process.chdir(repo);
const lib=n=>require(path.join(repo,'dev-harness','lib',n)); lib('self-isolate-home');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'rtb-copy-')),data=path.join(root,'data'),cwd=path.join(root,'work'),comp=path.join(root,'RuyiToolbox','work','scan-text','jobs','ab'.repeat(16),'text'); for(const d of[data,cwd,comp])fs.mkdirSync(d,{recursive:true});
Object.assign(process.env,lib('release-checks').releaseEnvironment(path.join(root,'profile'),data),{RUYI_TOOLBOX_HOME:path.join(root,'tb')}); fs.copyFileSync(EVAL+'pdf/try.pdf',path.join(comp,'searchable.pdf'));
const app=lib('server-internals').loadServerInternals(['toolCall','nativeToolGate']);
(async()=>{ for(const mode of ['default','acceptEdits','auto']){ const ctx={sessionId:'s',turnSeq:1,workingDir:cwd,session:{cwd},config:{permissionMode:mode}}; const r=await app.toolCall('file_copy',{from:path.join(comp,'searchable.pdf'),to:'合同 可搜索-'+mode+'.pdf'},ctx); console.log(mode,'gate',app.nativeToolGate(mode,'edit','file_copy',{}),JSON.stringify(r).slice(0,220)); } process.exit(); })();
