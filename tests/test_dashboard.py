from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import dashboard, grammar, practice
from app.db import connect, init_db
from app.drill import record_word_attempt

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
TODAY = NOW.date()
POINTS = [
    {"id": "topic", "title": "Topic marker 은/는", "lesson": 1},
    {"id": "past", "title": "Past tense", "lesson": 2},
]


def days_ago(n):
    return (NOW - timedelta(days=n)).isoformat()


@pytest.fixture(autouse=True)
def fake_points(monkeypatch):
    monkeypatch.setattr(grammar, "points", lambda: POINTS)


@pytest.fixture
def db_file(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def conn(db_file):
    c = connect(db_file)
    init_db(c)
    c.executemany("INSERT INTO words (hangul, english, lesson) VALUES (?, ?, ?)",
                  [("물", "water", 1), ("나", "I", 1), ("책", "book", 2), ("집", "house", 3)])
    c.commit()
    return c


@pytest.fixture
def client(conn, db_file, monkeypatch):
    monkeypatch.setattr(main, "db_path", db_file)
    with TestClient(main.app) as c:
        yield c


def wid(conn, hangul):
    return conn.execute("SELECT id FROM words WHERE hangul = ?", (hangul,)).fetchone()[0]


def learn(conn, hangul, ts=None):
    conn.execute("INSERT INTO learned (word_id, learned_at) VALUES (?, ?)", (wid(conn, hangul), ts or days_ago(0)))
    conn.commit()


def learn_point(conn, point_id, ts=None):
    conn.execute("INSERT INTO grammar_learned (point_id, learned_at) VALUES (?, ?)", (point_id, ts or days_ago(0)))
    conn.commit()


def answer(conn, hangul, correct, ts=None):
    record_word_attempt(conn, wid(conn, hangul), hangul if correct else "x", correct, ts or NOW.isoformat())


def grammar_answer(conn, point_id, verdict, ts=None):
    practice.record(conn, point_id, None, "practice", "x", verdict, ts or NOW.isoformat())


def test_tiles_and_lessons_complete(conn):
    learn(conn, "물")
    learn(conn, "나")
    learn_point(conn, "topic")
    d = dashboard.dashboard(conn, now=NOW)
    t = d["tiles"]
    assert (t["words_learned"], t["words_total"], t["grammar_learned"], t["grammar_total"]) == (2, 4, 1, 2)
    assert (t["lessons_complete"], t["lessons_total"]) == (1, 3)
    assert [r["complete"] for r in d["lessons"]] == [True, False, False]
    assert d["lessons"][1] == {"lesson": 2, "words_total": 1, "words_learned": 0, "grammar_total": 1,
                               "grammar_learned": 0, "complete": False, "avg_confidence": None}
    assert t["grammar_confidence"] == 0.0


def test_empty_database(conn):
    d = dashboard.dashboard(conn, now=NOW)
    assert d["tiles"]["word_confidence"] is None and d["learned_over_time"] == []
    assert d["streak"] == {"current": 0, "best": 0}
    assert len(d["activity"]) == dashboard.CALENDAR_DAYS and d["activity"][-1]["date"] == TODAY.isoformat()


def test_confidence_buckets(conn):
    for w in ("물", "나", "책", "집"):
        learn(conn, w)
    for _ in range(10):
        answer(conn, "나", True)  # long streak: strong
    answer(conn, "책", True)  # one right answer: 2/3 accuracy, fading
    answer(conn, "집", False)  # never right: weak
    assert dashboard.dashboard(conn, now=NOW)["confidence"]["words"] == {"strong": 1, "fading": 1, "weak": 1, "never": 1}


def test_learned_over_time(conn):
    learn(conn, "물", days_ago(2))
    learn(conn, "나", days_ago(0))
    learn(conn, "집", days_ago(1))
    learn_point(conn, "topic", days_ago(1))
    rows = dashboard.dashboard(conn, now=NOW)["learned_over_time"]
    assert rows == [
        {"date": (TODAY - timedelta(days=2)).isoformat(), "words": 1, "grammar": 0},
        {"date": (TODAY - timedelta(days=1)).isoformat(), "words": 2, "grammar": 1},
        {"date": TODAY.isoformat(), "words": 3, "grammar": 1},
    ]


def test_local_day_uses_timezone(conn):
    answer(conn, "물", True, "2026-10-15T02:00:00+00:00")
    est = dashboard.dashboard(conn, tz_minutes=300, now=NOW)  # UTC-5: 9 p.m. on the 14th
    assert est["goal"]["today"] == 0
    assert next(a for a in est["activity"] if a["date"] == "2026-10-14")["answers"] == 1
    assert dashboard.dashboard(conn, tz_minutes=0, now=NOW)["goal"]["today"] == 1
    assert dashboard.local_date("2026-10-15T02:00:00", 300) == date(2026, 10, 14)  # naive means UTC


def test_streaks():
    days = lambda *ns: {TODAY - timedelta(days=n) for n in ns}
    # Today not active yet: the run from yesterday still counts.
    assert dashboard.streaks(days(1, 2, 5, 6, 7), TODAY) == {"current": 2, "best": 3}
    assert dashboard.streaks(days(0, 1, 2), TODAY) == {"current": 3, "best": 3}
    # A missed day (yesterday) breaks the run.
    assert dashboard.streaks(days(2, 3), TODAY) == {"current": 0, "best": 2}
    assert dashboard.streaks(set(), TODAY) == {"current": 0, "best": 0}


def test_learning_counts_as_active(conn):
    learn(conn, "물", days_ago(1))
    answer(conn, "물", True)
    assert dashboard.dashboard(conn, now=NOW)["streak"] == {"current": 2, "best": 2}


def test_goal_counts_every_kind_of_answer(client, conn):
    answer(conn, "물", True)
    conn.execute("INSERT INTO attempts (kind, ref_id, answer, correct, ts) VALUES ('sentence', 1, 'x', 1, ?)",
                 (datetime.now(timezone.utc).isoformat(),))
    conn.commit()
    grammar_answer(conn, "topic", "correct", datetime.now(timezone.utc).isoformat())
    conn.execute("UPDATE attempts SET ts = ?", (datetime.now(timezone.utc).isoformat(),))
    conn.commit()
    goal = client.get("/api/dashboard", params={}).json()["goal"]
    assert goal == {"target": 20, "today": 3}


def test_goal_saved_and_validated(client):
    assert client.post("/api/dashboard/goal", json={"target": 35}).json() == {"target": 35}
    assert client.get("/api/dashboard", params={}).json()["goal"]["target"] == 35
    for bad in (0, 501):
        assert client.post("/api/dashboard/goal", json={"target": bad}).status_code == 422
    assert client.get("/api/dashboard", params={"tz": 99999}).status_code == 422


def test_next_steps(conn):
    learn(conn, "물")
    learn_point(conn, "topic")
    steps = dashboard.dashboard(conn, now=NOW)["next"]
    assert [s["href"] for s in steps] == ["/practice/daily", "/practice/words", "/learn/words", "/learn/grammar?point=topic", "/learn/grammar"]
    assert steps[0]["text"] == "Answer 20 more to reach today's goal of 20"
    assert "1 word that is" in steps[1]["text"] and "3 left" in steps[2]["text"]


def test_a_new_learner_starts_with_hangul(conn):
    steps = dashboard.dashboard(conn, now=NOW)["next"]
    assert steps[0]["href"] == "/learn/basics"
    assert all(s["href"] != "/practice/daily" for s in steps)


def test_next_steps_leave_out_what_does_not_apply(conn):
    learn(conn, "물")
    learn(conn, "나")
    conn.execute("DELETE FROM words WHERE id NOT IN (SELECT word_id FROM learned)")
    for point in POINTS:
        learn_point(conn, point["id"])
    dashboard.set_goal(conn, 1)
    for _ in range(12):
        for w in ("물", "나"):
            answer(conn, w, True)
    for point in POINTS:
        for _ in range(12):
            grammar_answer(conn, point["id"], "correct")
    assert dashboard.dashboard(conn, now=NOW)["next"] == []


def test_mistakes(conn):
    for word in ("집", "책", "물"):
        learn(conn, word)
    for point in ("topic", "past"):
        learn_point(conn, point)
    answer(conn, "집", False)
    answer(conn, "집", False)
    answer(conn, "책", False)
    answer(conn, "책", True)
    answer(conn, "책", True)
    answer(conn, "물", True)
    grammar_answer(conn, "topic", "incorrect")
    grammar_answer(conn, "topic", "almost")
    grammar_answer(conn, "topic", "almost")
    grammar_answer(conn, "past", "incorrect")
    grammar_answer(conn, "past", "incorrect")
    grammar_answer(conn, "past", "correct")
    m = dashboard.dashboard(conn, now=NOW)["mistakes"]
    assert [(w["hangul"], w["latest_fails"], w["latest_attempts"]) for w in m["words"]] == [("집", 2, 2), ("책", 1, 3)]
    assert [(p["id"], p["latest_fails"], p["latest_attempts"]) for p in m["grammar"]] == [
        ("topic", 3, 3), ("past", 2, 3)]


def test_home_page_is_the_dashboard(client):
    assert 'id="calendar"' in client.get("/").text
