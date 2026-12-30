"""Vercel entrypoint: runs the FastAPI backend from app/backend."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# The deployed bundle is read-only and SQLite needs a writable file, so each
# function instance works on its own copy of the seeded database.
if os.environ.get("VERCEL") and not os.environ.get("UC02_STATE2_DB_PATH"):
    source = ROOT / "app" / "data" / "uc02_state2.db"
    target = Path(tempfile.gettempdir()) / "uc02_state2.db"
    if not target.exists():
        partial = target.with_suffix(f".{os.getpid()}.partial")
        shutil.copyfile(source, partial)
        partial.replace(target)
    os.environ["UC02_STATE2_DB_PATH"] = str(target)

sys.path.insert(0, str(ROOT / "app" / "backend"))

from app.main import app  # noqa: E402

__all__ = ["app"]
