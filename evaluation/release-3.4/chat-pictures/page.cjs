const {EVAL,SRC,WORKBENCH,MODELS,PYTHON}=require('../paths.cjs');
// the real page, the real component with the real model, a fake model without vision that writes down what it gets
const fs=require('node:fs'),path=require('node:path'); const repo=WORKBENCH+''; process.chdir(repo);
require(repo+'/dev-harness/lib/self-isolate-home.js'); process.env.RUYI_BUNDLED_COMPONENTS='0';
const { startBrowserFixture, sleep }=require(repo+'/dev-harness/lib/browser-fixture');
const OUT=EVAL+'look/',M=MODELS+'PP-OCRv6_small_'; let got='';
(async()=>{ const tb=fs.mkdtempSync(path.join(require('os').tmpdir(),'ruyi-tb-')),studio=path.join(tb,'studio'); fs.mkdirSync(path.join(tb,'components')); fs.mkdirSync(studio);
 fs.writeFileSync(path.join(tb,'components','scan-text.json'),JSON.stringify({schema:1,id:'scan-text',kind:'mcp',name:'扫描件识字',nameEn:'Scan text',version:'0.2.0',run:{cwd:SRC+'/scan-text',command:PYTHON+'',args:['-B','-m','ruyi_scan_text'],env:{RUYI_SCAN_TEXT_STUDIO:studio,RUYI_SCAN_TEXT_DETECT:M+'det_onnx',RUYI_SCAN_TEXT_READ:M+'rec_onnx'}}}));
 const fx=await startBrowserFixture({ prefix:'ruyi-look-', ok:(v,n)=>{ if(!v) console.log('FAIL',n); }, serverEnv:{RUYI_TOOLBOX_HOME:tb}, config:{theme:'light',stewardEnabledV1:true,toolbox:{autoDiscover:true},desktopMcp:{enabled:false,autodetect:false}},
  provider:async ctx=>{ const u=[...ctx.messages].reverse().find(m=>m.role==='user'); const x=typeof u?.content==='string'?u.content:JSON.stringify(u?.content); if(/attached_files/.test(x)) got=x; ctx.text('收到。'); ctx.stop(); } });
 try{ const shot=async n=>fs.writeFileSync(OUT+n+'.png',await fx.screenshot());
  const paste=(file,name)=>fx.evaluate(`(()=>{const b=Uint8Array.from(atob(${JSON.stringify(fs.readFileSync(file).toString('base64'))}),c=>c.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([b],${JSON.stringify(name)},{type:'image/png'}));document.getElementById('promptInput').dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));return 1})()`);
  if(process.argv[2]!=='early'){ await fx.setLens('classic').catch(()=>{}); await sleep(800);}
  await paste(EVAL+'tb33/scan/img200/text-01.png','入库单.png'); await sleep(2500); await shot('p1-working'); console.log('while', await fx.evaluate(`document.getElementById('attachmentTray').innerText`));
  await fx.waitForEval(`window.state.uploading===0&&window.state.attachments.length===1?1:null`,900); await shot('p2-read'); console.log('after', await fx.evaluate(`document.getElementById('attachmentTray').innerText+' | '+document.querySelector('#attachmentTray .muted')?.title`));
  await fx.evaluate(`(()=>{const p=document.getElementById('promptInput');p.value='这张单子上写了什么？';p.dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('sendBtn').click();return 1})()`);
  for(let i=0;i<100&&!got;i++) await sleep(100); console.log('model got:', got.slice(0,520)); await sleep(1500); await shot('p3-sent'); console.log('left', fs.existsSync(studio+'/jobs')?fs.readdirSync(studio+'/jobs'):[]);
  for(const j of fs.existsSync(studio+'/jobs')?fs.readdirSync(studio+'/jobs'):[]) for(const f of fs.readdirSync(studio+'/jobs/'+j)) { let x=''; try{x=fs.readFileSync(studio+'/jobs/'+j+'/'+f,'utf8').slice(0,300)}catch{} console.log(' ',f,x); }
  const h=await fx.request('GET','/api/toolbox'); console.log(JSON.stringify(h.json||h.status).slice(0,300));
 for(const f of ['events.jsonl','logs/events.jsonl']) try{ const l=fs.readFileSync(path.join(fx.home,f),'utf8').split('\n').filter(x=>/toolbox|mcp|scan/.test(x)).slice(-12); console.log(f,l.map(x=>x.slice(0,260)).join('\n')); }catch{}
  console.log(fs.readdirSync(fx.home).join(' ')); console.log('errors',fx.exceptions.slice(0,3),fx.consoleErrors.slice(0,3));
 }catch(e){console.log('ERR',e.stack)} finally{ await fx.close(); await sleep(500); fs.rmSync(tb,{recursive:true,force:true,maxRetries:5}); process.exit(); } })();
