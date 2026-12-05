import threading

from nfc_start import queue

SETUP = {"id": "praca", "name": "Praca", "steps": []}


def test_push_and_pop(tmp_path):
    q = tmp_path / "state" / "queue.jsonl"
    queue.push(q, SETUP, source="nfc", now=100)
    queue.push(q, {**SETUP, "name": "Druga"}, now=101)
    assert len(queue.peek(q)) == 2
    items = queue.pop_all(q, now=102)
    assert [i["setup"]["name"] for i in items] == ["Praca", "Druga"]
    assert items[0]["source"] == "nfc"
    assert queue.pop_all(q) == []


def test_pop_missing_file(tmp_path):
    assert queue.pop_all(tmp_path / "brak.jsonl") == []
    assert queue.peek(tmp_path / "brak.jsonl") == []


def test_ttl_drops_old_commands(tmp_path):
    q = tmp_path / "queue.jsonl"
    queue.push(q, SETUP, now=0)
    queue.push(q, SETUP, now=1000)
    items = queue.pop_all(q, ttl_seconds=500, now=1100)
    assert len(items) == 1
    assert items[0]["created"] == 1000


def test_corrupted_lines_are_skipped(tmp_path):
    q = tmp_path / "queue.jsonl"
    queue.push(q, SETUP, now=1)
    with q.open("a") as f:
        f.write("{niepełny json\n")
        f.write('{"bez_setupu": 1}\n')
    queue.push(q, SETUP, now=2)
    assert len(queue.pop_all(q, now=3)) == 2


def test_file_permissions(tmp_path):
    q = tmp_path / "queue.jsonl"
    queue.push(q, SETUP)
    assert (q.stat().st_mode & 0o777) == 0o600


def test_concurrent_push(tmp_path):
    q = tmp_path / "queue.jsonl"
    threads = [threading.Thread(target=queue.push, args=(q, SETUP)) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(queue.pop_all(q)) == 20
