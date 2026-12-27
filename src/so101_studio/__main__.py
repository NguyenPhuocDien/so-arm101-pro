"""Web UI đầy đủ: python -m so101_studio [cổng]"""

import sys

from so101_data.web import area as data
from so101_device.web import area as device
from so101_games import area as games
from so101_vla import area as vla

from so101_studio import home
from so101_studio.webkit import serve

AREAS = (home, games, vla, data, device)


def main() -> None:
    try:
        serve("SO-ARM101 Pro Studio", int(sys.argv[1]) if len(sys.argv) > 1 else 8787, *AREAS)
    finally:
        device.STATE.disconnect_all()


if __name__ == "__main__":
    main()
