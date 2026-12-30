"""CLI script to load IFF_UC02_State2_Synthetic_Data into SQLite."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.state2_db import DEFAULT_DB_PATH, DEFAULT_STATE2_ROOT, build_state2_database


def main() -> None:
    parser = argparse.ArgumentParser(description="Build SQLite database from IFF_UC02_State2_Synthetic_Data CSVs.")
    parser.add_argument("--source", type=Path, default=DEFAULT_STATE2_ROOT, help="Path to IFF_UC02_State2_Synthetic_Data folder")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Output SQLite DB path")
    parser.add_argument("--force", action="store_true", help="Force full rebuild of SQLite database")
    args = parser.parse_args()

    result = build_state2_database(args.source, args.db, force_rebuild=args.force)
    print(f"SQLite State 2 DB ready: {result}")


if __name__ == "__main__":
    main()
