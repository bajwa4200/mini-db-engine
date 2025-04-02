"""B-tree index for integer keys."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

from minidb.storage import PAGE_SIZE

ORDER = 32  # max keys per node
NODE_HEADER = struct.Struct("!BBHI")  # is_leaf, key_count, next_leaf, reserved


@dataclass
class BTreeNode:
    page_id: int
    is_leaf: bool
    keys: list[int]
    values: list[Any]  # row ids in leaves; child page ids in internal nodes
    next_leaf: int | None = None  # leaf sibling pointer

    def to_bytes(self) -> bytes:
        payload = {
            "keys": self.keys,
            "values": self.values,
            "next_leaf": self.next_leaf,
        }
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        if len(raw) + NODE_HEADER.size > PAGE_SIZE:
            raise ValueError("Node exceeds page size")
        header = NODE_HEADER.pack(
            1 if self.is_leaf else 0,
            len(self.keys),
            self.next_leaf or 0,
            0,
        )
        return header + raw + bytes(PAGE_SIZE - len(header) - len(raw))

    @classmethod
    def from_bytes(cls, page_id: int, data: bytes) -> BTreeNode:
        is_leaf, key_count, next_leaf, _ = NODE_HEADER.unpack_from(data)
        raw = data[NODE_HEADER.size :].rstrip(b"\x00")
        payload = json.loads(raw.decode("utf-8"))
        nleaf = payload.get("next_leaf")
        if nleaf == 0:
            nleaf = None
        return cls(
            page_id=page_id,
            is_leaf=bool(is_leaf),
            keys=payload["keys"],
            values=payload["values"],
            next_leaf=nleaf,
        )


class BTree:
    """On-disk B-tree storing int keys mapped to JSON-serializable values."""

    def __init__(self, storage: Any, root_page_id: int | None = None) -> None:
        self.storage = storage
        if root_page_id is None:
            self.root_page_id = self._create_node(BTreeNode(0, True, [], []))
        else:
            self.root_page_id = root_page_id

    def _create_node(self, node: BTreeNode) -> int:
        page_id = self.storage.allocate_page()
        node.page_id = page_id
        self.storage.write_page(page_id, node.to_bytes())
        return page_id

    def _read_node(self, page_id: int) -> BTreeNode:
        return BTreeNode.from_bytes(page_id, self.storage.read_page(page_id))

    def _write_node(self, node: BTreeNode) -> None:
        self.storage.write_page(node.page_id, node.to_bytes())

    def _find_key_index(self, node: BTreeNode, key: int) -> int:
        lo, hi = 0, len(node.keys)
        while lo < hi:
            mid = (lo + hi) // 2
            if node.keys[mid] < key:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def search(self, key: int) -> Any | None:
        node = self._read_node(self.root_page_id)
        while not node.is_leaf:
            idx = self._find_key_index(node, key)
            child_idx = min(idx, len(node.values) - 1)
            node = self._read_node(node.values[child_idx])
        idx = self._find_key_index(node, key)
        if idx < len(node.keys) and node.keys[idx] == key:
            return node.values[idx]
        return None

    def insert(self, key: int, value: Any) -> None:
        root = self._read_node(self.root_page_id)
        if len(root.keys) >= ORDER - 1:
            new_root = BTreeNode(0, False, [], [self.root_page_id])
            self._split_child(new_root, 0)
            new_root.page_id = self._create_node(new_root)
            self.root_page_id = new_root.page_id
            self._insert_non_full(new_root, key, value)
        else:
            self._insert_non_full(root, key, value)

    def _insert_non_full(self, node: BTreeNode, key: int, value: Any) -> None:
        idx = self._find_key_index(node, key)
        if node.is_leaf:
            if idx < len(node.keys) and node.keys[idx] == key:
                node.values[idx] = value
            else:
                node.keys.insert(idx, key)
                node.values.insert(idx, value)
            self._write_node(node)
            return

        if len(self._read_node(node.values[idx]).keys) >= ORDER - 1:
            self._split_child(node, idx)
            if key > node.keys[idx]:
                idx += 1
            elif key == node.keys[idx]:
                self._insert_non_full(self._read_node(node.values[idx + 1]), key, value)
                return
        self._insert_non_full(self._read_node(node.values[idx]), key, value)

    def _split_child(self, parent: BTreeNode, idx: int) -> None:
        full = self._read_node(parent.values[idx])
        mid = (len(full.keys) - 1) // 2
        mid_key = full.keys[mid]

        if full.is_leaf:
            right = BTreeNode(
                0,
                True,
                full.keys[mid + 1 :],
                full.values[mid + 1 :],
                full.next_leaf,
            )
            full.keys = full.keys[:mid]
            full.values = full.values[:mid]
            right.page_id = self._create_node(right)
            full.next_leaf = right.page_id
        else:
            right = BTreeNode(0, False, full.keys[mid + 1 :], full.values[mid + 1 :])
            full.keys = full.keys[:mid]
            full.values = full.values[: mid + 1]
            right.page_id = self._create_node(right)

        self._write_node(full)

        parent.keys.insert(idx, mid_key)
        parent.values.insert(idx + 1, right.page_id)
        self._write_node(parent)

    def delete(self, key: int) -> bool:
        root = self._read_node(self.root_page_id)
        found = self._delete_from_node(root, key)
        if not root.is_leaf and len(root.keys) == 0 and len(root.values) == 1:
            self.root_page_id = root.values[0]
        return found

    def _delete_from_node(self, node: BTreeNode, key: int) -> bool:
        idx = self._find_key_index(node, key)
        if node.is_leaf:
            if idx < len(node.keys) and node.keys[idx] == key:
                node.keys.pop(idx)
                node.values.pop(idx)
                self._write_node(node)
                return True
            return False

        child = self._read_node(node.values[idx])
        if idx < len(node.keys) and node.keys[idx] == key:
            if child.is_leaf and child.keys:
                pred_key = child.keys[-1]
                pred_val = child.values[-1]
                child.keys.pop()
                child.values.pop()
                self._write_node(child)
                node.keys[idx] = pred_key
                self._write_node(node)
                return True
            return self._delete_from_node(child, key)
        return self._delete_from_node(child, key)

    def range_scan(self, low: int | None = None, high: int | None = None) -> list[tuple[int, Any]]:
        results: list[tuple[int, Any]] = []
        leaf_id = self._leftmost_leaf()
        while leaf_id is not None:
            node = self._read_node(leaf_id)
            for k, v in zip(node.keys, node.values):
                if low is not None and k < low:
                    continue
                if high is not None and k > high:
                    return results
                results.append((k, v))
            leaf_id = node.next_leaf
        return results

    def _leftmost_leaf(self) -> int:
        node = self._read_node(self.root_page_id)
        while not node.is_leaf:
            node = self._read_node(node.values[0])
        return node.page_id
