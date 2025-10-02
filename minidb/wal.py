"""Write-ahead log for crash recovery."""

from __future__ import annotations

import json
import os
import struct
from enum import IntEnum
from pathlib import Path
from typing import Any, Iterator

WAL_MAGIC = b"MINIWAL1"
WAL_HEADER = struct.Struct("!8sI")  # magic, payload_length
WAL_RECORD = struct.Struct("!B")  # record_type byte


class RecordType(IntEnum):
    BEGIN = 1
    COMMIT = 2
    ABORT = 3
    INSERT = 10
    DELETE = 11
    CREATE_TABLE = 12
    CHECKPOINT = 20


class WAL:
    """Append-only write-ahead log with JSON payloads."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._file = None
        self._pending_txn: list[dict[str, Any]] = []

    def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self.path, "ab+")

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None

    def __enter__(self) -> WAL:
        self.open()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _write_record(self, record_type: RecordType, payload: dict[str, Any] | None = None) -> None:
        if self._file is None:
            raise RuntimeError("WAL is not open")
        body = json.dumps(payload or {}, separators=(",", ":")).encode("utf-8")
        header = WAL_HEADER.pack(WAL_MAGIC, len(body) + 1)
        self._file.write(header)
        self._file.write(WAL_RECORD.pack(int(record_type)))
        self._file.write(body)
        self._file.flush()
        os.fsync(self._file.fileno())

    def begin(self) -> None:
        self._pending_txn = []
        self._write_record(RecordType.BEGIN)

    def append(self, record_type: RecordType, payload: dict[str, Any]) -> None:
        self._pending_txn.append({"type": int(record_type), "payload": payload})
        self._write_record(record_type, payload)

    def commit(self) -> None:
        self._write_record(RecordType.COMMIT)
        self._pending_txn = []

    def abort(self) -> None:
        self._write_record(RecordType.ABORT)
        self._pending_txn = []

    def checkpoint(self, state: dict[str, Any]) -> None:
        self._write_record(RecordType.CHECKPOINT, state)

    def iter_records(self) -> Iterator[tuple[RecordType, dict[str, Any]]]:
        """Yield all records from the log file."""
        if not self.path.exists():
            return
        with open(self.path, "rb") as f:
            while True:
                header_bytes = f.read(WAL_HEADER.size)
                if not header_bytes:
                    break
                if len(header_bytes) < WAL_HEADER.size:
                    break
                magic, length = WAL_HEADER.unpack(header_bytes)
                if magic != WAL_MAGIC:
                    break
                type_byte = f.read(WAL_RECORD.size)
                if len(type_byte) < WAL_RECORD.size:
                    break
                (record_type_int,) = WAL_RECORD.unpack(type_byte)
                payload_bytes = f.read(length - 1)
                try:
                    payload = json.loads(payload_bytes.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    payload = {}
                yield RecordType(record_type_int), payload

    def replay_committed(self) -> list[tuple[RecordType, dict[str, Any]]]:
        """Return data records from committed transactions (skip uncommitted)."""
        committed: list[tuple[RecordType, dict[str, Any]]] = []
        in_txn = False
        txn_records: list[tuple[RecordType, dict[str, Any]]] = []

        for record_type, payload in self.iter_records():
            if record_type == RecordType.BEGIN:
                in_txn = True
                txn_records = []
            elif record_type == RecordType.COMMIT:
                committed.extend(txn_records)
                in_txn = False
                txn_records = []
            elif record_type == RecordType.ABORT:
                in_txn = False
                txn_records = []
            elif record_type == RecordType.CHECKPOINT:
                pass
            elif in_txn:
                txn_records.append((record_type, payload))
            else:
                # standalone record outside txn
                committed.append((record_type, payload))
        return committed

    def truncate(self) -> None:
        """Clear the WAL after checkpoint."""
        if self._file:
            self._file.close()
        with open(self.path, "wb"):
            pass
        self.open()
