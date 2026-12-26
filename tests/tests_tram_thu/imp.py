import faulthandler,sys,time
faulthandler.dump_traceback_later(25,exit=True)
t=time.time(); import torch; print("torch %.1f"%(time.time()-t),flush=True)
t=time.time(); import datasets; print("datasets %.1f"%(time.time()-t),flush=True)
t=time.time(); import lerobot.datasets; print("lerobot.datasets %.1f"%(time.time()-t),flush=True)
