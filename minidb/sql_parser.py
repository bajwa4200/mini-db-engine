"""Simple SQL parser for CREATE TABLE, INSERT, and SELECT."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


class ParseError(Exception):
    pass


@dataclass
class ColumnDef:
    name: str
    type_name: str


@dataclass
class CreateTable:
    name: str
    columns: list[ColumnDef]


@dataclass
class Insert:
    table: str
    values: list[Any]


@dataclass
class WhereClause:
    column: str
    op: str
    value: Any


@dataclass
class Select:
    table: str
    columns: list[str] | None  # None means *
    where: WhereClause | None


Statement = CreateTable | Insert | Select

_CREATE_RE = re.compile(
    r"^\s*CREATE\s+TABLE\s+(\w+)\s*\(\s*(.+?)\s*\)\s*;?\s*$",
    re.IGNORECASE,
)
_INSERT_RE = re.compile(
    r"^\s*INSERT\s+INTO\s+(\w+)\s+VALUES\s*\((.+)\)\s*;?\s*$",
    re.IGNORECASE,
)
_SELECT_RE = re.compile(
    r"^\s*SELECT\s+(.+?)\s+FROM\s+(\w+)(?:\s+WHERE\s+(.+))?\s*;?\s*$",
    re.IGNORECASE,
)
_WHERE_RE = re.compile(
    r"^(\w+)\s*(=|!=|<|>|<=|>=)\s*(.+)$",
    re.IGNORECASE,
)


def _parse_value(raw: str) -> Any:
    text = raw.strip()
    if text.upper() == "NULL":
        return None
    if (text.startswith("'") and text.endswith("'")) or (
        text.startswith('"') and text.endswith('"')
    ):
        return text[1:-1]
    try:
        if "." in text:
            return float(text)
        return int(text)
    except ValueError:
        return text


def _split_columns(defs: str) -> list[ColumnDef]:
    parts = [p.strip() for p in defs.split(",") if p.strip()]
    columns: list[ColumnDef] = []
    for part in parts:
        tokens = part.split()
        if len(tokens) < 2:
            raise ParseError(f"Invalid column definition: {part}")
        columns.append(ColumnDef(name=tokens[0], type_name=tokens[1].upper()))
    return columns


def _split_values(raw: str) -> list[Any]:
    values: list[Any] = []
    current: list[str] = []
    in_string = False
    quote = ""
    for ch in raw:
        if in_string:
            current.append(ch)
            if ch == quote:
                in_string = False
            continue
        if ch in ("'", '"'):
            in_string = True
            quote = ch
            current.append(ch)
            continue
        if ch == ",":
            values.append(_parse_value("".join(current)))
            current = []
            continue
        current.append(ch)
    if current:
        values.append(_parse_value("".join(current)))
    return values


def _parse_where(raw: str) -> WhereClause:
    match = _WHERE_RE.match(raw.strip())
    if not match:
        raise ParseError(f"Invalid WHERE clause: {raw}")
    col, op, val = match.groups()
    return WhereClause(column=col, op=op, value=_parse_value(val))


def parse(sql: str) -> Statement:
    text = sql.strip()
    if not text:
        raise ParseError("Empty statement")

    m = _CREATE_RE.match(text)
    if m:
        name, col_defs = m.groups()
        return CreateTable(name=name, columns=_split_columns(col_defs))

    m = _INSERT_RE.match(text)
    if m:
        table, vals = m.groups()
        return Insert(table=table, values=_split_values(vals))

    m = _SELECT_RE.match(text)
    if m:
        cols_raw, table, where_raw = m.groups()
        cols_part = cols_raw.strip()
        if cols_part == "*":
            columns = None
        else:
            columns = [c.strip() for c in cols_part.split(",")]
        where = _parse_where(where_raw) if where_raw else None
        return Select(table=table, columns=columns, where=where)

    raise ParseError(f"Unsupported or malformed SQL: {text}")
