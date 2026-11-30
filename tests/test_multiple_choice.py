import random
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import dashboard
from app.checker import answer_variants
from app.db import connect, init_db
from app.drill import choices_for, grade_word, record_pick, record_word_attempt
from app.memory import PICK_CEILING, word_stats

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
WORDS = [("가다", "to go"), ("자다", "to sleep"), ("사다", "to buy"), ("타다", "to ride"), ("차다", "to be cold"),
         ("물", "water"), ("불", "fire"), ("풀", "grass"), ("말", "horse"), ("달", "moon"),
         ("지금", "now"), ("이제", "now")]


@pytest.fixture
def db_file(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def conn(db_file):
    c = connect(db_file)
    init_db(c)
    c.executemany("INSERT INTO words (hangul, english, lesson) VALUES (?, ?, 1)", WORDS)
    c.execute("INSERT INTO learned (word_id, learned_at) SELECT id, '2026-10-01' FROM words")
    c.commit()
    return c


def wid(conn, hangul):
    return conn.execute("SELECT id FROM words WHERE hangul = ?", (hangul,)).fetchone()[0]


def minutes(n):
    return (NOW + timedelta(minutes=n)).isoformat()


def confidence(conn, hangul, at=3):
    now = NOW + timedelta(minutes=at)
    return next(w for w in word_stats(conn, now) if w["hangul"] == hangul)["confidence"]


def test_a_pick_raises_confidence_much_less_than_typing(conn):
    record_pick(conn, wid(conn, "물"), "물", True, ts=minutes(0))
    record_word_attempt(conn, wid(conn, "불"), "불", True, ts=minutes(0))
    picked, typed = confidence(conn, "물", 0), confidence(conn, "불", 0)
    assert picked == pytest.approx(0.35) and typed == pytest.approx(2 / 3)


def test_two_right_picks_pass_the_cutoff_and_picks_alone_stop_at_the_ceiling(conn):
    word = wid(conn, "물")
    record_pick(conn, word, "물", True, ts=minutes(0))
    assert confidence(conn, "물", 0) < 0.5
    record_pick(conn, word, "물", True, ts=minutes(1))
    assert confidence(conn, "물", 1) == pytest.approx(0.525)
    for i in range(2, 30):
        record_pick(conn, word, "물", True, ts=minutes(i))
    assert 0.69 < confidence(conn, "물", 29) <= PICK_CEILING


@pytest.mark.parametrize("miss", [record_pick, record_word_attempt])
def test_any_miss_clears_pick_credit(conn, miss):
    word = wid(conn, "물")
    record_pick(conn, word, "물", True, ts=minutes(0))
    miss(conn, word, "불", False, ts=minutes(1))
    assert confidence(conn, "물") == 0
    record_pick(conn, word, "물", True, ts=minutes(2))
    assert confidence(conn, "물", 2) == pytest.approx(0.35, abs=0.02)


def test_pick_credit_fades_with_time_and_typed_answers(conn):
    record_pick(conn, wid(conn, "물"), "물", True, ts=minutes(0))
    assert confidence(conn, "물", 24 * 60) == pytest.approx(0.175)
    for i in range(1, 11):
        record_word_attempt(conn, wid(conn, "불"), "불", True, ts=(NOW + timedelta(seconds=i)).isoformat())
    assert confidence(conn, "물", 0) == pytest.approx(0.175, abs=0.001)


def test_picks_do_not_count_as_typed_answers(conn):
    record_pick(conn, wid(conn, "물"), "물", True, ts=minutes(0))
    word = next(w for w in word_stats(conn, NOW) if w["hangul"] == "물")
    assert (word["attempts"], word["fails"], word["picks"]) == (0, 0, 1)
    assert dashboard.bucket(word) == "weak"
    assert dashboard.dashboard(conn, now=NOW)["goal"]["today"] == 1


def test_choices_hold_the_word_once_among_similar_wrong_ones(conn):
    for seed in range(20):
        options = choices_for(conn, wid(conn, "가다"), random.Random(seed))
        assert len(options) == len(set(options)) == 4 and options.count("가다") == 1
        assert [o for o in options if grade_word(conn, wid(conn, "가다"), o)["correct"]] == ["가다"]
    verbs = {o for seed in range(20) for o in choices_for(conn, wid(conn, "가다"), random.Random(seed))}
    assert {"자다", "사다", "타다"} <= verbs


def test_a_word_with_the_same_meaning_is_never_a_wrong_choice(conn):
    assert all("이제" not in choices_for(conn, wid(conn, "지금"), random.Random(seed)) for seed in range(40))


def test_no_choices_without_enough_other_words(tmp_path):
    c = connect(tmp_path / "small.db")
    init_db(c)
    c.execute("INSERT INTO words (hangul, english, lesson) VALUES ('물', 'water', 1), ('불', 'fire', 1)")
    assert choices_for(c, 1) is None


@pytest.fixture
def client(conn, db_file, monkeypatch):
    monkeypatch.setattr(main, "db_path", db_file)
    with TestClient(main.app) as c:
        yield c


def test_weak_words_get_choices_only_when_asked_for(client):
    assert client.get("/api/next").json()["choices"] is None
    assert len(client.get("/api/next?choices=true").json()["choices"]) == 4


def test_a_confident_word_gets_no_choices(client, conn):
    conn.execute("DELETE FROM learned WHERE word_id != ?", (wid(conn, "물"),))
    conn.commit()
    record_word_attempt(conn, wid(conn, "물"), "물", True)
    assert client.get("/api/next?choices=true").json()["choices"] is None


def test_picking_returns_the_change_in_confidence(client, conn):
    word = client.get("/api/next?choices=true").json()
    answer = next(answer_variants(h)[0] for h, e in WORDS if e == word["english"] and answer_variants(h)[0] in word["choices"])
    r = client.post("/api/pick", json={"word_id": word["id"], "choice": answer}).json()
    assert r["correct"] and r["confidence_before"] == 0 and r["confidence"] == pytest.approx(0.35, abs=0.01)
    wrong = next(c for c in word["choices"] if c != answer)
    r = client.post("/api/pick", json={"word_id": word["id"], "choice": wrong}).json()
    assert not r["correct"] and r["confidence"] == 0 and r["syllables"]
    assert client.post("/api/pick", json={"word_id": 999, "choice": "물"}).status_code == 404
