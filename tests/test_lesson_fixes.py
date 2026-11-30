import random

import pytest

from app import grammar, practice
from app.db import connect, init_db


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "test.db")
    init_db(c)
    return c


def drilled(conn, point_id, tries=80):
    """The verb types of many conjugation items for a point."""
    from app import verbs
    classes = {hangul: cls for hangul, _, cls, _ in verbs.SEED}
    point = grammar.get_point(point_id)
    rng = random.Random(1)
    return {classes[practice.conjugate_item(conn, point, rng)["verb"]] for _ in range(tries)}


def test_the_first_verb_lesson_drills_only_regular_verbs(conn):
    for point_id in ("irregular-b", "present-tense"):
        grammar.mark_learned(conn, point_id)
    assert drilled(conn, "verb-adjective-basics") == {"regular"}


def test_later_points_add_hada_but_no_untaught_irregulars(conn):
    assert drilled(conn, "present-tense") == {"regular", "하다"}


def test_a_learned_irregular_lesson_adds_its_type(conn):
    grammar.mark_learned(conn, "irregular-b")
    assert drilled(conn, "present-tense") == {"regular", "하다", "ㅂ"}


def test_an_irregular_lesson_drills_its_own_type(conn):
    assert drilled(conn, "irregular-b") == {"ㅂ"}


def parts(stem, ending, label="polite ending"):
    return [{"text": stem, "label": "verb stem"}, {"text": ending, "label": label}]


@pytest.mark.parametrize("korean, stem, ending, expected", [
    ("이쪽으로 와요.", "오", "아요", "와요"),
    ("저는 학교에 가요.", "가", "아요", "가요"),
    ("물을 마셔요.", "마시", "어요", "셔요"),
    ("저는 공부해요.", "하", "아요", "해요"),
    ("편지를 써요?", "쓰", "-어요", "써요"),
    ("집에 갔어요.", "가", "았어요", "갔어요"),
])
def test_a_merged_ending_is_found(korean, stem, ending, expected):
    assert grammar.merged_ending(korean, parts(stem, ending)) == expected


@pytest.mark.parametrize("korean, found", [
    ("이 방은 좋아요.", parts("좋", "아요")),  # not merged: the model's own highlight covers it
    ("학교에 가요.", parts("학교", "에", "place particle")),
    ("저는 가요.", parts("먹", "어요")),
    ("고기요.", parts("가", "아요")),
])
def test_nothing_is_guessed_when_no_ending_merged(korean, found):
    assert grammar.merged_ending(korean, found) == ""


def test_a_saved_lesson_without_a_highlight_gets_one(conn):
    import json
    content = {"intro": "i", "rule": "r", "table": [], "nuance": "", "mistakes": [], "examples": [
        {"korean": "이쪽으로 와요.", "english": "e", "highlight": "", "note": "", "parts": parts("오", "아요"), "tokens": []}]}
    conn.execute("INSERT INTO grammar_explanations (point_id, style, content, created_at) VALUES (?, 'lesson', ?, 'x')",
                 ("verb-adjective-basics", json.dumps(content)))
    lesson = grammar.lesson(conn, "verb-adjective-basics")
    assert grammar.all_examples(lesson)[0]["highlight"] == "와요"
