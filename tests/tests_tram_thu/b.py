"""Real-device code path with fake motor buses, cameras and ports."""
import sys,time,json,contextlib,types,shutil
from pathlib import Path
sys.path.insert(0,"Q:/SO-ARM101_Pro/ai_data")
import numpy as np
import station, collector, common
W=Path(sys.argv[1]).resolve()/"b"; shutil.rmtree(W,ignore_errors=True); W.mkdir()
station.STATION_DIR=W; station.STATION_FILE=W/"station.json"; station.CALIBRATION_DIR=W/"calibration"; station.VIEWS_DIR=W/"views"
collector.RAW_DIR=W/"raw"
import lerobot.robots.so_follower.so_follower as sf, lerobot.teleoperators.so_leader.so_leader as sl
log=[]
class Bus:
    fail=False; stale=True
    def __init__(s,port,motors,calibration=None): s.port,s.motors,s.calibration=port,motors,calibration; s.is_connected=False; s.pos={j:10. for j in common.JOINTS}; s.torque=False; s.goal={j:-80. for j in common.JOINTS}; s.is_calibrated=False
    def connect(s): s.is_connected=True; log.append((s.port,"connect"))
    def disconnect(s,*a): s.is_connected=False; log.append((s.port,"disconnect"))
    def write_calibration(s,c): assert not s.torque; s.is_calibrated=True; log.append((s.port,"calib"))
    def sync_read(s,name,**k):
        if Bus.fail and s.port=="COM30": raise ConnectionError("cable")
        return {j:5 for j in common.JOINTS} if name=="Present_Current" else dict(s.pos)
    def sync_write(s,name,v): s.goal.update(v); log.append((s.port,"goal")); s.apply()
    def apply(s):
        if s.torque:
            j=max(abs(s.goal[k]-s.pos[k]) for k in s.pos); s.maxjump=max(getattr(s,"maxjump",0),j); s.pos.update(s.goal)
    def enable_torque(s,*a,**k): s.torque=True; log.append((s.port,"on")); s.apply()
    def disable_torque(s,*a,**k): s.torque=False; log.append((s.port,"off"))
    @contextlib.contextmanager
    def torque_disabled(s): s.disable_torque(); yield; s.enable_torque()
    def configure_motors(s): pass
    def set_operating_mode(s,*a): pass
    def write(s,*a): pass
class Cam:
    def __init__(s,c): s.cfg=c; s.is_connected=False; s.width,s.height=c.width,c.height; s.latest_timestamp=None
    def connect(s): s.is_connected=True
    def disconnect(s): s.is_connected=False
    def read_latest(s): s.latest_timestamp=time.perf_counter(); return VIEW.copy()
rng=np.random.default_rng(0); VIEW=np.kron(rng.integers(50,200,(48,64,3),dtype=np.uint8),np.ones((10,10,1),dtype=np.uint8))
sf.SerialMotorsBus=sl.SerialMotorsBus=Bus; sf.make_cameras_from_configs=lambda c:{k:Cam(v) for k,v in c.items()}
cams=[{"index":0,"name":"Laptop","vid":1,"pid":1,"path":"lap"},{"index":2,"name":"UVC","vid":9,"pid":9,"path":"A"},{"index":1,"name":"UVC","vid":9,"pid":9,"path":"B"}]
station.list_usb_cameras=lambda:cams
PORTS={"F":"COM30","L":"COM31"}; station.usb_serial_ports=lambda:PORTS
VOLT={"COM30":12.0,"COM31":5.0}; station.read_voltage=lambda p:VOLT[p]
def raises(f,text):
    try: f()
    except station.StationError as e: assert text in str(e),str(e); print("  refused:",str(e)[:120]); return
    raise AssertionError("not refused: "+text)
raises(station.load_station,"chưa được setup")
u={"type":"usb","vid":9,"pid":9,"fourcc":"MJPG","width":640,"height":480,"fps":30,"name":"UVC"}
C={"front":u|{"path":"A","fixed":True},"wrist":u|{"path":"B","fixed":False}}
assert station.resolve_usb_cameras(C,cams)=={"front":2,"wrist":1}
moved=[cams[0],cams[1],cams[2]|{"path":"Z","index":5}]; assert station.resolve_usb_cameras(C,moved)=={"front":2,"wrist":5}
raises(lambda:station.resolve_usb_cameras(C,[cams[0],cams[1]|{"path":"Y"},cams[2]|{"path":"Z"}]),"front, wrist")
raises(lambda:station.resolve_usb_cameras(C,cams[:2]),"wrist")
st={"version":1,"fps":30,"record_motor_current":True,"arms":{"follower":{"usb_serial_number":"F","id":"so101_follower"},"leader":{"usb_serial_number":"L","id":"so101_leader"}},"cameras":C}
common.write_json(station.STATION_FILE,st)
c=collector.Collector(False); raises(c.connect,"chưa calib"); assert c.state=="offline"
for r in common.ROLES: common.write_json(station.calibration_file(r,f"so101_{r}"),{j:{"id":i+1,"drive_mode":0,"homing_offset":0,"range_min":700,"range_max":3400} for i,j in enumerate(common.JOINTS)})
VOLT["COM31"]=12.0; raises(c.connect,"RÚT NGUỒN"); VOLT["COM31"]=5.0; assert not log
PORTS.pop("L"); raises(c.connect,"Không thấy tay leader"); PORTS["L"]="COM31"
station.save_image(station.VIEWS_DIR/"front.png",np.roll(VIEW,30,axis=1))
c.connect(); F=[x[1] for x in log if x[0]=="COM30"]; print(" ",F); assert getattr(c.follower.bus,"maxjump",0)==0,"jump"
print("  warn",c.warnings); assert any("xê dịch" in w for w in c.warnings) and len(c.warnings)==1
c.leader.bus.pos={j:60. for j in common.JOINTS}; c.follower.bus.maxjump=0
c.start_session("pick_cube","T"); c.engage("leader"); time.sleep(.3); assert not c.synced; time.sleep(1.5); assert c.synced; print("  max step",round(c.follower.bus.maxjump,2)); assert c.follower.bus.maxjump<=8.01
c.start_episode(1)
def wiggle(n):
    for k in range(n): c.leader.bus.pos={j:60+15*np.sin(k/6) for j in common.JOINTS}; time.sleep(.033)
wiggle(110); c.stop_episode(); print("  problems",c.episode["problems"]); c.label_episode(True,"")
# estop hammering: no goal may follow torque off
for i in range(15):
    c.engage("leader"); wiggle(3); n=len(log); c.emergency_stop(); time.sleep(.06)
    k=max(i for i,x in enumerate(log) if x==("COM30","off")); assert not [x for x in log[k+1:] if x[0]=="COM30"],log[k:]
    c.follower.bus.maxjump=0; c.follower.bus.pos={j:v-7 for j,v in c.follower.bus.pos.items()}; c.reset_emergency_stop(); assert c.follower.bus.maxjump==0; time.sleep(.06)
c.engage("leader"); time.sleep(2.2); c.start_episode(2); wiggle(20); Bus.fail=True; t=time.time()
while c.state!="offline" and time.time()-t<15: time.sleep(.02)
assert c.state=="offline",c.state; print("  lost after %.2fs:"%(time.time()-t),c.message[:110])
Bus.fail=False; c.connect(); assert c.state=="ready"; c.disconnect()
s=next((W/"raw/pick_cube").iterdir()); print("  ",sorted(p.name for p in s.iterdir()),len(list(s.rglob("keyframes/*/*.png"))))
from lerobot.datasets import LeRobotDataset
d=LeRobotDataset("local/x",root=s/"lerobot"); assert d.num_episodes==1; x=d[50]; print("  ",{k:(tuple(v.shape),str(v.dtype)) for k,v in x.items() if hasattr(v,"shape")})
print("B OK")
