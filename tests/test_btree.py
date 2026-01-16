"""Tests for B-tree index."""

from __future__ import annotations

import tempfile
from pathlib import Path

from minidb.btree import BTree
from minidb.storage import PageStorage


def test_btree_insert_and_search():
    with tempfile.TemporaryDirectory() as tmp:
        storage = PageStorage(Path(tmp) / "data.db")
        storage.open()
        tree = BTree(storage)

        tree.insert(10, "a")
        tree.insert(20, "b")
        tree.insert(5, "c")

        assert tree.search(10) == "a"
        assert tree.search(20) == "b"
        assert tree.search(5) == "c"
        assert tree.search(99) is None
        storage.close()


def test_btree_update_existing_key():
    with tempfile.TemporaryDirectory() as tmp:
        storage = PageStorage(Path(tmp) / "data.db")
        storage.open()
        tree = BTree(storage)
        tree.insert(1, "old")
        tree.insert(1, "new")
        assert tree.search(1) == "new"
        storage.close()


def test_btree_delete():
    with tempfile.TemporaryDirectory() as tmp:
        storage = PageStorage(Path(tmp) / "data.db")
        storage.open()
        tree = BTree(storage)
        tree.insert(1, "a")
        tree.insert(2, "b")
        assert tree.delete(1) is True
        assert tree.search(1) is None
        assert tree.search(2) == "b"
        storage.close()


def test_btree_range_scan():
    with tempfile.TemporaryDirectory() as tmp:
        storage = PageStorage(Path(tmp) / "data.db")
        storage.open()
        tree = BTree(storage)
        for i in [1, 3, 5, 7, 9]:
            tree.insert(i, f"v{i}")
        result = tree.range_scan(3, 7)
        assert result == [(3, "v3"), (5, "v5"), (7, "v7")]
        storage.close()
