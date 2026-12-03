/**
 * Core Data Structures & Algorithms (DSA) implementations for SerbisyoQ.
 * Demonstrates Queue (FIFO), Stack (LIFO), Tree (Trie), Graph, Array, and List.
 */

class QueueNode {
  constructor(value) {
    this.value = value;
    this.next = null;
  }
}

/**
 * Singly-linked FIFO Queue for O(1) enqueue and dequeue per service category.
 */
export class FifoQueue {
  constructor() {
    this.head = null;
    this.tail = null;
    this._size = 0;
  }

  enqueue(item) {
    const node = new QueueNode(item);
    if (!this.tail) {
      this.head = node;
      this.tail = node;
    } else {
      this.tail.next = node;
      this.tail = node;
    }
    this._size += 1;
    return this._size;
  }

  dequeue() {
    if (!this.head) return null;
    const value = this.head.value;
    this.head = this.head.next;
    if (!this.head) this.tail = null;
    this._size -= 1;
    return value;
  }

  peek() {
    return this.head ? this.head.value : null;
  }

  removeByPredicate(predicate) {
    if (!this.head) return null;
    if (predicate(this.head.value)) {
      return this.dequeue();
    }
    let prev = this.head;
    let curr = this.head.next;
    while (curr) {
      if (predicate(curr.value)) {
        prev.next = curr.next;
        if (curr === this.tail) this.tail = prev;
        this._size -= 1;
        return curr.value;
      }
      prev = curr;
      curr = curr.next;
    }
    return null;
  }

  toArray() {
    const result = [];
    let curr = this.head;
    while (curr) {
      result.push(curr.value);
      curr = curr.next;
    }
    return result;
  }

  get size() {
    return this._size;
  }
}

/**
 * Bounded LIFO Stack for tracking recent administrative counter actions (Undo history).
 */
export class UndoStack {
  constructor(maxSize = 50) {
    this.maxSize = maxSize;
    this.items = [];
  }

  push(action) {
    if (this.items.length >= this.maxSize) {
      this.items.shift();
    }
    this.items.push(action);
  }

  pop() {
    return this.items.length > 0 ? this.items.pop() : null;
  }

  peek() {
    return this.items.length > 0 ? this.items[this.items.length - 1] : null;
  }

  toArray() {
    return [...this.items].reverse();
  }

  get size() {
    return this.items.length;
  }
}

class TrieNode {
  constructor() {
    this.children = new Map();
    this.keys = new Set();
  }
}

/**
 * Prefix Tree (Trie) for fast O(L) prefix search of queue numbers and applicant names.
 */
export class TicketTrie {
  constructor() {
    this.root = new TrieNode();
  }

  insert(term, ticketKey) {
    const normalized = String(term || '').trim().toLowerCase();
    if (!normalized) return;
    let node = this.root;
    for (const ch of normalized) {
      if (!node.children.has(ch)) {
        node.children.set(ch, new TrieNode());
      }
      node = node.children.get(ch);
      node.keys.add(ticketKey);
    }
  }

  searchPrefix(prefix, limit = 20) {
    const normalized = String(prefix || '').trim().toLowerCase();
    if (!normalized) return [];
    let node = this.root;
    for (const ch of normalized) {
      if (!node.children.has(ch)) return [];
      node = node.children.get(ch);
    }
    return Array.from(node.keys).slice(0, limit);
  }
}

/**
 * Directed Graph (Adjacency List) modeling PESO service workflow transitions.
 */
export class ServiceFlowGraph {
  constructor() {
    this.adjacency = new Map();
  }

  addNode(node) {
    if (!this.adjacency.has(node)) {
      this.adjacency.set(node, new Set());
    }
  }

  addEdge(from, to) {
    this.addNode(from);
    this.addNode(to);
    this.adjacency.get(from).add(to);
  }

  canTransition(from, to) {
    return this.adjacency.has(from) && this.adjacency.get(from).has(to);
  }

  getNextSteps(node) {
    return this.adjacency.has(node) ? Array.from(this.adjacency.get(node)) : [];
  }

  toObject() {
    const out = {};
    for (const [node, edges] of this.adjacency.entries()) {
      out[node] = Array.from(edges);
    }
    return out;
  }
}

/**
 * Fixed-size Array wrapper representing physical PESO service counter slots.
 */
export class CounterSlotArray {
  constructor(capacity = 10) {
    this.capacity = capacity;
    this.slots = new Array(capacity).fill(null);
  }

  setSlot(index, counterState) {
    if (index < 0 || index >= this.capacity) {
      throw new RangeError(`Counter slot index ${index} out of bounds (0..${this.capacity - 1})`);
    }
    this.slots[index] = counterState;
  }

  getSlot(index) {
    if (index < 0 || index >= this.capacity) return null;
    return this.slots[index];
  }

  toActiveArray() {
    return this.slots.filter(Boolean);
  }
}

/**
 * Ordered List container for active queue tickets displayed on portals and monitors.
 */
export class TicketList {
  constructor(items = []) {
    this.items = [...items];
  }

  add(item) {
    this.items.push(item);
  }

  upsert(item, keyField = 'queue_number') {
    const idx = this.items.findIndex((x) => x[keyField] === item[keyField]);
    if (idx >= 0) {
      this.items[idx] = item;
    } else {
      this.items.push(item);
    }
  }

  filterByStatus(status) {
    return this.items.filter((x) => x.status === status);
  }

  toArray() {
    return [...this.items];
  }
}
