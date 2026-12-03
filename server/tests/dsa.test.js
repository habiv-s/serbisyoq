import test from 'node:test';
import assert from 'node:assert/strict';
import {
  FifoQueue,
  UndoStack,
  TicketTrie,
  ServiceFlowGraph,
  CounterSlotArray,
  TicketList,
} from '../src/dsa/structures.js';

test('FifoQueue enqueues, peeks, dequeues in FIFO order and removes by predicate', () => {
  const q = new FifoQueue();
  q.enqueue({ queue_number: 'P-001' });
  q.enqueue({ queue_number: 'P-002' });
  q.enqueue({ queue_number: 'P-003' });
  assert.equal(q.size, 3);
  assert.equal(q.peek().queue_number, 'P-001');

  const removed = q.removeByPredicate((x) => x.queue_number === 'P-002');
  assert.equal(removed.queue_number, 'P-002');
  assert.equal(q.size, 2);

  assert.equal(q.dequeue().queue_number, 'P-001');
  assert.equal(q.dequeue().queue_number, 'P-003');
  assert.equal(q.dequeue(), null);
});

test('UndoStack follows LIFO order and respects capacity', () => {
  const stack = new UndoStack(2);
  stack.push({ id: 1 });
  stack.push({ id: 2 });
  stack.push({ id: 3 });
  assert.equal(stack.size, 2);
  assert.equal(stack.pop().id, 3);
  assert.equal(stack.pop().id, 2);
  assert.equal(stack.pop(), null);
});

test('TicketTrie supports case-insensitive prefix search', () => {
  const trie = new TicketTrie();
  trie.insert('P-001', 'P-001');
  trie.insert('P-002', 'P-002');
  trie.insert('Juan Dela Cruz', 'P-001');

  assert.deepEqual(trie.searchPrefix('p-00').sort(), ['P-001', 'P-002']);
  assert.deepEqual(trie.searchPrefix('juan'), ['P-001']);
  assert.deepEqual(trie.searchPrefix('xyz'), []);
});

test('ServiceFlowGraph models directed service transitions', () => {
  const g = new ServiceFlowGraph();
  g.addEdge('P', 'L');
  g.addEdge('P', 'E');
  assert.equal(g.canTransition('P', 'L'), true);
  assert.equal(g.canTransition('L', 'P'), false);
  assert.deepEqual(g.getNextSteps('P').sort(), ['E', 'L']);
});

test('CounterSlotArray enforces bounds and TicketList upserts cleanly', () => {
  const slots = new CounterSlotArray(3);
  slots.setSlot(0, { counter_number: 1 });
  assert.equal(slots.getSlot(0).counter_number, 1);
  assert.throws(() => slots.setSlot(5, {}), RangeError);

  const list = new TicketList();
  list.upsert({ queue_number: 'S-001', status: 'WAITING' });
  list.upsert({ queue_number: 'S-001', status: 'CALLED' });
  assert.equal(list.toArray().length, 1);
  assert.equal(list.filterByStatus('CALLED').length, 1);
});
