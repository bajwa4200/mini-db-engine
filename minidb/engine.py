"""Query execution engine."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from minidb.btree import BTree
from minidb.sql_parser import (
    CreateTable,
    Insert,
    ParseError,
    Select,
    Statement,
    WhereClause,
    parse,
)
from minidb.storage import PageStorage
from minidb.wal import RecordType, WAL


@dataclass
class TableSchema:
    name: str
    columns: list[tuple[str, str]]  # (name, type)


@dataclass
class Table:
    schema: TableSchema
    rows: dict[int, dict[str, Any]] = field(default_factory=dict)
    next_row_id: int = 1
    index: BTree | None = None


class Database:
    """MiniDB database with WAL-backed durability."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.storage = PageStorage(self.directory / "data.db")
        self.wal = WAL(self.directory / "wal.log")
        self.tables: dict[str, Table] = {}
        self._open = False

    def open(self) -> None:
        if self._open:
            return
        self.storage.open()
        self.wal.open()
        self._recover()
        self._open = True

    def close(self) -> None:
        if not self._open:
            return
        self._checkpoint()
        self.wal.close()
        self.storage.close()
        self._open = False

    def __enter__(self) -> Database:
        self.open()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _table_to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name, table in self.tables.items():
            out[name] = {
                "schema": {
                    "name": table.schema.name,
                    "columns": table.schema.columns,
                },
                "rows": {str(k): v for k, v in table.rows.items()},
                "next_row_id": table.next_row_id,
                "root_page_id": table.index.root_page_id if table.index else None,
            }
        return out

    def _load_from_dict(self, data: dict[str, Any]) -> None:
        self.tables.clear()
        for name, payload in data.items():
            schema = TableSchema(
                name=payload["schema"]["name"],
                columns=[tuple(c) for c in payload["schema"]["columns"]],
            )
            root = payload.get("root_page_id")
            index = BTree(self.storage, root) if root is not None else None
            table = Table(
                schema=schema,
                rows={int(k): v for k, v in payload.get("rows", {}).items()},
                next_row_id=payload.get("next_row_id", 1),
                index=index,
            )
            if index is None and self._has_int_id(schema):
                table.index = BTree(self.storage)
            self.tables[name] = table

    def _has_int_id(self, schema: TableSchema) -> bool:
        return bool(schema.columns) and schema.columns[0][0].lower() == "id" and schema.columns[0][1] == "INT"

    def _recover(self) -> None:
        checkpoint: dict[str, Any] | None = None
        for record_type, payload in self.wal.iter_records():
            if record_type == RecordType.CHECKPOINT:
                checkpoint = payload

        if checkpoint:
            self._load_from_dict(checkpoint.get("tables", {}))
        else:
            self.tables = {}

        for record_type, payload in self.wal.replay_committed():
            if record_type == RecordType.CREATE_TABLE:
                self._apply_create(payload, log=False)
            elif record_type == RecordType.INSERT:
                self._apply_insert(payload, log=False)

    def _checkpoint(self) -> None:
        state = {"tables": self._table_to_dict()}
        self.wal.checkpoint(state)
        self.wal.truncate()
        self.wal.checkpoint(state)

    def execute(self, sql: str) -> list[dict[str, Any]] | str:
        stmt = parse(sql)
        if isinstance(stmt, CreateTable):
            return self._execute_create(stmt)
        if isinstance(stmt, Insert):
            return self._execute_insert(stmt)
        if isinstance(stmt, Select):
            return self._execute_select(stmt)
        raise ParseError("Unsupported statement")

    def _execute_create(self, stmt: CreateTable) -> str:
        if stmt.name in self.tables:
            raise ValueError(f"Table already exists: {stmt.name}")
        self.wal.begin()
        payload = {
            "name": stmt.name,
            "columns": [(c.name, c.type_name) for c in stmt.columns],
        }
        self.wal.append(RecordType.CREATE_TABLE, payload)
        self._apply_create(payload, log=False)
        self.wal.commit()
        return f"Created table {stmt.name}"

    def _apply_create(self, payload: dict[str, Any], log: bool = True) -> None:
        schema = TableSchema(name=payload["name"], columns=[tuple(c) for c in payload["columns"]])
        table = Table(schema=schema)
        if self._has_int_id(schema):
            table.index = BTree(self.storage)
        self.tables[schema.name] = table

    def _execute_insert(self, stmt: Insert) -> str:
        table = self._get_table(stmt.table)
        row = self._build_row(table, stmt.values)
        self.wal.begin()
        payload = {"table": stmt.table, "row": row}
        self.wal.append(RecordType.INSERT, payload)
        row_id = self._apply_insert(payload, log=False)
        self.wal.commit()
        return f"Inserted row {row_id} into {stmt.table}"

    def _apply_insert(self, payload: dict[str, Any], log: bool = True) -> int:
        table = self._get_table(payload["table"])
        row = payload["row"]
        row_id = table.next_row_id
        table.next_row_id += 1
        table.rows[row_id] = row
        if table.index is not None and "id" in row and isinstance(row["id"], int):
            table.index.insert(row["id"], row_id)
        return row_id

    def _execute_select(self, stmt: Select) -> list[dict[str, Any]]:
        table = self._get_table(stmt.table)
        rows = list(table.rows.values())

        if stmt.where:
            rows = [r for r in rows if self._match_where(r, stmt.where)]

        if stmt.columns is None:
            return rows

        projected: list[dict[str, Any]] = []
        for row in rows:
            projected.append({col: row.get(col) for col in stmt.columns})
        return projected

    def _get_table(self, name: str) -> Table:
        if name not in self.tables:
            raise ValueError(f"Unknown table: {name}")
        return self.tables[name]

    def _build_row(self, table: Table, values: list[Any]) -> dict[str, Any]:
        cols = table.schema.columns
        if len(values) != len(cols):
            raise ValueError(
                f"Column count mismatch: expected {len(cols)}, got {len(values)}"
            )
        row: dict[str, Any] = {}
        for (col_name, col_type), value in zip(cols, values):
            row[col_name] = self._coerce(value, col_type)
        return row

    def _coerce(self, value: Any, type_name: str) -> Any:
        if value is None:
            return None
        if type_name == "INT":
            return int(value)
        if type_name == "TEXT":
            return str(value)
        if type_name == "FLOAT":
            return float(value)
        return value

    def _match_where(self, row: dict[str, Any], where: WhereClause) -> bool:
        left = row.get(where.column)
        right = where.value
        op = where.op
        if op == "=":
            return left == right
        if op == "!=":
            return left != right
        if op == "<":
            return left is not None and left < right
        if op == ">":
            return left is not None and left > right
        if op == "<=":
            return left is not None and left <= right
        if op == ">=":
            return left is not None and left >= right
        return False

    def get_by_id(self, table_name: str, key: int) -> dict[str, Any] | None:
        """Lookup row by primary key using the B-tree index."""
        table = self._get_table(table_name)
        if table.index is None:
            raise ValueError(f"Table {table_name} has no id index")
        row_id = table.index.search(key)
        if row_id is None:
            return None
        return table.rows.get(row_id)
