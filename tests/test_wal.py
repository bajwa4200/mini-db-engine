"""Tests for write-ahead log."""

from __future__ import annotations

import tempfile
from pathlib import Path

from minidb.wal import RecordType, WAL


def test_wal_append_and_replay():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.wal"
        wal = WAL(path)
        wal.open()
        wal.begin()
        wal.append(RecordType.INSERT, {"table": "users", "row": {"id": 1}})
        wal.append(RecordType.INSERT, {"table": "users", "row": {"id": 2}})
        wal.commit()
        wal.close()

        wal2 = WAL(path)
        records = wal2.replay_committed()
        assert len(records) == 2
        assert records[0][0] == RecordType.INSERT
        assert records[0][1]["row"]["id"] == 1


def test_wal_abort_not_replayed():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.wal"
        wal = WAL(path)
        wal.open()
        wal.begin()
        wal.append(RecordType.INSERT, {"table": "t", "row": {"id": 99}})
        wal.abort()
        wal.close()

        records = WAL(path).replay_committed()
        assert records == []


def test_wal_checkpoint():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.wal"
        wal = WAL(path)
        wal.open()
        state = {"tables": {"users": {"rows": {"1": {"id": 1}}}}}
        wal.checkpoint(state)
        wal.close()

        found = False
        for rtype, payload in WAL(path).iter_records():
            if rtype == RecordType.CHECKPOINT:
                assert payload["tables"]["users"]["rows"]["1"]["id"] == 1
                found = True
        assert found
