import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path'
const [,, PORT, UI] = process.argv
const cfg = JSON.parse(fs.readFileSync(new URL('./config_base.json', import.meta.url)))
cfg.joint_limits_deg.gripper=[-36,105]
const J=['shoulder_pan','shoulder_lift','elbow_flex','wrist_flex','wrist_roll','gripper']
const fresh=()=>({backend:'feetech_raw',teleop:false,setup:false,calib:null,torque:true,seq:0,estopDelay:0,estopFail:false,importFail:false,delay:{},prof:structuredClone(cfg.sp041_profiles),
 pos:{follower:Object.fromEntries(J.map(j=>[j,0])),leader:Object.fromEntries(J.map(j=>[j,0]))},log:[],sse:0,offline:false,logs:[{time:'10:00:00',level:'info',message:'A'},{time:'10:00:01',level:'info',message:'B'}]})
let s=fresh()
const arm=r=>Object.fromEntries(J.map((j,i)=>[j,{id:i+1,position_deg:s.pos[r][j],pos_ticks:2048+(s.seq%7),voltage_v:r==='follower'?12:5,temperature_c:30,velocity:0,load:0,sp041_synced:true,sp041_sign:1}]))
const status=()=>{s.seq++;return{backend:s.backend,teleop_active:s.teleop,estop_latched:!!s.latched,connected:{follower:true,leader:true},observed_ports:s.backend==='observe'?{follower:'COM13',leader:'COM11'}:{},active_ports:{follower:'COM13',leader:'COM11'},autotest_summary:{},sp041_reference:[110,-100,96.83,-95,162.79,100],
 sp041_state:Object.fromEntries(['follower','leader'].map(r=>[r,{pending_zero:null,synced:true,profile:s.prof[r]}])),calib_active:!!s.calib,teleop_sync_mode:'auto_1to1',one_click_progress:'',ronin_last_report:null,setup_pose_active:s.setup,boundary_progress:'',boundary_last:null,setup_pose_saved:true,config:{...cfg,sp041_profiles:s.prof},arms:{follower:arm('follower'),leader:arm('leader')},logs:s.logs}}
const calib=()=>s.calib&&{active:true,role:'leader',port:'COM11',voltage_v:5,step:s.calib,can_save_all:false,joints:J.map((j,i)=>({id:i+1,joint:j,label:j,current_tick:2000+(s.seq++%50),min_tick:1900,max_tick:2100,span_deg:17,target_deg:75,is_full_turn:false,inverted:false,ready:false,can_save:false}))}
const ctype={'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript','.mjs':'text/javascript','.urdf':'application/xml'}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
http.createServer(async(q,r)=>{
 const u=new URL(q.url,'http://x'),p=u.pathname
 const send=(d,c=200)=>{r.writeHead(c,{'Content-Type':'application/json'});r.end(JSON.stringify(d))}
 const file=f=>{try{const d=fs.readFileSync(f);r.writeHead(200,{'Content-Type':ctype[path.extname(f)]||'application/octet-stream','Cache-Control':'no-store'});r.end(d)}catch{send({error:'Not found'},404)}}
 let body={};if(q.method==='POST'){let t='';for await(const c of q)t+=c;body=t?JSON.parse(t):{}}
 if(p==='/__ctl'){if(body.reset)s=fresh();Object.assign(s,body.set||{});return send({log:s.log,sse:s.sse,torque:s.torque,pos:s.pos,calib:s.calib,teleop:s.teleop,backend:s.backend})}
 if(p==='/')return file(UI+'/pages/device.html')
 if(p.startsWith('/fishing/'))return file(UI+'/static/fishing/'+(p.slice(9)||'index.html'))
 if(p.startsWith('/sort-duo/'))return file(UI+'/static/sort_duo/'+(p.slice(10)||'index.html'))
 if(p.startsWith('/static/'))return file(UI+p)
 if(p==='/ports'){r.writeHead(200,{'Content-Type':'text/event-stream'});return r.end('retry: 1500\n\ndata: COM11,COM12,COM13\n\n')}
 if(/^\/COM\d+$/.test(p)){r.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-store'});r.write('retry: 1500\n\n');s.sse++
  const t=setInterval(()=>{if(s.offline){r.write('data: offline\n\n');return r.end()}r.write('data: '+(s.raw?.[p.slice(1)]||[2048,2048,2048,2048,2048,2048]).join(',')+'\n\n')},20)
  q.on('close',()=>{clearInterval(t);s.sse--});r.on('finish',()=>clearInterval(t));return}
 if(p==='/api/hardware'){const a=[['COM11','leader',5],['COM12','leader',5.1],['COM13','follower',12]].map(([device,detected_role,voltage_v])=>({device,detected_role,voltage_v,serial_number:'x',vid_pid:'y',description:'z'}));return send({arms:a,leaders:a.slice(0,2),followers:a.slice(2)})}
 if(p==='/api/ports')return send({usb_ports:[],hidden_bluetooth:[]})
 if(p==='/api/status')return s.statusFail?send({error:'boom'},500):send(status())
 if(q.method==='POST'){
  s.log.push([Date.now(),p,body]);const d=s.delay[p];if(d)await sleep(Array.isArray(d)?(d.length?d.shift():0):d)
  if(p==='/api/estop'){if(s.estopDelay)await sleep(s.estopDelay);if(s.estopFail)return send({error:'serial hỏng'},400);s.teleop=false;s.torque=false;s.latched=true;s.calib=null;s.pos.follower.shoulder_lift=-80;return send(status())}
  if(p==='/api/estop_reset'){s.latched=false;return send(status())}
  if(p==='/api/move'){if(s.latched&&s.enforce)return send({error:'Đang khóa sau E-STOP'},400);Object.assign(s.pos[body.side],body.targets);s.torque=true;return send(status())}
  if(p==='/api/teleop'){s.teleop=body.enabled;return send(status())}
  if(p==='/api/setup_pose'){if(body.action==='return')J.forEach(j=>s.pos.follower[j]=0);return send(status())}
  if(p==='/api/pose')return s.poseFail?send({error:'từ chối'},400):send(status())
  if(p==='/api/backend'){s.backend=body.backend;return send(status())}
  if(p==='/api/sp041_import'){if(s.importFail)return send({error:'Hồ sơ hỏng'},400);s.prof.leader={...s.prof.leader,...body.profile};return send(status())}
  if(p==='/api/calibrate'){if(body.action==='start')s.calib='midpoint';else if(body.action==='cancel')s.calib=null;else if(!s.calib)return send({error:'Chưa có phiên hiệu chuẩn'},400);return send({calib:calib(),status:status()})}
  return send(status())}
 send({error:'Not found'},404)
}).listen(+PORT,'127.0.0.1',()=>console.log('stub ready',PORT))
process.stdin.resume().on('end',()=>process.exit()) // tiến trình test tắt thì server giả tắt theo
