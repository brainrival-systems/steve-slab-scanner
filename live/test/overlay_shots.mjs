// Test tool: open a page in headless Chrome at a stream's size, walk through a plan, and save pictures.
// usage: node overlay_shots.mjs <plan.json> <out_dir>
// plan: {url, width, height, steps:[{do:'wait',ms}|{do:'shot',name,png}|{do:'eval',js,name}|{do:'sh',cmd}|{do:'nav',url}|{do:'size',width,height}|{do:'until',js,ms}]}
import {spawn,execSync} from 'node:child_process';import fs from 'node:fs';import os from 'node:os';import path from 'node:path';
const [,,planFile,out]=process.argv;const plan=JSON.parse(fs.readFileSync(planFile,'utf8'));fs.mkdirSync(out,{recursive:true});
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'cardshots-'));
const p=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--remote-debugging-port=0',`--user-data-dir=${dir}`,'--no-first-run','--no-default-browser-check','--hide-scrollbars','--mute-audio','--disable-breakpad','--disable-crash-reporter','--disable-extensions','--disable-background-networking','--disable-component-update','--disable-sync','--renderer-process-limit=3','--force-device-scale-factor=1','--use-fake-device-for-media-stream','about:blank'],{stdio:['ignore','ignore','pipe']});
const kill=setTimeout(()=>{console.log('timeout: closing the browser');p.kill('SIGKILL')},(plan.timeout||180)*1000);process.on('exit',()=>{try{p.kill('SIGKILL')}catch{}});  // never leave the browser behind
const ws=await new Promise((ok,no)=>{let b='';p.stderr.on('data',d=>{b+=d;const m=b.match(/ws:\/\/\S+/);if(m)ok(m[0])});p.on('exit',()=>no(Error('Chrome exited early: '+b.slice(-400))))});
const s=new WebSocket(ws);await new Promise(r=>s.onopen=r);let id=0;const wait=new Map(),logs=[];
s.onmessage=m=>{const d=JSON.parse(m.data);if(d.id){const[ok,no]=wait.get(d.id);wait.delete(d.id);d.error?no(Error(d.error.message)):ok(d.result)}
  else if(d.method==='Runtime.consoleAPICalled')logs.push(d.params.type+': '+d.params.args.map(a=>a.value??a.description??'').join(' '));
  else if(d.method==='Runtime.exceptionThrown')logs.push('EXCEPTION: '+(d.params.exceptionDetails.exception?.description||d.params.exceptionDetails.text))};
const raw=(method,params={},sessionId)=>new Promise((ok,no)=>{const i=++id;wait.set(i,[ok,e=>no(Error(method+': '+e.message))]);s.send(JSON.stringify({id:i,method,params,sessionId}))});
const{targetId}=await raw('Target.createTarget',{url:'about:blank'});const{sessionId}=await raw('Target.attachToTarget',{targetId,flatten:true});const c=(m,q)=>raw(m,q,sessionId);
await c('Page.enable');await c('Runtime.enable');
const size=(w,h)=>c('Emulation.setDeviceMetricsOverride',{width:w,height:h,deviceScaleFactor:1,mobile:false});await size(plan.width||1920,plan.height||1080);
const ev=async js=>{const r=await c('Runtime.evaluate',{expression:js,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));const results={};
await c('Page.navigate',{url:plan.url});await sleep(1500);
for(const st of plan.steps){try{
  if(st.do==='wait')await sleep(st.ms);
  else if(st.do==='shot'){const shot=await c('Page.captureScreenshot',st.png?{format:'png'}:{format:'jpeg',quality:st.quality||90});fs.writeFileSync(`${out}/${st.name}.${st.png?'png':'jpg'}`,Buffer.from(shot.data,'base64'))}
  else if(st.do==='eval'){const v=await ev(st.js);if(st.name)results[st.name]=v}
  else if(st.do==='until'){const end=Date.now()+(st.ms||10000);let ok=false;while(Date.now()<end){if(await ev(st.js)){ok=true;break}await sleep(100)}if(!ok)results['timeout '+(st.name||st.js)]=true}
  else if(st.do==='size'){await size(st.width,st.height);await sleep(400)}
  else if(st.do==='sh'){try{execSync(st.cmd,{stdio:'ignore',timeout:30000})}catch(e){results['sh failed']=String(e.message).slice(0,120)}}
  else if(st.do==='nav'){await c('Page.navigate',{url:st.url});await sleep(st.ms||1500)}
}catch(e){console.log('step failed',JSON.stringify(st).slice(0,80),e.message);results['failed '+st.do]=e.message}}
results.console=logs.slice(-30);fs.writeFileSync(`${out}/results.json`,JSON.stringify(results,null,1));
try{await raw('Browser.close')}catch{};await new Promise(r=>p.exitCode!==null?r():p.on('exit',r));clearTimeout(kill);fs.rmSync(dir,{recursive:true,force:true,maxRetries:5,retryDelay:100});console.log('done:',out);
