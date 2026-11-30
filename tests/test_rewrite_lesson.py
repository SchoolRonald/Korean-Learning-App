import json

import pytest

from app import grammar, practice
from app.db import connect, init_db
from app.llm import LLMError
from app.rewrite_lesson import rewrite
from tests.test_grammar import explanation_data

NUMBERS = "numbers-two-systems"


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "test.db")
    init_db(c)
    return c


def lesson_teaching(words):
    data = explanation_data()
    data["sections"][0]["table"] = [{"when": "w", "form": word, "example": "예"} for word in words]
    return data


def use(monkeypatch, data):
    prompts = []

    def fake(purpose, system, prompt, schema, **kwargs):
        prompts.append(prompt)
        return data

    monkeypatch.setattr(grammar, "call_json", fake)
    return prompts


@pytest.mark.parametrize("point_id", ["numbers-two-systems", "counters", "colors"])
def test_set_points_list_what_the_lesson_must_teach(point_id):
    assert len(grammar.get_point(point_id)["covers"]) > 10


def test_numbers_cover_both_systems_up_to_ten_thousand():
    covers = grammar.get_point(NUMBERS)["covers"]
    assert {"넷", "열", "아흔", "사", "십", "백", "천", "만", "영"} <= set(covers)


def test_the_prompt_names_the_required_words(conn, monkeypatch):
    prompts = use(monkeypatch, lesson_teaching(grammar.get_point(NUMBERS)["covers"]))
    grammar.lesson(conn, NUMBERS)
    assert "The lesson must teach all of: 하나, 둘, 셋, 넷" in prompts[0]


def test_a_lesson_that_stops_at_three_is_refused_and_not_saved(conn, monkeypatch):
    use(monkeypatch, lesson_teaching(["하나", "둘 / 셋", "일, 이, 삼"]))
    with pytest.raises(LLMError, match="left out"):
        grammar.lesson(conn, NUMBERS)
    assert conn.execute("SELECT count(*) FROM grammar_explanations").fetchone()[0] == 0


def test_a_word_inside_a_longer_word_does_not_count():
    content = {"sections": [{"table": [{"form": "삼백", "example": "일곱"}]}]}
    assert grammar.missing_words(content, ["삼", "일", "삼백"]) == ["삼", "일"]


def test_a_custom_explanation_need_not_cover_everything(conn, monkeypatch):
    use(monkeypatch, lesson_teaching(["하나"]))
    assert grammar.custom_explanation(conn, NUMBERS, "just the number one")


def save_old(conn):
    old = json.dumps({"intro": "old", "sections": [], "mistakes": []})
    conn.execute("INSERT INTO grammar_explanations (point_id, style, content, created_at) VALUES (?, 'lesson', ?, 'x')",
                 (NUMBERS, old))
    for _ in range(2):
        conn.execute("INSERT INTO grammar_items (point_id, type, prompt, answers, reason, created_at, checked) "
                     "VALUES (?, 'fill', ?, ?, 'r', 'x', ?)",
                     (NUMBERS, json.dumps({"sentence": "___예요.", "english": "e"}), json.dumps(["하나"]),
                      json.dumps({"verdict": "keep"})))
    practice.record(conn, NUMBERS, 1, "practice", "하나", "correct")


def styles(conn):
    return [r[0] for r in conn.execute("SELECT style FROM grammar_explanations ORDER BY id")]


def test_rewrite_keeps_the_old_lesson_and_retires_unanswered_items(conn, monkeypatch):
    save_old(conn)
    use(monkeypatch, lesson_teaching(grammar.get_point(NUMBERS)["covers"]))
    rewrite(conn, NUMBERS)
    assert styles(conn) == ["replaced", "lesson"]
    assert grammar.lesson(conn, NUMBERS)["intro"] == "Look at these."
    assert grammar.custom_explanations(conn, NUMBERS) == []
    assert practice.unseen_items(conn, NUMBERS) == []
    answered = conn.execute("SELECT checked FROM grammar_items WHERE id = 1").fetchone()[0]
    assert json.loads(answered)["verdict"] == "keep"


def test_a_failed_rewrite_changes_nothing(conn, monkeypatch):
    save_old(conn)
    use(monkeypatch, lesson_teaching(["하나"]))
    with pytest.raises(LLMError):
        rewrite(conn, NUMBERS)
    assert styles(conn) == ["lesson"] and len(practice.unseen_items(conn, NUMBERS)) == 1
