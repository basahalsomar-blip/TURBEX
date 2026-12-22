"""TURBEX - Universal Gaming Launcher.  ONE LIBRARY. EVERY GAME.

Run:  python main.py [--minimized] [--debug]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.application import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
