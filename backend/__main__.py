"""python -m backend"""

import logging
import sys

import uvicorn

from .api import create_app
from .config import ConfigError, Settings


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings.from_env()
    except (ConfigError, ValueError) as e:
        print(f"Configuration problem: {e}", file=sys.stderr)
        return 2
    web = (settings.webapp_dir / "index.html").exists()
    print(f"RailSakshya AI: http://{settings.host}:{settings.port}{'/' if web else '/api/v1/health'}", flush=True)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
