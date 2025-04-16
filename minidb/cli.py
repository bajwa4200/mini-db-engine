"""Interactive REPL for MiniDB."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from minidb.engine import Database
from minidb.sql_parser import ParseError


def _format_result(result: object) -> str:
    if isinstance(result, list):
        if not result:
            return "(0 rows)"
        return json.dumps(result, indent=2)
    return str(result)


def repl(db_path: str | Path | None = None) -> None:
    path = Path(db_path) if db_path else Path("minidb_data")
    db = Database(path)
    db.open()
    print(f"MiniDB — data directory: {path.resolve()}")
    print("Enter SQL (CREATE TABLE, INSERT, SELECT). Type 'exit' or Ctrl-D to quit.")

    try:
        while True:
            try:
                line = input("minidb> ").strip()
            except EOFError:
                print()
                break
            if not line:
                continue
            if line.lower() in {"exit", "quit", ".exit", ".quit"}:
                break
            try:
                result = db.execute(line)
                print(_format_result(result))
            except (ParseError, ValueError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
    finally:
        db.close()


def main() -> None:
    db_path = sys.argv[1] if len(sys.argv) > 1 else None
    repl(db_path)


if __name__ == "__main__":
    main()
