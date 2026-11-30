import csv
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import common_words
from app.common_words import apply_common
from app.db import connect, init_db
from app.drill import record_word_attempt
from app.learn import batch, common_group_ids, common_ids, common_map, course_map, mark_learned
from app.loader import load_csv
from app.scheduler import next_word
from app.stats import summary

COURSE = [("물", "water", 1), ("가다", "to go", 1), ("배", "stomach", 3), ("배", "boat", 3), ("배", "pear", 17),
          ("아기 / 애기", "baby, infant", 5), ("눈", "eye", 3)]


def entry(rank, hangul, english, meanings=None):
    return {"key": f"{hangul}|{rank}", "rank": rank, "hangul": hangul, "english": english,
            "meanings": meanings or [english]}


@pytest.fixture
def db_file(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def conn(db_file):
    c = connect(db_file)
    init_db(c)
    c.executemany("INSERT INTO words (hangul, english, lesson) VALUES (?, ?, ?)", COURSE)
    c.commit()
    return c


@pytest.fixture
def review(tmp_path):
    return tmp_path / "common_review.csv"


def rows(conn, hangul):
    return [tuple(r) for r in conn.execute(
        "SELECT english, lesson, common_rank FROM words WHERE hangul = ? ORDER BY id", (hangul,))]


def word_id(conn, hangul, english=None):
    return conn.execute("SELECT id FROM words WHERE hangul = ? AND english = coalesce(?, english)",
                        (hangul, english)).fetchone()[0]


def review_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def mark(path, decisions):
    """decisions: {course meaning: "same" or "different"}."""
    found = review_rows(path)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, common_words.REVIEW_FIELDS)
        writer.writeheader()
        for row in found:
            writer.writerow({**row, "decision": decisions.get(row["course_meaning"], row["decision"])})


def test_a_course_word_only_gets_a_rank(conn, review):
    counts = apply_common(conn, [entry(5, "물", "water")], review)
    assert counts == {"same": 1, "new": 0, "held": 0}
    assert rows(conn, "물") == [("water", 1, 5)]


def test_any_dictionary_meaning_can_match(conn, review):
    apply_common(conn, [entry(5, "가다", "travel", ["travel", "go; move"])], review)
    assert rows(conn, "가다") == [("to go", 1, 5)]


def test_any_listed_spelling_can_match(conn, review):
    apply_common(conn, [entry(7, "애기", "baby")], review)
    assert rows(conn, "애기") == [] and rows(conn, "아기 / 애기") == [("baby, infant", 5, 7)]


def test_a_new_word_has_no_lesson(conn, review):
    assert apply_common(conn, [entry(9, "하늘", "sky")], review)["new"] == 1
    assert rows(conn, "하늘") == [("sky", None, 9)]


def test_one_spelling_with_several_meanings_matches_only_its_own(conn, review):
    apply_common(conn, [entry(3, "배", "ship", ["ship", "boat"])], review)
    assert rows(conn, "배") == [("stomach", 3, None), ("boat", 3, 3), ("pear", 17, None)]


def test_an_unclear_meaning_is_held_and_not_offered(conn, review):
    assert apply_common(conn, [entry(4, "눈", "snow")], review) == {"same": 0, "new": 0, "held": 1}
    assert rows(conn, "눈") == [("eye", 3, None)]
    assert [(r["korean"], r["common_meaning"], r["course_meaning"], r["decision"]) for r in review_rows(review)] == [
        ("눈", "snow", "eye", "")]


def test_marked_different_adds_a_new_word(conn, review):
    entries = [entry(4, "눈", "snow")]
    apply_common(conn, entries, review)
    mark(review, {"eye": "different"})
    assert apply_common(conn, entries, review)["new"] == 1
    assert rows(conn, "눈") == [("eye", 3, None), ("snow", None, 4)]
    assert apply_common(conn, entries, review)["new"] == 1 and len(rows(conn, "눈")) == 2


def test_marked_same_joins_the_course_word(conn, review):
    entries = [entry(4, "배", "tummy")]
    apply_common(conn, entries, review)
    assert len(review_rows(review)) == 3
    mark(review, {"stomach": "same"})
    assert apply_common(conn, entries, review)["same"] == 1
    assert apply_common(conn, entries, review)["same"] == 1
    assert rows(conn, "배")[0] == ("stomach", 3, 4) and len(rows(conn, "배")) == 3


def test_every_candidate_marked_different_makes_it_new(conn, review):
    entries = [entry(4, "배", "double")]
    apply_common(conn, entries, review)
    mark(review, {"stomach": "different", "boat": "different"})
    assert apply_common(conn, entries, review)["held"] == 1
    mark(review, {"pear": "different"})
    assert apply_common(conn, entries, review)["new"] == 1


def test_a_bad_mark_is_refused(conn, review):
    entries = [entry(4, "눈", "snow")]
    apply_common(conn, entries, review)
    mark(review, {"eye": "maybe"})
    with pytest.raises(ValueError, match="line 2"):
        apply_common(conn, entries, review)


def test_two_entries_for_one_word_join_with_the_better_rank(conn, review):
    apply_common(conn, [entry(30, "물", "water"), entry(8, "물", "water"),
                        entry(50, "그", "that"), entry(40, "그", "that")], review)
    assert rows(conn, "물") == [("water", 1, 8)] and rows(conn, "그") == [("that", None, 40)]


def test_running_again_changes_nothing(conn, review):
    entries = [entry(1, "물", "water"), entry(2, "하늘", "sky"), entry(3, "눈", "snow")]
    first = apply_common(conn, entries, review)
    before = [tuple(r) for r in conn.execute("SELECT * FROM words ORDER BY id")]
    assert apply_common(conn, entries, review) == first
    assert [tuple(r) for r in conn.execute("SELECT * FROM words ORDER BY id")] == before


def test_a_word_dropped_from_the_list_goes_unless_it_was_learned(conn, review):
    apply_common(conn, [entry(1, "하늘", "sky"), entry(2, "바다", "sea")], review)
    mark_learned(conn, word_id(conn, "바다"))
    apply_common(conn, [], review)
    assert rows(conn, "하늘") == [] and rows(conn, "바다") == [("sea", None, None)]


def test_a_word_learned_on_one_list_is_learned_on_the_other(conn, review):
    apply_common(conn, [entry(1, "물", "water"), entry(2, "하늘", "sky")], review)
    mark_learned(conn, word_id(conn, "물"))
    assert common_map(conn)["groups"][0]["learned"] == 1
    assert [w["hangul"] for w in batch(conn, ids=common_group_ids(conn, 1))] == ["하늘"]
    assert "물" not in [w["hangul"] for w in batch(conn, lesson=1)]


def test_course_words_loaded_later_take_over_the_common_word(conn, review, tmp_path):
    entries = [entry(2, "하늘", "heaven", ["heaven", "sky"])]
    apply_common(conn, entries, review)
    old = word_id(conn, "하늘")
    mark_learned(conn, old)
    record_word_attempt(conn, old, "하늘", True)
    conn.execute("INSERT INTO sentences (english, korean_ref, word_ids, tokens, created_at, grammar) "
                 "VALUES ('Sky.', '하늘.', ?, ?, '2026-10-01', '[]')",
                 (json.dumps([old]), json.dumps([{"word_id": old}])))
    path = tmp_path / "unit2.csv"
    path.write_text("하늘,the sky,Unit2_Lesson26\n", encoding="utf-8")
    load_csv(conn, path)
    apply_common(conn, entries, review)
    assert rows(conn, "하늘") == [("the sky", 26, 2)]
    new = word_id(conn, "하늘")
    assert [r[0] for r in conn.execute("SELECT word_id FROM learned")] == [new]
    assert conn.execute("SELECT attempts FROM stats WHERE word_id = ?", (new,)).fetchone()[0] == 1
    assert conn.execute("SELECT ref_id FROM attempts").fetchone()[0] == new
    sentence = conn.execute("SELECT word_ids, tokens FROM sentences").fetchone()
    assert json.loads(sentence[0]) == [new] and json.loads(sentence[1]) == [{"word_id": new}]


def test_loading_the_same_text_as_course_word_gives_it_the_lesson(conn, review, tmp_path):
    apply_common(conn, [entry(2, "하늘", "sky")], review)
    path = tmp_path / "unit2.csv"
    path.write_text("하늘,sky,Unit2_Lesson26\n", encoding="utf-8")
    load_csv(conn, path)
    assert rows(conn, "하늘") == [("sky", 26, 2)]


def test_the_local_list_is_used_only_without_a_committed_one(tmp_path, monkeypatch):
    committed, local = tmp_path / "common.json", tmp_path / "common_local.json"
    monkeypatch.setattr(common_words, "COMMON_JSON", committed)
    monkeypatch.setattr(common_words, "LOCAL_JSON", local)
    assert common_words.default_list() is None
    local.write_text("{}")
    assert common_words.default_list() == local
    committed.write_text("{}")
    assert common_words.default_list() == committed


def test_the_loaded_list_names_its_meaning_source(conn, review):
    assert common_words.meaning_source(conn) == ""
    common_words.apply_list(conn, {"attribution": {"meanings": "A deck"}, "entries": [entry(1, "물", "water")]}, review)
    assert common_words.meaning_source(conn) == "A deck"


def test_common_words_come_in_groups_by_rank(conn, review, monkeypatch):
    monkeypatch.setattr("app.learn.COMMON_GROUP", 2)
    apply_common(conn, [entry(30, "하늘", "sky"), entry(10, "물", "water"), entry(20, "바다", "sea")], review)
    assert common_ids(conn) == [word_id(conn, h) for h in ("물", "바다", "하늘")]
    data = common_map(conn)
    assert [(g["first"], g["last"], g["total"]) for g in data["groups"]] == [(1, 2, 2), (3, 3, 1)]
    assert data["continue"] == 1 and common_group_ids(conn, 0) == []


def test_practice_and_counts_include_words_with_no_lesson(conn, review):
    apply_common(conn, [entry(1, "하늘", "sky"), entry(2, "물", "water")], review)
    mark_learned(conn, word_id(conn, "하늘"))
    mark_learned(conn, word_id(conn, "물"))
    assert {next_word(conn)["hangul"] for _ in range(40)} == {"하늘", "물"}
    stats = summary(conn)
    assert stats["lists"] == {"course": {"learned": 1, "total": 7}, "common": {"learned": 2, "total": 2}}
    assert stats["total"] == 8 and [w["hangul"] for w in stats["words"]] == ["물", "하늘"]
    assert [x["lesson"] for x in course_map(conn)["lessons"]] == [1, 3, 5, 17]


def test_pages_work_with_a_word_that_has_no_lesson(conn, review, db_file, monkeypatch):
    apply_common(conn, [entry(1, "하늘", "sky")], review)
    mark_learned(conn, word_id(conn, "하늘"))
    record_word_attempt(conn, word_id(conn, "하늘"), "x", False)
    monkeypatch.setattr(main, "db_path", db_file)
    with TestClient(main.app) as client:
        for url in ("/api/dashboard", "/api/stats", "/api/debug", "/api/next", "/api/learn/map"):
            assert client.get(url).status_code == 200, url
        assert client.get("/api/learn/batch?common=1").json() == []
        assert client.get("/api/learn/batch?common=1&lesson=1").status_code == 400


OLD_SCHEMA = """
CREATE TABLE words (id INTEGER PRIMARY KEY, hangul TEXT NOT NULL, english TEXT NOT NULL, lesson INTEGER NOT NULL,
                    UNIQUE (hangul, english));
CREATE TABLE learned (word_id INTEGER PRIMARY KEY REFERENCES words(id), learned_at TEXT NOT NULL);
CREATE TABLE stats (word_id INTEGER PRIMARY KEY REFERENCES words(id), attempts INTEGER NOT NULL DEFAULT 0,
                    fails INTEGER NOT NULL DEFAULT 0, last_seen TEXT);
INSERT INTO words VALUES (4, '물', 'water', 1), (9, '불', 'fire', 2);
INSERT INTO learned VALUES (9, '2026-10-01');
INSERT INTO stats VALUES (9, 3, 1, '2026-10-02');
"""


def test_old_database_keeps_ids_and_history_and_is_backed_up(db_file):
    old = sqlite3.connect(db_file)
    old.executescript(OLD_SCHEMA)
    old.close()
    conn = connect(db_file)
    init_db(conn)
    init_db(conn)
    assert [tuple(r) for r in conn.execute("SELECT * FROM words ORDER BY id")] == [
        (4, "물", "water", 1, None), (9, "불", "fire", 2, None)]
    assert tuple(conn.execute("SELECT word_id, attempts FROM stats").fetchone()) == (9, 3)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO learned VALUES (999, 'x')")
    copy = sqlite3.connect(db_file.with_suffix(".backup.db"))
    assert "common_rank" not in [r[1] for r in copy.execute("PRAGMA table_info(words)")]
    assert copy.execute("SELECT count(*) FROM words").fetchone()[0] == 2


def test_a_new_database_needs_no_backup(db_file):
    init_db(connect(db_file))
    assert not db_file.with_suffix(".backup.db").exists()
