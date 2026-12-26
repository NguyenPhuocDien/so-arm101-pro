import sys
from pathlib import Path
from so101.collection import collector
collector.SIM_RAW_DIR=Path(sys.argv[1])
sys.argv=["collector.py","--sim","--no-browser","--port",sys.argv[2]]
raise SystemExit(collector.main())
