# the reviewer's surviving mutations and a few more, each on the real files, restored afterwards
import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import subprocess,io,os,tempfile
W=WORKBENCH+'/'; A=W+'ruyi-workbench/app/'
M=[('public/js/attachment-tray.js',"slot.slow = true; if (trayOf(slot)) renderAttachments();","",'timer does nothing'),
('public/js/attachment-tray.js',"t(slot.slow ? 'chat.attachmentPicture' : 'chat.attachmentUploading')","t('chat.attachmentPicture')",'always picture'),
('public/js/attachment-tray.js',"t(slot.slow ? 'chat.attachmentPicture' : 'chat.attachmentUploading')","t('chat.attachmentUploading')",'never picture'),
('public/js/attachment-tray.js',"finally { clearTimeout(slow); settleSlot","finally { settleSlot",'timer stays'),
('public/js/attachment-tray.js',"data, sessionId: slot.owner }","data }",'no thread sent'),
('src/13b-api-domain-routes.js',"  if (typeof PrivacyGateway !== 'undefined') PrivacyGateway.assertMediaAllowed(await readConfig());\n  const ask","  const ask",'component without privacy check'),
('src/13b-api-domain-routes.js',"    if (typeof PrivacyGateway !== 'undefined') PrivacyGateway.assertMediaAllowed(await readConfig());\n    const result = await target.client.callTool(target.toolName, { path: file.path, lang: 'zh' });","    const result = await target.client.callTool(target.toolName, { path: file.path, lang: 'zh' });",'Windows without privacy check'),
('src/13b-api-domain-routes.js',"if (behind) imageWordsBusyUntil = Date.now() + 60000;","",'busy not remembered'),
('src/13b-api-domain-routes.js',"const behind = job.state === 'queued' && job.queue?.ahead > 0;","const behind = false;",'waits behind others'),
('src/13b-api-domain-routes.js',"const config = await pictureConfig(sessionId);\n    if (typeof PrivacyGateway !== 'undefined') PrivacyGateway.assertMediaAllowed(config);\n    const provider = activeOpenAiProvider(config);\n    if (provider && provider.vision === true) return; // 收图","const config = await readConfig();\n    if (typeof PrivacyGateway !== 'undefined') PrivacyGateway.assertMediaAllowed(config);\n    const provider = activeOpenAiProvider(config);\n    if (provider && provider.vision === true) return; // 收图",'default model decides'),
('src/13h-steward-runner.js',"    Object.assign(rec, pictureWords(a, 4000));\n","",'steward loses words'),
('src/13j-steward-tool-base.js',", ...pictureWords(item) }"," }",'thread loses words')]
H=tempfile.mkdtemp().replace('\\','/'); [os.makedirs(H+d) for d in('/AppData/Roaming','/AppData/Local')]
env={**os.environ,'RUYI_REAL_HOME':os.path.expanduser('~'),'USERPROFILE':H,'HOME':H,'APPDATA':H+'/AppData/Roaming','LOCALAPPDATA':H+'/AppData/Local','RUYI_BUNDLED_COMPONENTS':'0'}
for f,a,b,name in M:
    s=io.open(A+f,encoding='utf-8',newline='').read(); assert s.count(a)==1,(name,s.count(a))
    try:
        io.open(A+f,'w',encoding='utf-8',newline='').write(s.replace(a,b))
        if f.startswith('src'): subprocess.run(['node',A+'build.js'],capture_output=True,cwd=W)
        r=subprocess.run(['node','--require','./dev-harness/lib/fixture-home-guard.js','--test','dev-harness/unit/chat-picture-words.test.js'],cwd=W,env=env,capture_output=True,timeout=60)
        print('caught  ' if r.returncode else 'SURVIVED',name)
    except subprocess.TimeoutExpired: print('caught (hangs)',name)
    finally: io.open(A+f,'w',encoding='utf-8',newline='').write(s)
print(subprocess.run(['node',A+'build.js'],capture_output=True,cwd=W,text=True,encoding='utf-8').stdout.strip()[-60:])
