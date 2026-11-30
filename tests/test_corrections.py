import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import practice, sentences
from app.memory import word_stats
from tests.test_practice import POINT as POINT_RECORD, FakeAI, answer, item

POINT = POINT_RECORD["id"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "db_path", tmp_path / "test.db")
    monkeypatch.setattr(practice, "call_json", FakeAI())
    with TestClient(main.app) as c:
        conn = main.db()
        conn.executemany("INSERT INTO words (hangul, english, lesson) VALUES (?, ?, 1)",
                         [("물", "water"), ("저", "I, me (formal)"), ("저", "that (far away)"), ("딸", "daughter")])
        conn.execute("INSERT INTO learned (word_id, learned_at) SELECT id, '2026-10-01' FROM words")
        conn.commit()
        yield c


def rows(query):
    return [tuple(r) for r in main.db().execute(query)]


def word(hangul):
    return next(w for w in word_stats(main.db()) if w["hangul"] == hangul)


def graded_sentence(client, monkeypatch):
    """A saved sentence about 물, answered and graded wrong by the AI."""
    conn = main.db()
    cur = conn.execute(
        """INSERT INTO sentences (english, korean_ref, word_ids, grammar, created_at)
           VALUES ('I drink water.', '물을 마셔요.', '[1]', ?, 'now')""", (f'["{POINT}"]',))
    conn.commit()
    monkeypatch.setattr(sentences, "call_json", lambda *a, **k: {
        "verdict": "incorrect", "reason": "No.", "wrong_words": ["물"], "wrong_points": [POINT]})
    result = client.post("/api/sentence/answer", json={"sentence_id": cur.lastrowid, "answer": "물 마셔요"}).json()
    return cur.lastrowid, result


def test_i_was_right_turns_every_sentence_verdict_around(client, monkeypatch):
    _, result = graded_sentence(client, monkeypatch)
    assert (word("물")["fails"], word("물")["confidence"]) == (1, 0)
    assert client.post("/api/sentence/accept", json={"attempt_id": result["attempt_id"]}).status_code == 200
    assert word("물")["fails"] == 0 and word("물")["confidence"] > 0.5
    assert rows("SELECT correct, graded_by FROM attempts") == [(1, "llm")]
    assert rows("SELECT verdict, correct FROM grammar_attempts") == [("correct", 1)]
    assert rows("SELECT kind FROM corrections") == [("accept_sentence",)]
    assert client.post("/api/sentence/accept", json={"attempt_id": result["attempt_id"]}).status_code == 400


def test_a_reported_sentence_is_gone_and_its_grades_with_it(client, monkeypatch):
    sentence_id, _ = graded_sentence(client, monkeypatch)
    assert client.post("/api/sentence/report", json={"sentence_id": sentence_id}).status_code == 200
    assert word("물")["attempts"] == 0 and word("물")["last_seen"] is None
    assert rows("SELECT * FROM attempts") == rows("SELECT * FROM grammar_attempts") == []
    assert rows("SELECT * FROM sentence_word_verdicts") == []
    assert list(main.db().execute(sentences.CANDIDATES, (None,))) == []
    assert client.post("/api/sentence/answer", json={"sentence_id": sentence_id, "answer": "x"}).status_code == 404


def test_i_was_right_on_a_grammar_answer(client):
    first = item(client)
    wrong = answer(client, first["id"], "아니")
    assert not wrong["correct"]
    accepted = client.post("/api/grammar/accept", json={"attempt_id": wrong["attempt_id"]}).json()
    assert accepted["confidence"] > wrong["confidence"]
    assert rows("SELECT verdict, correct FROM grammar_attempts") == [("correct", 1)]


def test_a_reported_item_is_never_served_again(client):
    first = item(client)
    answer(client, first["id"], "아니")
    assert client.post("/api/grammar/report", json={"item_id": first["id"]}).status_code == 200
    assert rows("SELECT * FROM grammar_attempts") == []
    assert item(client)["id"] != first["id"]
    assert first["id"] not in [r["id"] for r in practice.unseen_items(main.db(), POINT)]


def test_unknown_ids_are_not_found(client):
    for path, body in [("sentence/accept", {"attempt_id": 9}), ("grammar/accept", {"attempt_id": 9}),
                       ("recall/accept", {"attempt_id": 9}), ("sentence/report", {"sentence_id": 9}),
                       ("grammar/report", {"item_id": 9})]:
        assert client.post(f"/api/{path}", json=body).status_code == 404


def test_unlearning_keeps_the_answers(client):
    client.post("/api/answer", json={"word_id": 1, "answer": "물"})
    client.post("/api/learn/undo", json={"word_id": 1})
    assert not word("물")["learned"] and word("물")["attempts"] == 1
    client.post("/api/learn/done", json={"word_id": 1})
    assert word("물")["learned"] and word("물")["confidence"] > 0


def test_unlearning_a_grammar_point(client):
    client.post("/api/grammar/done", json={"point": POINT})
    assert client.post("/api/grammar/unlearn", json={"point": POINT}).status_code == 200
    assert rows("SELECT * FROM grammar_learned") == []


def test_meaning_practice_grades_records_and_can_be_corrected(client):
    asked = client.get("/api/recall/next").json()
    assert set(asked) == {"id", "hangul", "lesson"}
    wrong = client.post("/api/recall/answer", json={"word_id": 4, "answer": "laughter"}).json()
    assert not wrong["correct"] and wrong["confidence"] == 0
    accepted = client.post("/api/recall/accept", json={"attempt_id": wrong["attempt_id"]}).json()
    assert accepted["confidence"] == pytest.approx(2 / 3, abs=0.01)
    assert word("딸")["attempts"] == 0
    assert client.get("/api/dashboard").json()["goal"]["today"] == 1


@pytest.mark.parametrize("typed", ["I", "that"])
def test_a_spelling_with_two_meanings_accepts_either(client, typed):
    assert client.post("/api/recall/answer", json={"word_id": 2, "answer": typed}).json()["correct"]


def test_the_next_meaning_is_a_least_certain_one(client):
    for word_id, typed in [(1, "water"), (2, "I"), (3, "that")]:
        for _ in range(3):
            client.post("/api/recall/answer", json={"word_id": word_id, "answer": typed})
    conn = main.db()
    conn.execute("DELETE FROM learned WHERE word_id NOT IN (1, 4)")
    conn.commit()
    assert client.get("/api/recall/next?exclude=1").json()["id"] == 4


def test_word_list_has_both_confidences(client):
    client.post("/api/recall/answer", json={"word_id": 1, "answer": "water"})
    listed = {w["id"]: w for w in client.get("/api/words").json()}
    assert len(listed) == 4 and listed[1]["meaning_confidence"] > 0.5 and listed[1]["confidence"] == 0


def test_daily_review_leaves_out_what_has_nothing_to_practice(client):
    assert client.get("/api/daily").json() == {
        "goal": {"target": 20, "today": 0}, "plan": ["words", "words", "meanings", "words"]}
    client.post("/api/grammar/done", json={"point": POINT})
    assert "grammar" in client.get("/api/daily").json()["plan"]
    conn = main.db()
    conn.execute("DELETE FROM learned")
    conn.execute("DELETE FROM grammar_learned")
    conn.commit()
    assert client.get("/api/daily").json()["plan"] == []
