"""Tests for query engine."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from minidb.engine import Database


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "db")
    database.open()
    yield database
    database.close()


def test_create_and_insert(db: Database):
    db.execute("CREATE TABLE users (id INT, name TEXT)")
    msg = db.execute("INSERT INTO users VALUES (1, 'alice')")
    assert "Inserted row" in msg


def test_select_all(db: Database):
    db.execute("CREATE TABLE users (id INT, name TEXT)")
    db.execute("INSERT INTO users VALUES (1, 'alice')")
    db.execute("INSERT INTO users VALUES (2, 'bob')")
    rows = db.execute("SELECT * FROM users")
    assert len(rows) == 2
    names = {r["name"] for r in rows}
    assert names == {"alice", "bob"}


def test_select_with_where(db: Database):
    db.execute("CREATE TABLE users (id INT, name TEXT)")
    db.execute("INSERT INTO users VALUES (1, 'alice')")
    db.execute("INSERT INTO users VALUES (2, 'bob')")
    rows = db.execute("SELECT name FROM users WHERE id = 2")
    assert rows == [{"name": "bob"}]


def test_index_lookup(db: Database):
    db.execute("CREATE TABLE users (id INT, name TEXT)")
    db.execute("INSERT INTO users VALUES (10, 'ten')")
    row = db.get_by_id("users", 10)
    assert row == {"id": 10, "name": "ten"}


def test_recovery_after_reopen(tmp_path: Path):
    path = tmp_path / "db"
    with Database(path) as db:
        db.execute("CREATE TABLE items (id INT, val TEXT)")
        db.execute("INSERT INTO items VALUES (1, 'x')")

    with Database(path) as db:
        rows = db.execute("SELECT * FROM items")
        assert len(rows) == 1
        assert rows[0]["val"] == "x"


def test_duplicate_table_raises(db: Database):
    db.execute("CREATE TABLE t (id INT)")
    with pytest.raises(ValueError):
        db.execute("CREATE TABLE t (id INT)")
