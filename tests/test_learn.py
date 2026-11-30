import random

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.db import connect, init_db
from app import grammar
from app.learn import batch, cloze, cloze_check, course_map, course_position, english_ok, mark_learned, wrong_choices


@pytest.fixture
def db_file(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def conn(db_file):
    # A file, not :memory:, so the app's per-thread connections see the same data.
    c = connect(db_file)
    init_db(c)
    c.executemany(
        "INSERT INTO words (hangul, english, lesson) VALUES (?, ?, ?)",
        [("선생님", "teacher", 1), ("물", "water", 1), ("아기 / 애기", "baby, infant", 2), ("학교", "school", 3)],
    )
    c.commit()
    return c


def word_id(conn, hangul):
    return conn.execute("SELECT id FROM words WHERE hangul = ?", (hangul,)).fetchone()[0]


@pytest.mark.parametrize("english, answer", [
    ("I, me (formal)", "I"),
    ("I, me (formal)", "me"),
    ("to be interested in", "to be interested in"),
    ("to be interested in", "be interested in"),
    ("to be interested in", "interested in"),
    ("tree/wood", "wood"),
    ("old days, past", "the past"),
    ("Korea", "korea"),
    ("June*", "June"),
    ("How is/was … ?", "how is"),
    ("teacher", "teachr"),  # small typo
    ("to eat", "eat"),
    ("I, me (formal)", "I, me"),
    ("that (thing)", "that thing"),
    ("that (thing)", "that"),
    ("Korean (language)", "Korean language"),
    ("aunt (on mother’s side)", "aunt on mother's side"),
    ("(the color) black", "the color black"),
    ("(the color) black", "(the color) black"),
])
def test_english_accepted(english, answer):
    assert english_ok(english, answer)


@pytest.mark.parametrize("english, answer", [
    ("I, me (formal)", "formal"),  # bracketed notes are not meanings
    ("name", "city"),
    ("dog", "dig"),  # no typo allowance under 4 letters
    ("water", ""),
    ("water", "   "),
    ("I, me (formal)", "I, dog"),  # every listed meaning must be right
])
def test_english_rejected(english, answer):
    assert not english_ok(english, answer)


def test_cloze_masks_one_hangul_syllable():
    for seed in range(20):
        c = cloze("관심이 있다", random.Random(seed))
        assert c["masked"].count("_") == 1 and "관심이 있다"[c["index"]] != " "
    assert cloze("물") is None


def test_cloze_check():
    assert cloze_check("선생님", 1, "생")["correct"]
    assert cloze_check("선생님", 1, "선생님")["correct"]  # whole word also counts
    wrong = cloze_check("선생님", 1, "샹")
    assert not wrong["correct"] and wrong["expected"] == "선생님"
    assert wrong["syllables"][0]["parts"] == ["vowel"]
    # Typed over the whole word: feedback points at the syllable in the word.
    whole = cloze_check("선생님", 1, "선샹님")
    assert not whole["correct"] and whole["feedback"] == ["Syllable 2: expected 생, you typed 샹 (vowel wrong)"]


def test_batch_order_and_form(conn):
    words = batch(conn, lesson=1)
    assert [w["hangul"] for w in words] == [r[0] for r in conn.execute("SELECT hangul FROM words WHERE lesson = 1 ORDER BY id")]
    assert [w["hangul"] for w in batch(conn, size=3)] == ["선생님", "물", "아기 / 애기"]
    assert batch(conn, size=3)[2]["form"] == "아기"
    assert batch(conn, size=3)[1]["cloze"] is None and batch(conn, size=1)[0]["cloze"]["masked"].count("_") == 1


def test_batch_from_one_lesson_holds_only_that_lesson(conn):
    assert {w["lesson"] for w in batch(conn, lesson=2)} == {2}


def test_batch_from_a_topic_keeps_the_topic_order(conn):
    ids = [word_id(conn, "학교"), word_id(conn, "선생님")]
    assert [w["hangul"] for w in batch(conn, ids=ids)] == ["학교", "선생님"]


def finish(conn, hangul, when):
    mark_learned(conn, word_id(conn, hangul), ts=when)


def test_course_map_starts_at_the_first_lesson(conn):
    data = course_map(conn)
    assert data["continue"] == 1 and all(x["learned"] == 0 for x in data["lessons"])


def test_course_map_continues_the_latest_lesson(conn):
    last = conn.execute("SELECT max(lesson) FROM words").fetchone()[0]
    conn.execute("INSERT INTO words (hangul, english, lesson) VALUES ('가', 'a', 9), ('나', 'b', 9)")
    finish(conn, "가", "2026-10-02")
    assert course_map(conn)["continue"] == 9 and last >= 1


def test_course_map_goes_back_to_the_first_unfinished_lesson(conn):
    conn.execute("INSERT INTO words (hangul, english, lesson) VALUES ('가', 'a', 9)")
    finish(conn, "가", "2026-10-02")  # lesson 9 is now complete
    assert course_map(conn)["continue"] == 1


def test_course_map_has_nothing_to_continue_when_all_is_learned(conn):
    conn.execute("INSERT INTO learned (word_id, learned_at) SELECT id, '2026-10-01' FROM words")
    assert course_map(conn)["continue"] is None


def test_course_position_follows_learned_words_and_grammar(conn):
    assert course_position(conn) == 1
    conn.execute("INSERT INTO words (hangul, english, lesson) VALUES ('가', 'a', 9)")
    finish(conn, "가", "2026-10-02")
    assert course_position(conn) == 9
    point = next(p for p in grammar.points() if p["lesson"] == 12)
    grammar.mark_learned(conn, point["id"])
    assert course_position(conn) == 12


def test_batch_skips_learned(conn):
    mark_learned(conn, word_id(conn, "선생님"))
    mark_learned(conn, word_id(conn, "선생님"))  # idempotent
    assert [w["hangul"] for w in batch(conn, lesson=1)] == ["물"]


@pytest.fixture
def client(conn, db_file, monkeypatch):
    monkeypatch.setattr(main, "db_path", db_file)
    with TestClient(main.app) as c:
        yield c


def test_api_learn_flow(client, conn):
    assert client.get("/api/next", params={}).status_code == 404
    words = client.get("/api/learn/batch", params={"lesson": 1}).json()
    teacher = words[0]
    r = client.post("/api/learn/check", json={"word_id": teacher["id"], "step": "english", "answer": "a teacher"}).json()
    assert r["correct"]
    i = teacher["cloze"]["index"]
    r = client.post("/api/learn/check", json={"word_id": teacher["id"], "step": "cloze", "answer": "선생님"[i], "index": i})
    assert r.json()["correct"]
    assert client.post("/api/learn/done", json={"word_id": teacher["id"]}).json() == {"ok": True}
    assert client.get("/api/next", params={}).json()["id"] == teacher["id"]
    assert [w["hangul"] for w in client.get("/api/learn/batch", params={"lesson": 1}).json()] == ["물"]


def test_api_learn_bad_input(client, conn):
    wid = word_id(conn, "선생님")
    assert client.post("/api/learn/check", json={"word_id": wid, "step": "cloze", "answer": "x"}).status_code == 400
    assert client.post("/api/learn/check", json={"word_id": wid, "step": "cloze", "answer": "x", "index": 9}).status_code == 400
    assert client.post("/api/learn/check", json={"word_id": wid, "step": "spell", "answer": "x"}).status_code == 422
    assert client.post("/api/learn/check", json={"word_id": 999, "step": "english", "answer": "x"}).status_code == 404
    assert client.post("/api/learn/done", json={"word_id": 999}).status_code == 404


def listed(form, english, lesson=1):
    return {"form": form, "english": english, "lesson": lesson}


def test_wrong_choices_come_from_the_batch_first():
    word = listed("물", "water")
    mates = [listed("불", "fire"), listed("풀", "grass"), listed("말", "horse")]
    chosen = wrong_choices(word, mates, [listed("달", "moon")], random.Random(0))
    assert sorted(c["form"] for c in chosen) == ["말", "불", "풀"]


def test_a_small_batch_is_topped_up_from_the_same_lesson_first():
    spares = [listed("산", "mountain", 9), listed("달", "moon"), listed("별", "star")]
    chosen = wrong_choices(listed("물", "water"), [listed("불", "fire")], spares, random.Random(3))
    assert chosen[0]["form"] == "불" and {c["form"] for c in chosen[1:]} == {"달", "별"}


def test_wrong_choices_never_share_a_meaning_or_spelling():
    word = listed("지금", "now")
    mates = [listed("이제", "now"), listed("지금", "this moment"), listed("차", "car"), listed("자동차", "car")]
    for seed in range(30):
        chosen = wrong_choices(word, mates, [], random.Random(seed))
        assert len(chosen) == 1 and chosen[0]["english"] == "car"


def test_every_batch_word_has_three_wrong_choices(conn):
    conn.executemany("INSERT INTO words (hangul, english, lesson) VALUES (?, ?, 7)",
                     [("불", "fire"), ("풀", "grass"), ("말", "horse"), ("달", "moon")])
    for word in batch(conn, lesson=7, size=2):
        assert len(word["wrong"]) == 3 and word["english"] not in {c["english"] for c in word["wrong"]}


@pytest.mark.parametrize("english, answer", [
    ("daughter", "laughter"), ("mountain", "fountain"), ("to sleep", "to sweep"), ("to listen", "to glisten"),
    ("weather", "leather"),
])
def test_a_different_word_is_not_a_typo(english, answer):
    assert not english_ok(english, answer)


@pytest.mark.parametrize("english, answer", [
    ("teacher", "teahcer"), ("teacher", "teachrr"), ("teacher", "teachet"), ("to separate", "to seperate"),
    ("friend", "freind"), ("ice cream", "icecream"),
])
def test_real_typing_slips_are_accepted(english, answer):
    assert english_ok(english, answer)


def test_another_listed_meaning_is_never_a_typo():
    assert english_ok("trail", "trial")
    assert not english_ok("trail", "trial", {"trial"})
