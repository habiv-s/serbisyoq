import pytest

from app.dsa.structures import (
    CounterSlotArray,
    FifoQueue,
    ServiceFlowGraph,
    TicketList,
    TicketTrie,
    UndoStack,
)
from app.services.categorizer import categorize_purpose
from app.utils import display_queue_number, normalize_ph_phone, normalize_queue_number


def test_fifo_queue_operations():
    q = FifoQueue()
    q.enqueue({"queue_number": "R-001"})
    q.enqueue({"queue_number": "R-002"})
    q.enqueue({"queue_number": "R-003"})
    assert len(q) == 3
    assert q.peek()["queue_number"] == "R-001"

    removed = q.remove_where(lambda item: item["queue_number"] == "R-002")
    assert removed["queue_number"] == "R-002"
    assert len(q) == 2

    assert q.dequeue()["queue_number"] == "R-001"
    assert q.dequeue()["queue_number"] == "R-003"
    assert q.dequeue() is None


def test_undo_stack_lifo_and_bound():
    stack = UndoStack(max_size=2)
    stack.push({"id": 1})
    stack.push({"id": 2})
    stack.push({"id": 3})
    assert stack.size == 2
    assert stack.pop()["id"] == 3
    assert stack.pop()["id"] == 2
    assert stack.pop() is None


def test_ticket_trie_prefix_search():
    trie = TicketTrie()
    trie.insert("R-001", "R-001")
    trie.insert("R-002", "R-002")
    trie.insert("Juan Dela Cruz", "R-001")
    assert sorted(trie.search_prefix("r-00")) == ["R-001", "R-002"]
    assert trie.search_prefix("juan") == ["R-001"]
    assert trie.search_prefix("zzz") == []


def test_service_flow_graph_and_slots_and_list():
    g = ServiceFlowGraph()
    g.add_edge("E", "J")
    g.add_edge("E", "L")
    assert g.can_transition("E", "J") is True
    assert g.can_transition("J", "E") is False
    assert g.next_steps("E") == ["J", "L"]

    slots = CounterSlotArray(capacity=4)
    slots.set_slot(0, {"counter_number": 1})
    assert slots.get_slot(0)["counter_number"] == 1
    with pytest.raises(IndexError):
        slots.set_slot(9, {})

    tlist = TicketList()
    tlist.upsert({"queue_number": "P-001", "status": "WAITING"})
    tlist.upsert({"queue_number": "P-001", "status": "CALLED"})
    assert len(tlist) == 1
    assert len(tlist.filter_by_status("CALLED")) == 1


def test_categorizer_all_9_carmona_peso_services():
    codes = {"J", "L", "S", "R", "K", "C", "E", "D", "P", "O"}
    assert categorize_purpose("Joining upcoming mega job fair", codes) == "J"
    assert categorize_purpose("In-house local recruitment activity LRA", codes) == "L"
    assert categorize_purpose("Overseas SRA permit special recruitment", codes) == "S"
    assert categorize_purpose("Need recommendation letter and NSRP", codes) == "R"
    assert categorize_purpose("Kasama ka kabataan application", codes) == "K"
    assert categorize_purpose("Unpaid salary labor complaint settlement", codes) == "C"
    assert categorize_purpose("Employer accreditation and PhilJobNet", codes) == "E"
    assert categorize_purpose("Distressed OFW repatriation OWWA assistance", codes) == "D"
    assert categorize_purpose("Applying for DOLE-SPES student summer job", codes) == "P"
    assert categorize_purpose("Asking about office schedule", codes) == "O"


def test_formatting_and_phone_helpers():
    assert normalize_ph_phone("0917-123-4567") == "+639171234567"
    assert normalize_ph_phone("639171234567") == "+639171234567"
    assert normalize_queue_number("r 1") == "R-001"
    assert display_queue_number("R-001") == "R 001"
