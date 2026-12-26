import sys,time
sys.path.insert(0,"Q:/SO-ARM101_Pro/ai_data")
from pathlib import Path
import train_act as t
o=Path(open("built.txt").read()); t.READY_DIR=o.parent; t.MODELS_DIR=Path("models").resolve()
sys.argv=["x",o.name,"--steps","4","--workers","1","--batch-size","2"]
s=time.time(); c=t.main(); print("train exit",c,"%.0fs"%(time.time()-s))
