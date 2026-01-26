"""Tests for SQL parser."""

from __future__ import annotations

import pytest

from minidb.sql_parser import CreateTable, Insert, Select, WhereClause, parse, ParseError


def test_parse_create_table():
    stmt = parse("CREATE TABLE users (id INT, name TEXT)")
    assert isinstance(stmt, CreateTable)
    assert stmt.name == "users"
    assert len(stmt.columns) == 2
    assert stmt.columns[0].name == "id"
    assert stmt.columns[1].type_name == "TEXT"


def test_parse_insert():
    stmt = parse("INSERT INTO users VALUES (1, 'alice')")
    assert isinstance(stmt, Insert)
    assert stmt.table == "users"
    assert stmt.values == [1, "alice"]


def test_parse_select_star():
    stmt = parse("SELECT * FROM users")
    assert isinstance(stmt, Select)
    assert stmt.table == "users"
    assert stmt.columns is None
    assert stmt.where is None


def test_parse_select_with_where():
    stmt = parse("SELECT name FROM users WHERE id = 42")
    assert isinstance(stmt, Select)
    assert stmt.columns == ["name"]
    assert isinstance(stmt.where, WhereClause)
    assert stmt.where.column == "id"
    assert stmt.where.op == "="
    assert stmt.where.value == 42


def test_parse_invalid_sql():
    with pytest.raises(ParseError):
        parse("DROP TABLE users")
