"""
Core Data Structures & Algorithms (DSA) used by SerbisyoQ.

- FifoQueue         -> Queue (first-in, first-out) of waiting tickets per service letter
- UndoStack         -> Stack (last-in, first-out) of recent staff actions for "Undo"
- TicketTrie        -> Tree (prefix tree) for fast search by queue number or applicant name
- ServiceFlowGraph  -> Graph (adjacency list) of related PESO services / referral paths
- CounterSlotArray  -> Array (fixed size) of physical service counters
- TicketList        -> List of today's tickets for processing and display
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any


class _Node:
    __slots__ = ("value", "next")

    def __init__(self, value: Any) -> None:
        self.value = value
        self.next: _Node | None = None


class FifoQueue:
    """Singly linked list queue: O(1) enqueue and dequeue."""

    def __init__(self) -> None:
        self._head: _Node | None = None
        self._tail: _Node | None = None
        self._size = 0

    def enqueue(self, value: Any) -> int:
        node = _Node(value)
        if self._tail is None:
            self._head = self._tail = node
        else:
            self._tail.next = node
            self._tail = node
        self._size += 1
        return self._size

    def dequeue(self) -> Any | None:
        if self._head is None:
            return None
        value = self._head.value
        self._head = self._head.next
        if self._head is None:
            self._tail = None
        self._size -= 1
        return value

    def peek(self) -> Any | None:
        return self._head.value if self._head else None

    def remove_where(self, predicate: Callable[[Any], bool]) -> Any | None:
        """Remove and return the first value matching `predicate` (O(n))."""
        prev: _Node | None = None
        curr = self._head
        while curr is not None:
            if predicate(curr.value):
                if prev is None:
                    self._head = curr.next
                else:
                    prev.next = curr.next
                if curr is self._tail:
                    self._tail = prev
                self._size -= 1
                return curr.value
            prev, curr = curr, curr.next
        return None

    def __contains__(self, value: Any) -> bool:
        return any(item == value for item in self)

    def __iter__(self) -> Iterator[Any]:
        curr = self._head
        while curr is not None:
            yield curr.value
            curr = curr.next

    def __len__(self) -> int:
        return self._size

    def to_list(self) -> list[Any]:
        return list(self)


class UndoStack:
    """Bounded LIFO stack; the oldest entry is dropped when full."""

    def __init__(self, max_size: int = 50) -> None:
        self.max_size = max_size
        self._items: list[Any] = []

    def push(self, item: Any) -> None:
        if len(self._items) >= self.max_size:
            self._items.pop(0)
        self._items.append(item)

    def pop(self) -> Any | None:
        return self._items.pop() if self._items else None

    def peek(self) -> Any | None:
        return self._items[-1] if self._items else None

    def to_list(self) -> list[Any]:
        """Newest first."""
        return list(reversed(self._items))

    @property
    def size(self) -> int:
        return len(self._items)

    def __len__(self) -> int:
        return len(self._items)


class _TrieNode:
    __slots__ = ("children", "keys")

    def __init__(self) -> None:
        self.children: dict[str, _TrieNode] = {}
        self.keys: dict[str, None] = {}  # insertion-ordered set


class TicketTrie:
    """Prefix tree: O(L) lookup where L is the length of the typed prefix."""

    def __init__(self) -> None:
        self._root = _TrieNode()

    def insert(self, term: str, key: str) -> None:
        text = str(term or "").strip().lower()
        if not text:
            return
        node = self._root
        for char in text:
            node = node.children.setdefault(char, _TrieNode())
            node.keys[key] = None

    def search_prefix(self, prefix: str, limit: int = 20) -> list[str]:
        text = str(prefix or "").strip().lower()
        if not text:
            return []
        node = self._root
        for char in text:
            node = node.children.get(char)
            if node is None:
                return []
        return list(node.keys)[:limit]


class ServiceFlowGraph:
    """Directed graph (adjacency list) of service-to-service referral paths."""

    def __init__(self) -> None:
        self._adjacency: dict[str, set[str]] = {}

    def add_node(self, node: str) -> None:
        self._adjacency.setdefault(node, set())

    def add_edge(self, source: str, target: str) -> None:
        self.add_node(source)
        self.add_node(target)
        self._adjacency[source].add(target)

    def can_transition(self, source: str, target: str) -> bool:
        return target in self._adjacency.get(source, set())

    def next_steps(self, node: str) -> list[str]:
        return sorted(self._adjacency.get(node, set()))

    def to_dict(self) -> dict[str, list[str]]:
        return {node: sorted(edges) for node, edges in self._adjacency.items()}


class CounterSlotArray:
    """Fixed-size array of physical counter slots (index = counter_number - 1)."""

    def __init__(self, capacity: int = 12) -> None:
        self.capacity = capacity
        self._slots: list[Any | None] = [None] * capacity

    def set_slot(self, index: int, value: Any) -> None:
        if not 0 <= index < self.capacity:
            raise IndexError(f"Counter slot {index} out of bounds (0..{self.capacity - 1})")
        self._slots[index] = value

    def get_slot(self, index: int) -> Any | None:
        return self._slots[index] if 0 <= index < self.capacity else None

    def active(self) -> list[Any]:
        return [slot for slot in self._slots if slot is not None]


class TicketList:
    """Ordered list of ticket dicts with upsert-by-key."""

    def __init__(self, items: list[dict] | None = None) -> None:
        self._items: list[dict] = list(items or [])

    def add(self, item: dict) -> None:
        self._items.append(item)

    def upsert(self, item: dict, key: str = "queue_number") -> None:
        for index, existing in enumerate(self._items):
            if existing.get(key) == item.get(key):
                self._items[index] = item
                return
        self._items.append(item)

    def filter_by_status(self, status: str) -> list[dict]:
        return [item for item in self._items if item.get("status") == status]

    def to_list(self) -> list[dict]:
        return list(self._items)

    def __len__(self) -> int:
        return len(self._items)
