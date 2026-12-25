// Test tool: open the phone app in headless Chrome made to look like a phone (size, touch, phone browser name), with a recorded
// picture stream standing in for the phone camera, then walk through it by script and save pictures.
// usage: node phone_browser.mjs <plan.json> <out_dir>
// plan: {url, camera (mjpeg file or null), spki, width, height, scale, ua, steps:[{do:'wait',ms}|{do:'shot',name}|{do:'tap',sel}|{do:'type',text}|{do:'file',sel,path}|{do:'eval',js,name}|{do:'until',js,ms}|{do:'size',width,height}|{do:'sh',cmd}|{do:'nav',url}|{do:'record',name,seconds,fps}], deny:true = the camera permission is refused, camera:false = pretend there is no camera}. The Mac's real camera is never opened.
import {spawn,execSync} from 'node:child_process';import fs from 'node:fs';import os from 'node:os';import path from 'node:path';
const [,,planFile,out]=process.argv;const plan=JSON.parse(fs.readFileSync(planFile,'utf8'));fs.mkdirSync(out,{recursive:true});
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'cardphone-'));
const flags=['--headless=new','--remote-debugging-port=0',`--user-data-dir=${dir}`,'--no-first-run','--no-default-browser-check','--hide-scrollbars','--mute-audio','--autoplay-policy=no-user-gesture-required','--disable-breakpad','--disable-crash-reporter','--disable-extensions','--disable-background-networking','--disable-component-update','--disable-sync','--renderer-process-limit=3',
  ...(plan.deny?['--deny-permission-prompts']:['--use-fake-ui-for-media-stream']),'--use-fake-device-for-media-stream',...(plan.camera?[`--use-file-for-fake-video-capture=${plan.camera}`]:[]),...(plan.spki?[`--ignore-certificate-errors-spki-list=${plan.spki}`]:[]),...(plan.flags||[]),'about:blank'];
const p=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',flags,{stdio:['ignore','ignore','pipe']});
const kill=setTimeout(()=>{console.log('timeout: closing the browser');p.kill('SIGKILL')},(plan.timeout||240)*1000);process.on('exit',()=>{try{p.kill('SIGKILL')}catch{}});  // never leave the browser behind
const ws=await new Promise((ok,no)=>{let b='';p.stderr.on('data',d=>{b+=d;const m=b.match(/ws:\/\/\S+/);if(m)ok(m[0])});p.on('exit',()=>no(Error('Chrome exited early: '+b.slice(-400))))});
const s=new WebSocket(ws);await new Promise(r=>s.onopen=r);let id=0;const wait=new Map(),logs=[];
s.onmessage=m=>{const d=JSON.parse(m.data);if(d.id){const[ok,no]=wait.get(d.id);wait.delete(d.id);d.error?no(Error(d.error.message)):ok(d.result)}
  else if(d.method==='Runtime.consoleAPICalled')logs.push(d.params.type+': '+d.params.args.map(a=>a.value??a.description??'').join(' '));
  else if(d.method==='Runtime.exceptionThrown')logs.push('EXCEPTION: '+(d.params.exceptionDetails.exception?.description||d.params.exceptionDetails.text));
  else if(d.method==='Log.entryAdded')logs.push('log '+d.params.entry.level+': '+d.params.entry.text+' '+(d.params.entry.url||''))};
const raw=(method,params={},sessionId)=>new Promise((ok,no)=>{const i=++id;wait.set(i,[ok,e=>no(Error(method+': '+e.message))]);s.send(JSON.stringify({id:i,method,params,sessionId}))});
const{targetId}=await raw('Target.createTarget',{url:'about:blank'});const{sessionId}=await raw('Target.attachToTarget',{targetId,flatten:true});const c=(m,q)=>raw(m,q,sessionId);
await c('Page.enable');await c('Runtime.enable');await c('Log.enable');await c('DOM.enable');
const size=(w,h)=>c('Emulation.setDeviceMetricsOverride',{width:w,height:h,deviceScaleFactor:plan.scale||2,mobile:true,screenOrientation:{type:w>h?'landscapePrimary':'portraitPrimary',angle:w>h?90:0}});
await size(plan.width||390,plan.height||844);await c('Emulation.setTouchEmulationEnabled',{enabled:true});
await c('Emulation.setUserAgentOverride',{userAgent:plan.ua||'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1',platform:'iPhone'});
if(plan.reduced)await c('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
if(plan.camera===false)await c('Page.addScriptToEvaluateOnNewDocument',{source:"navigator.mediaDevices.getUserMedia=()=>Promise.reject(new DOMException('no camera','NotFoundError'))"});  // a phone with no camera, without touching any real one
const ev=async(js)=>{const r=await c('Runtime.evaluate',{expression:js,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));const results={};const t0=Date.now();
await c('Page.navigate',{url:plan.url});await sleep(1200);
for(const st of plan.steps){try{
  if(st.do==='wait')await sleep(st.ms);
  else if(st.do==='shot'){const shot=await c('Page.captureScreenshot',{format:'jpeg',quality:86});fs.writeFileSync(`${out}/${st.name}.jpg`,Buffer.from(shot.data,'base64'))}
  else if(st.do==='tap'){const b=await ev(`(()=>{const e=document.querySelector(${JSON.stringify(st.sel)});if(!e)return null;const r=e.getBoundingClientRect();return [r.left+r.width*${st.fx??.5},r.top+r.height*${st.fy??.5}]})()`);
    if(!b){console.log('tap: nothing matches',st.sel);results['missing '+st.sel]=true;continue}
    for(const type of ['mousePressed','mouseReleased'])await c('Input.dispatchMouseEvent',{type,x:b[0],y:b[1],button:'left',clickCount:1});}
  else if(st.do==='type')await c('Input.insertText',{text:st.text});
  else if(st.do==='file'){const{root}=await c('DOM.getDocument');const{nodeId}=await c('DOM.querySelector',{nodeId:root.nodeId,selector:st.sel});await c('DOM.setFileInputFiles',{files:[st.path],nodeId})}
  else if(st.do==='eval'){const v=await ev(st.js);if(st.name)results[st.name]=v}
  else if(st.do==='until'){const end=Date.now()+(st.ms||10000);let ok=false;while(Date.now()<end){if(await ev(st.js)){ok=true;break}await sleep(100)}if(!ok){console.log('gave up waiting for:',st.js);results['timeout '+(st.name||st.js)]=true}}
  else if(st.do==='size'){await size(st.width,st.height);await sleep(400)}
  else if(st.do==='record'){const d=`${out}/${st.name}`;fs.mkdirSync(d,{recursive:true});const r0=Date.now(),fps=st.fps||10;let n=0;  // a steady run of pictures, to be joined into a clip
    while(Date.now()-r0<st.seconds*1000){const due=r0+n*1000/fps;if(Date.now()<due)await sleep(due-Date.now());const shot=await c('Page.captureScreenshot',{format:'jpeg',quality:82,optimizeForSpeed:true});fs.writeFileSync(`${d}/${String(n).padStart(5,'0')}.jpg`,Buffer.from(shot.data,'base64'));n=Math.max(n+1,Math.floor((Date.now()-r0)*fps/1000))}results['recorded '+st.name]=n}
  else if(st.do==='sh'){try{execSync(st.cmd,{stdio:'ignore',timeout:30000})}catch(e){results['sh failed']=String(e.message).slice(0,80)}}
  else if(st.do==='nav'){await c('Page.navigate',{url:st.url});await sleep(st.ms||1200)}
}catch(e){console.log('step failed',JSON.stringify(st).slice(0,80),e.message);results['failed '+st.do]=e.message}}
results.seconds=(Date.now()-t0)/1000;results.console=logs.slice(-40);fs.writeFileSync(`${out}/results.json`,JSON.stringify(results,null,1));
try{await raw('Browser.close')}catch{};await new Promise(r=>p.exitCode!==null?r():p.on('exit',r));clearTimeout(kill);fs.rmSync(dir,{recursive:true,force:true,maxRetries:5,retryDelay:100});console.log('done:',out);
