import pytest

from app import synonyms
from app.db import connect, init_db
from app.learn import english_ok
from app.llm import LLMError


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    return c


def test_the_list_meaning_needs_no_ai(conn, monkeypatch):
    monkeypatch.setattr(synonyms, "call_json", lambda *a, **k: pytest.fail("no AI call expected"))
    assert synonyms.check(conn, "냉장고", "refrigerator", "the refrigerator", english_ok, set()) == {
        "correct": True, "note": None}


def test_a_synonym_is_asked_once_and_saved(conn, monkeypatch):
    calls = []

    def fake(purpose, system, prompt, schema, **kwargs):
        calls.append(prompt)
        return {"correct": True, "reason": "Fridge is a short word for refrigerator."}

    monkeypatch.setattr(synonyms, "call_json", fake)
    first = synonyms.check(conn, "냉장고", "refrigerator", "Fridge", english_ok, set())
    again = synonyms.check(conn, "냉장고", "refrigerator", "fridge", english_ok, set())
    assert first["correct"] and again == first and len(calls) == 1
    assert "checked by AI" in first["note"]


def test_a_refused_answer_stays_wrong(conn, monkeypatch):
    monkeypatch.setattr(synonyms, "call_json", lambda *a, **k: {"correct": False, "reason": "A freezer is different."})
    assert synonyms.check(conn, "냉장고", "refrigerator", "freezer", english_ok, set()) == {"correct": False, "note": None}


def test_no_ai_means_wrong_and_nothing_saved(conn, monkeypatch):
    def broken(*a, **k):
        raise LLMError("no key")

    monkeypatch.setattr(synonyms, "call_json", broken)
    assert not synonyms.check(conn, "냉장고", "refrigerator", "fridge", english_ok, set())["correct"]
    assert conn.execute("SELECT COUNT(*) FROM meaning_judgments").fetchone()[0] == 0
