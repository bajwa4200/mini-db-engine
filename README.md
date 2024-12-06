# MiniDB Engine

A minimal, educational database engine written in Python. MiniDB demonstrates core database concepts — page storage, write-ahead logging (WAL), B-tree indexing, a tiny SQL parser, and a query execution layer — in a codebase small enough to read in an afternoon.

## Features

- **Page storage** — fixed 4 KiB pages backed by a single data file
- **Write-ahead log** — durable, transactional logging with crash recovery
- **B-tree index** — integer-key index for primary-key lookups
- **SQL subset** — `CREATE TABLE`, `INSERT`, `SELECT` with `WHERE`
- **REPL** — interactive shell for ad-hoc queries

## Quick Start

```bash
pip install -e ".[dev]"
minidb                 # opens REPL using ./minidb_data
minidb /path/to/data   # custom data directory
```

Example session:

```sql
CREATE TABLE users (id INT, name TEXT);
INSERT INTO users VALUES (1, 'alice');
INSERT INTO users VALUES (2, 'bob');
SELECT * FROM users WHERE id = 2;
```

## Running Tests

```bash
pytest
```

## Project Layout

```
mini-db-engine/
├── minidb/
│   ├── storage.py      # page read/write/allocate
│   ├── wal.py          # append-only WAL + replay
│   ├── btree.py        # on-disk B-tree (int keys)
│   ├── sql_parser.py   # regex-based SQL parser
│   ├── engine.py       # schema, execution, recovery
│   └── cli.py          # REPL entry point
└── tests/
```

## Design Notes

### Storage Layer (`storage.py`)

Pages are the fundamental unit of I/O. Each page is exactly 4096 bytes stored at offset `page_id * PAGE_SIZE` in `data.db`. The storage layer exposes three operations:

- `read_page(page_id)` — load a page
- `write_page(page_id, data)` — persist a page (must be exactly 4096 bytes)
- `allocate_page()` — extend the file with a zero-filled page and return its id

This mirrors how production systems (PostgreSQL, SQLite) abstract disk access, but keeps the implementation deliberately simple — no buffer pool, no free-list, no checksums.

### Write-Ahead Log (`wal.py`)

Every mutating operation is logged **before** it is applied to in-memory state. WAL records use a small binary header (magic + length) followed by a JSON payload, making the log human-readable for debugging.

Record types:

| Type | Purpose |
|------|---------|
| `BEGIN` / `COMMIT` / `ABORT` | Transaction boundaries |
| `CREATE_TABLE` | Schema creation |
| `INSERT` | Row insertion |
| `CHECKPOINT` | Full database snapshot |

**Recovery algorithm:**

1. Find the latest `CHECKPOINT` record (if any) and restore table state from it.
2. Replay all committed records after the checkpoint via `replay_committed()`.
3. Uncommitted transactions (between `BEGIN` and `ABORT`, or a crash before `COMMIT`) are skipped.

On clean shutdown, the engine writes a checkpoint and truncates the WAL.

### B-Tree Index (`btree.py`)

Tables whose first column is named `id` with type `INT` automatically receive a B-tree index. The tree stores `(id → row_id)` mappings on disk using the page storage layer. Nodes are serialized as JSON within fixed-size pages.

- **Order** 32 — each node holds up to 31 keys before splitting
- **Leaf linking** — leaf nodes maintain a `next_leaf` pointer for efficient range scans
- **Operations** — `search`, `insert`, `delete`, `range_scan`

The B-tree enables O(log n) primary-key lookups via `Database.get_by_id()`.

### SQL Parser (`sql_parser.py`)

A lightweight regex parser (not a full lexer/parser generator) handles the supported statement shapes:

```sql
CREATE TABLE <name> (<col> <TYPE>, ...);
INSERT INTO <name> VALUES (<val>, ...);
SELECT <cols|*> FROM <name> [WHERE <col> <op> <val>];
```

Supported types: `INT`, `TEXT`, `FLOAT`. Supported operators: `=`, `!=`, `<`, `>`, `<=`, `>=`.

Parsed statements become typed dataclass AST nodes (`CreateTable`, `Insert`, `Select`).

### Query Engine (`engine.py`)

`Database` orchestrates all subsystems:

1. **Open** — load storage + WAL, run recovery
2. **Execute** — parse SQL, dispatch to handler, log mutations, apply changes
3. **Close** — checkpoint and sync

Rows are stored in memory (`dict[row_id, dict[column, value]]`) with the B-tree providing the disk-backed index. This hybrid approach keeps the engine easy to understand while still exercising the storage and indexing layers.

### Trade-offs & Limitations

This is an **educational** engine, not a production database:

- No concurrency control (single-threaded)
- No buffer pool or page cache beyond direct file I/O
- No secondary indexes or query planner
- No `UPDATE`, `DELETE`, or `JOIN` SQL support
- Schema and rows are checkpointed as JSON snapshots
- SQL parsing is regex-based and intentionally narrow

These simplifications keep the codebase approachable while covering the architectural skeleton of a real storage engine.

## License

MIT — see [LICENSE](LICENSE).
