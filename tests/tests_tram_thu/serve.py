import sys
sys.path.insert(0,"Q:/SO-ARM101_Pro/ai_data")
from pathlib import Path
import collector
collector.SIM_RAW_DIR=Path(sys.argv[1])
sys.argv=["collector.py","--sim","--no-browser","--port",sys.argv[2]]
raise SystemExit(collector.main())
