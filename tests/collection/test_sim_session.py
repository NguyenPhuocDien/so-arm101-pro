import json,subprocess,sys,time,urllib.request,urllib.error,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent; ROOT=HERE.parents[1]; W=Path(sys.argv[1]).resolve(); W.mkdir(parents=True,exist_ok=True); PORT=sys.argv[2]; U=f"http://127.0.0.1:{PORT}"
shutil.rmtree(W/"raw",ignore_errors=True); shutil.rmtree(W/"ready",ignore_errors=True)
import atexit
def killall():
    for q in procs: subprocess.run(["taskkill","/F","/T","/PID",str(q.pid)],capture_output=True)
procs=[]; atexit.register(killall)
def boot():
    p=subprocess.Popen([sys.executable,str(HERE/"serve_sim.py"),str(W/"raw"),PORT],stdout=open(W/"serve.log","a"),stderr=subprocess.STDOUT); procs.append(p)
    for _ in range(200):
        try: st(); return p
        except OSError: time.sleep(.1)
    raise SystemExit("no boot")
def post(path,**b):
    try: r=urllib.request.urlopen(urllib.request.Request(U+path,json.dumps(b).encode()),timeout=170); return 200,json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code,json.loads(e.read())
def st(): return json.loads(urllib.request.urlopen(U+"/api/status",timeout=5).read())
def ok(path,**b):
    c,r=post(path,**b); assert c==200,(path,c,r); return r
def bad(path,**b):
    c,r=post(path,**b); assert c==400,(path,c,r); print("   refused:",r["error"])
def synced():
    for _ in range(150):
        if st()["synced"]: return
        time.sleep(.1)
    raise AssertionError("never synced")
def ep(pos,sec,success):
    ok("/api/episode/start",position=pos); time.sleep(sec); ok("/api/episode/stop"); s=st(); print("  problems",s["episode"]["problems"])
    t=time.time(); ok("/api/episode/label",success=success,note="ghi chú"); print("  save %.2fs"%(time.time()-t))
p=boot()
bad("/api/episode/start",position=1)
t=time.time(); ok("/api/connect"); print("connect %.1fs"%(time.time()-t))
bad("/api/engage",source="x"); bad("/api/session/start",task_id="pick_cube",operator=" ")
ok("/api/session/start",task_id="pick_cube",operator="Thu"); bad("/api/episode/start",position=1)
ok("/api/engage",source="leader"); synced(); bad("/api/episode/start",position=9)
ep(1,6,True); ep(2,6,False); ep(2,6,True)
print("suggest",st()["suggested_position"],st()["progress"])
ok("/api/episode/start",position=3); time.sleep(1); ok("/api/episode/discard"); assert st()["state"]=="ready"
# estop mid episode
ok("/api/episode/start",position=3); time.sleep(1.5); ok("/api/estop"); s=st(); assert s["state"]=="labeling" and s["estopped"] and s["source"] is None,s
time.sleep(.2); a=st()["joints"]; time.sleep(.5); assert a==st()["joints"]; ok("/api/episode/discard"); bad("/api/engage",source="leader"); ok("/api/estop/reset")
ok("/api/engage",source="leader"); synced()
# crash in the middle of an episode
ok("/api/episode/start",position=3); time.sleep(2); subprocess.run(["taskkill","/F","/T","/PID",str(p.pid)],capture_output=True); p.wait(); time.sleep(.5); print("killed mid-episode")
# second session, driven by the agent MCP over stdio
p=boot(); ok("/api/connect"); ok("/api/session/start",task_id="pick_cube",operator="Thu2"); ok("/api/engage",source="agent")
r=subprocess.run([str(ROOT/".venv/Scripts/python.exe"),str(HERE/"agent_client.py"),U],capture_output=True,text=True,encoding="utf-8",timeout=90); print(r.stdout,r.stderr[-1500:]); assert r.returncode==0
s=st(); assert s["state"]=="labeling",s["state"]; print("  problems",s["episode"]["problems"]); ok("/api/episode/label",success=True)
# cross-origin and host checks
for h in ({"Origin":"http://evil.com"},{"Host":"evil.com"}):
    try: urllib.request.urlopen(urllib.request.Request(U+"/api/estop",b"{}",h)); raise AssertionError("accepted")
    except urllib.error.HTTPError as e: assert e.code==403
ok("/api/disconnect"); assert st()["state"]=="offline"; p.kill()
print("A OK")
