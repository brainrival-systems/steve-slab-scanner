// Test tool: open a page of the live helper in headless Chrome (never throttled, unlike a hidden window) and save pictures of it.
// usage: node headless.mjs <url> <out_dir> [seconds=30] [pictures_per_second=5] [width=1920] [height=1080]
import {spawn} from 'node:child_process';import fs from 'node:fs';import os from 'node:os';import path from 'node:path';
const [,,url,out,secs='30',pps='5',w='1920',h='1080']=process.argv;fs.mkdirSync(out,{recursive:true});
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'cardlive-'));
const p=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--remote-debugging-port=0',`--user-data-dir=${dir}`,'--no-first-run','--no-default-browser-check','--hide-scrollbars','--mute-audio','--autoplay-policy=no-user-gesture-required','--disable-breakpad','--disable-crash-reporter','--disable-extensions','--disable-background-networking','--disable-component-update','--disable-sync','--renderer-process-limit=3','--force-device-scale-factor=1',`--window-size=${w},${h}`,'about:blank'],{stdio:['ignore','ignore','pipe']});
const kill=setTimeout(()=>{p.kill('SIGKILL')},(+secs+40)*1000);process.on('exit',()=>{try{p.kill('SIGKILL')}catch{}});  // never leave the browser behind
const ws=await new Promise((ok,no)=>{let b='';p.stderr.on('data',d=>{b+=d;const m=b.match(/ws:\/\/\S+/);if(m)ok(m[0])});p.on('exit',()=>no(Error('Chrome exited early: '+b.slice(-400))))});
const s=new WebSocket(ws);await new Promise(r=>s.onopen=r);let id=0;const wait=new Map();
s.onmessage=m=>{const d=JSON.parse(m.data);if(d.id){const[ok,no]=wait.get(d.id);wait.delete(d.id);d.error?no(Error(d.error.message)):ok(d.result)}};
const raw=(method,params={},sessionId)=>new Promise((ok,no)=>{const i=++id;wait.set(i,[ok,e=>no(Error(method+': '+e.message))]);s.send(JSON.stringify({id:i,method,params,sessionId}))});
const{targetId}=await raw('Target.createTarget',{url:'about:blank'});const{sessionId}=await raw('Target.attachToTarget',{targetId,flatten:true});const c=(m,q)=>raw(m,q,sessionId);
await c('Page.enable');await c('Emulation.setDeviceMetricsOverride',{width:+w,height:+h,deviceScaleFactor:1,mobile:false});if(process.env.BG)await c('Emulation.setDefaultBackgroundColorOverride',{color:{r:70,g:80,b:90,a:255}});await c('Page.navigate',{url});await new Promise(r=>setTimeout(r,1500));  // let the page settle: a picture taken mid-load fails
const t0=Date.now();let n=0;
while(Date.now()-t0<+secs*1000){const due=t0+n*1000/+pps;if(Date.now()<due)await new Promise(r=>setTimeout(r,due-Date.now()));
  try{const shot=await c('Page.captureScreenshot',{format:'jpeg',quality:80,optimizeForSpeed:true});fs.writeFileSync(`${out}/${String(Date.now()-t0).padStart(6,'0')}.jpg`,Buffer.from(shot.data,'base64'))}catch(e){console.log('missed a picture:',e.message)}n++}
console.log(n,'pictures in',((Date.now()-t0)/1000).toFixed(1),'s');
try{await raw('Browser.close')}catch{};await new Promise(r=>p.exitCode!==null?r():p.on('exit',r));clearTimeout(kill);fs.rmSync(dir,{recursive:true,force:true,maxRetries:5,retryDelay:100});
