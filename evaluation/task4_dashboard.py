"""Launch the existing GD6.2 site on a private run directory."""
import argparse
from pathlib import Path

import uvicorn
from dashboard import live


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("--port", type=int, default=8517)
    args = parser.parse_args()
    runs = args.runs.resolve()
    if not runs.is_relative_to(live.BASE.resolve()) or runs == live.BASE.resolve():
        parser.error("Use a subdirectory of artifacts/runs")
    live.CURRENT = runs / "current.json"
    uvicorn.run(live.app, host="127.0.0.1", port=args.port, access_log=False)
