"""Simple page-based file storage."""

from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import BinaryIO

PAGE_SIZE = 4096
PAGE_HEADER = struct.Struct("!I")  # page_id stored at offset 0


class PageStorage:
    """Fixed-size page storage backed by a single file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._file: BinaryIO | None = None
        self._page_count = 0

    def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        exists = self.path.exists()
        self._file = open(self.path, "r+b") if exists else open(self.path, "w+b")
        if exists:
            self._page_count = os.path.getsize(self.path) // PAGE_SIZE
        else:
            self._page_count = 0

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None

    def __enter__(self) -> PageStorage:
        self.open()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @property
    def page_count(self) -> int:
        return self._page_count

    def _ensure_open(self) -> BinaryIO:
        if self._file is None:
            raise RuntimeError("Storage is not open")
        return self._file

    def read_page(self, page_id: int) -> bytes:
        f = self._ensure_open()
        if page_id < 0 or page_id >= self._page_count:
            raise IndexError(f"Page {page_id} out of range (0..{self._page_count - 1})")
        f.seek(page_id * PAGE_SIZE)
        data = f.read(PAGE_SIZE)
        if len(data) != PAGE_SIZE:
            raise IOError(f"Short read on page {page_id}")
        return data

    def write_page(self, page_id: int, data: bytes) -> None:
        if len(data) != PAGE_SIZE:
            raise ValueError(f"Page data must be exactly {PAGE_SIZE} bytes")
        f = self._ensure_open()
        if page_id > self._page_count:
            raise IndexError(f"Cannot write page {page_id}; next available is {self._page_count}")
        f.seek(page_id * PAGE_SIZE)
        f.write(data)
        f.flush()
        if page_id == self._page_count:
            self._page_count += 1

    def allocate_page(self) -> int:
        """Return a new page id filled with zero bytes."""
        page_id = self._page_count
        self.write_page(page_id, bytes(PAGE_SIZE))
        return page_id

    def sync(self) -> None:
        f = self._ensure_open()
        f.flush()
        os.fsync(f.fileno())
