import sys,json,time
sys.path.insert(0,"Q:/SO-ARM101_Pro/ai_data")
from pathlib import Path
import build_dataset as b, common
W=Path(sys.argv[1]).resolve(); b.READY_DIR=W/"ready"
common.use_utf8_console()
R=W/"raw"
t=time.time(); out=b.build(R,"pick_cube",["leader","agent"],True); print("built %.1fs"%(time.time()-t),out.name)
print(json.dumps(json.loads((out/"manifest.json").read_text(encoding="utf-8")),ensure_ascii=False))
rows=[json.loads(l) for l in (out/"labels.jsonl").read_text(encoding="utf-8").splitlines()]
print([(r["episode_index"],r["source"],r["success"],r["position"],r["frames"]) for r in rows]); assert all(r["success"] for r in rows)
assert sorted(p.name for p in b.READY_DIR.iterdir())==[out.name]
# mixed calibration must be refused
s=sorted((R/"pick_cube").iterdir())[0]/"session.json"; o=s.read_text(encoding="utf-8"); s.write_text(o.replace('"calibration_id": "sim"','"calibration_id": "zzz"'),encoding="utf-8")
try: b.build(R,"pick_cube",["leader","agent"],True); raise SystemExit("mixed calib accepted")
except b.BuildError as e: print("refused:",str(e)[:90])
finally: s.write_text(o,encoding="utf-8")
Path("built.txt").write_text(str(out))
