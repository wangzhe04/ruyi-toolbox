const {EVAL,SRC,WORKBENCH,MODELS,PYTHON}=require('../paths.cjs');
// Workbench (claude/w34-chat-pictures) + real component (claude/scan-temporary) + real model: a picture pasted into the chat, a model without vision.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'); const repo=WORKBENCH+''; process.chdir(repo);
const lib=n=>require(path.join(repo,'dev-harness','lib',n)); lib('self-isolate-home');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'rtb-chain-')),data=path.join(root,'data'),tb=path.join(root,'tb'),studio=path.join(root,'studio'); for(const d of[data,path.join(tb,'components'),studio])fs.mkdirSync(d,{recursive:true});
Object.assign(process.env,lib('release-checks').releaseEnvironment(path.join(root,'profile'),data),{RUYI_TOOLBOX_HOME:tb});
const M=MODELS+'PP-OCRv6_small_';
fs.writeFileSync(path.join(tb,'components','scan-text.json'),JSON.stringify({schema:1,id:'scan-text',kind:'mcp',name:'扫描件识字',nameEn:'Scan text',version:'0.2.0',run:{cwd:SRC+'/scan-text',command:PYTHON+'',args:['-B','-m','ruyi_scan_text'],env:{RUYI_SCAN_TEXT_STUDIO:studio,RUYI_SCAN_TEXT_DETECT:M+'det_onnx',RUYI_SCAN_TEXT_READ:M+'rec_onnx'}}}));
fs.writeFileSync(path.join(data,'config.json'),JSON.stringify({privacyModeV1:'off',toolbox:{autoDiscover:true},desktopMcp:{enabled:false,autodetect:false},autoImportMcpServers:false,autoImportClaudeCodeMcp:false,externalMcpServers:[],providers:[{id:'blind',label:'x',baseUrl:'http://127.0.0.1:9/v1',apiKey:'k',model:'m',vision:false}],activeProvider:'blind',engine:'openai'}));
const app=lib('server-internals').loadServerInternals(['makeAttachmentRecord','maybeOcrImageAttachment','buildAttachmentPrompt','killAllMcpClients','readConfig','activeOpenAiProvider']);
(async()=>{ try{ console.log('provider',app.activeOpenAiProvider(await app.readConfig())?.id);
 for(const name of process.argv.slice(2)){ const rec=await app.makeAttachmentRecord({name:path.basename(name),data:'data:image/png;base64,'+fs.readFileSync(name).toString('base64')}); const t=Date.now(); await app.maybeOcrImageAttachment(rec);
  console.log(path.basename(name),Date.now()-t,'ms',rec.ocrBy,rec.ocrError||'',JSON.stringify(String(rec.ocrText||'').slice(0,160))); console.log('  left in the component:',fs.existsSync(path.join(studio,'jobs'))?fs.readdirSync(path.join(studio,'jobs')):[]); if(name===process.argv[2])console.log(app.buildAttachmentPrompt([rec]).slice(0,420)); }
 }catch(e){console.log('ERR',e.stack)} finally{ await Promise.resolve(app.killAllMcpClients()).catch(()=>{}); setTimeout(()=>{fs.rmSync(root,{recursive:true,force:true,maxRetries:5});process.exit()},800);} })();
