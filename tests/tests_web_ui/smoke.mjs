// Real server.py (mock backend) + real browser + real CAD models
import {createRequire} from 'node:module'
const {chromium}=createRequire(import.meta.url)('./npm/node_modules/playwright-core')
const B='http://127.0.0.1:18802',sleep=ms=>new Promise(r=>setTimeout(r,ms))
const b=await chromium.launch({channel:'msedge',headless:true,args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']})
const ctx=await b.newContext({viewport:{width:1500,height:1000}})
await ctx.route('**/api/hardware',r=>r.fulfill({json:{arms:[],followers:[],leaders:[]}}))
const bad=[],watch=(p,n)=>{p.on('console',m=>{if(['error','warning'].includes(m.type())&&!/GL Driver|swiftshader|GPU stall/i.test(m.text()))bad.push(n+' console: '+m.text())});p.on('pageerror',e=>bad.push(n+' pageerror: '+e.message));p.on('requestfailed',r=>{if(!/ERR_ABORTED/.test(r.failure()?.errorText))bad.push(n+' failed: '+r.url()+' '+r.failure()?.errorText)});p.on('response',r=>{if(r.status()>=400)bad.push(n+' HTTP '+r.status()+' '+r.url())})}
const check=(n,v)=>console.log(v?'ok  ':'FAIL',n)
const p=await ctx.newPage();watch(p,'studio');await p.goto(B);await p.waitForSelector('[data-jcard]')
check('CAD model loaded',await p.waitForFunction(()=>document.querySelector('#arm3dDetail').textContent.includes('CAD'),null,{timeout:60000}).then(()=>1,()=>0))
const st=()=>p.evaluate(()=>fetch('/api/status').then(r=>r.json())),J=async a=>(await st()).arms.follower[a].position_deg
const settle=async(f)=>{for(let i=0;i<100;i++){if(await f())return true;await sleep(60)}return false}
await p.fill('.deg-input[data-joint="elbow_flex"]','30');await p.keyboard.press('Enter');check('typed 30 reaches server',await settle(async()=>await J('elbow_flex')===30))
await p.click('[data-act="ikPreset"][data-lat="0.12"]');check('IK preset right -> pan > 0',await settle(async()=>await J('shoulder_pan')>10))
await p.screenshot({path:'shot_3d.png'})
await p.click('[data-pose="rest"]');check('pose rest',await settle(async()=>await J('shoulder_lift')===-95))
await p.click('[data-pose="home"]');check('pose home',await settle(async()=>await J('gripper')===35))
await p.click('#teleopBtn');check('teleop on',await settle(async()=>(await st()).teleop_active))
await p.click('[data-role="leader"]');await p.click('[data-act="nudge"][data-joint="wrist_roll"][data-dir="1"]');check('leader nudge followed',await settle(async()=>await J('wrist_roll')===1))
await p.keyboard.press('Space');check('Space E-STOP turns teleop off',await settle(async()=>!(await st()).teleop_active))
await p.click('[data-role="follower"]');await p.click('[data-act="toggleInvert"][data-joint="wrist_roll"]');check('invert flag',await settle(async()=>(await st()).config.joint_invert.follower.wrist_roll));await p.click('#resetInvertBtn');check('reset invert',await settle(async()=>!(await st()).config.joint_invert.follower.wrist_roll))
await p.click('[data-tab="kinematics"]');await sleep(300);await p.screenshot({path:'shot_2d.png'})
await p.click('[data-tab="fishing"]');await sleep(2500);await p.screenshot({path:'shot_fish.png'})
await p.click('[data-tab="sortDuo"]');check('sort duo ready in iframe',await p.frameLocator('#sortDuoFrame').locator('#start:not([disabled])').waitFor({timeout:60000}).then(()=>1,()=>0));await sleep(800);await p.screenshot({path:'shot_sort.png'})
await p.click('[data-tab="threeD"]');await p.setViewportSize({width:1366,height:768});await p.evaluate(()=>setSp041Modal(true));await sleep(50);await p.evaluate(()=>{const s=structuredClone(S);s.backend='feetech_raw';window.refresh=()=>{};render(s);setAutotestModal(true)});await p.screenshot({path:'shot_drawer.png'})
for(const u of['/fishing/','/sort-duo/']){const q=await ctx.newPage();watch(q,u);await q.goto(B+u);await sleep(2500);if(u==='/sort-duo/')check('standalone sort duo ready',await q.locator('#start:not([disabled])').waitFor({timeout:60000}).then(()=>1,()=>0));await q.keyboard.press('Space');await sleep(1200);await q.close()}
console.log(bad.length?'PROBLEMS\n'+[...new Set(bad)].join('\n'):'no console errors, no failed requests')
await Promise.race([b.close(),sleep(4000)]);process.exit(0)
