"""Builds demo.db: a made-up learner who has studied up to lesson 4, from mid-October until today.

    python -m scripts.make_demo_db

No AI calls. gongbu.db is only read. No grammar lessons are saved, so the app writes each one when it
is first opened. Practice items for learned points and sentences come from demo.db when it exists.
"""
import json
import random
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from app import dashboard, grammar
from app.db import connect, init_db

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "gongbu.db"
TARGET = ROOT / "demo.db"

LAST_LESSON = 4
WORDS_LEFT_TO_LEARN = 8
DAILY_GOAL = 30
ANSWERED_TODAY = 14
FIRST_DAY = date(2026, 10, 15)
CURRENT_STREAK = 12
DAYS_OFF = (CURRENT_STREAK, 31, 35, 40, 41)
EARLIER_DAILY = (20, 40)
STREAK_DAILY = (40, 58)
NEW_WORDS_UNTIL = 3
CLEAN_GRAMMAR_DAYS = 20
FIRST_PRACTICE = 4
REVIEW_SPACING = 1.35
REFRESH_DAYS = 6
REFRESH_RUN = 4
REFRESH_SHARE = 0.7
EASE = (0.99, 0.99, 0.98, 0.95, 0.82)
WEAK_POINTS = ("subject-particle-i-ga", "particle-do", "good-vs-like")
FRESH_SENTENCES = ("I see that puppy.", "The woman opens the window.", "The doctor closes the window.")
BAD_SENTENCES = ("This is a city.",)
CONTENT_TABLES = ("grammar_items", "verb_classes", "sentences", "word_types")


def read_only(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def table_rows(conn, table):
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]


def insert(conn, table, row):
    names = ", ".join(row)
    marks = ", ".join("?" * len(row))
    return conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", list(row.values())).lastrowid


def load_source():
    with read_only(SOURCE) as conn:
        words = table_rows(conn, "words")
    with read_only(TARGET if TARGET.exists() else SOURCE) as conn:
        content = {table: table_rows(conn, table) for table in CONTENT_TABLES}
    return words, content


class History:
    def __init__(self, now, rng):
        self.now, self.rng = now, rng
        self.today = now.astimezone().date()
        self.events = []

    def times(self, days_ago, count):
        day = self.today - timedelta(days=days_ago)
        if days_ago:
            start = datetime.combine(day, time(18, 0)).astimezone()
            end = start + timedelta(hours=3)
        else:
            start = datetime.combine(day, time(0, 1)).astimezone()
            end = max(self.now.astimezone() - timedelta(minutes=2), start + timedelta(minutes=1))
        span = (end - start).total_seconds()
        offsets = sorted(self.rng.uniform(0, span) for _ in range(count))
        return [(start + timedelta(seconds=s)).astimezone(timezone.utc).isoformat() for s in offsets]

    def add(self, ts, kind, **data):
        self.events.append((ts, len(self.events), kind, data))


def active_days(today):
    """Days with answers, as days ago, oldest first."""
    return [d for d in range((today - FIRST_DAY).days, -1, -1) if d not in DAYS_OFF]


def spread(items, days):
    return {day: items[i * len(items) // len(days):(i + 1) * len(items) // len(days)] for i, day in enumerate(days)}


def simulate(history, words, points, sentences):
    rng = history.rng
    days = active_days(history.today)
    learning_days = [d for d in days if d >= NEW_WORDS_UNTIL]
    words_by_day = spread(words, learning_days)
    points_by_day = spread(points, learning_days)
    state, known_points, practiced = {}, [], {}
    for days_ago in days:
        new_words = words_by_day.get(days_ago, [])
        new_points = points_by_day.get(days_ago, [])
        for word, ts in zip(new_words, history.times(days_ago, len(new_words))):
            history.add(ts, "learn_word", word_id=word["id"])
            state[word["id"]] = {"word": word, "seen": 0, "run": 0, "last": days_ago,
                                 "ease": rng.choice(EASE)}
        for point, ts in zip(new_points, history.times(days_ago, len(new_points))):
            history.add(ts, "learn_point", point_id=point["id"])
            known_points.append(point["id"])
            for answered in history.times(days_ago, FIRST_PRACTICE):
                history.add(answered, "grammar", point_id=point["id"], correct=True)

        if days_ago == 0:
            total = ANSWERED_TODAY
        else:
            total = rng.randint(*(EARLIER_DAILY if days_ago > CURRENT_STREAK else STREAK_DAILY))
        grammar_count = min(rng.randint(2, 6), total // 5) if known_points else 0
        meaning_count = min(rng.randint(3, 8), total // 5)
        sentence_count = rng.randint(0, 2) if days_ago and len(state) > 20 else 0
        pick_count = rng.randint(1, 5) if days_ago else 1
        typed_count = total - grammar_count - meaning_count - sentence_count - pick_count

        def due(word_id):
            s = state[word_id]
            return (s["last"] - days_ago + 0.4) / REVIEW_SPACING ** min(s["run"], 6) + rng.random() * 0.08

        queue = [w["id"] for w in new_words]
        queue += sorted((i for i in state if i not in queue), key=due, reverse=True)
        queue = (queue * 3)[:typed_count] if queue else []
        if 0 < days_ago <= REFRESH_DAYS:
            known = sorted((i for i in state if state[i]["run"] >= REFRESH_RUN),
                           key=lambda i: (-state[i]["last"], rng.random()))
            refresh = known[:int(len(queue) * REFRESH_SHARE)]
            queue = [i for i in queue if i not in refresh][:len(queue) - len(refresh)] + refresh
        stamps = history.times(days_ago, total)
        rng.shuffle(stamps)
        stamps = iter(stamps)

        for word_id, ts in zip(queue, sorted(next(stamps) for _ in queue)):
            s = state[word_id]
            correct = rng.random() < min(s["ease"] + 0.02 * s["seen"], 0.98)
            history.add(ts, "word", word_id=word_id, correct=correct, hangul=s["word"]["hangul"])
            s.update(seen=s["seen"] + 1, run=s["run"] + 1 if correct else 0, last=days_ago)

        for _ in range(pick_count):
            word_id = rng.choice(list(state))
            history.add(next(stamps), "pick", word_id=word_id, correct=rng.random() < 0.8,
                        hangul=state[word_id]["word"]["hangul"])
        for _ in range(meaning_count):
            word_id = rng.choice(list(state))
            history.add(next(stamps), "meaning", word_id=word_id, correct=rng.random() < 0.88,
                        english=state[word_id]["word"]["english"])
        solid = [p for p in known_points if p not in WEAK_POINTS]
        for _ in range(grammar_count if solid else 0):
            point_id = min(rng.sample(solid, min(len(solid), 4)), key=lambda p: practiced.get(p, -days[0] - 1))
            practiced[point_id] = -days_ago
            history.add(next(stamps), "grammar", point_id=point_id,
                        correct=days_ago <= CLEAN_GRAMMAR_DAYS or rng.random() < 0.9)
        for _ in range(sentence_count):
            ready = [s for s in sentences if set(json.loads(s["word_ids"])) <= set(state)
                     and set(json.loads(s["grammar"])) <= set(known_points)]
            if ready:
                sentence = rng.choice(ready)
                history.add(next(stamps), "sentence", sentence=sentence, correct=rng.random() < 0.82)

    miss_weak_points(history)


def miss_weak_points(history):
    """The only recent grammar misses are on points that have saved lessons and practice items, so
    opening a weak point in the demo costs nothing."""
    for point_id in WEAK_POINTS:
        results = (True, False, True, False, False)
        for days_ago, correct in zip((6, 5, 4, 2, 1), results):
            history.add(history.times(days_ago, 1)[0], "grammar", point_id=point_id, correct=correct)


def count_word(conn, word_id, correct, ts):
    conn.execute(
        """INSERT INTO stats (word_id, attempts, fails, last_seen) VALUES (?, 1, ?, ?)
           ON CONFLICT (word_id) DO UPDATE SET
             attempts = attempts + 1, fails = fails + excluded.fails, last_seen = excluded.last_seen""",
        (word_id, int(not correct), ts))


def grammar_row(point_id, source, correct, ts):
    return {"point_id": point_id, "source": source, "answer": "", "verdict": "correct" if correct else "incorrect",
            "correct": int(correct), "ts": ts}


def write(conn, history):
    for ts, _, kind, data in sorted(history.events, key=lambda e: e[:2]):
        if kind == "learn_word":
            insert(conn, "learned", {"word_id": data["word_id"], "learned_at": ts})
        elif kind == "learn_point":
            insert(conn, "grammar_learned", {"point_id": data["point_id"], "learned_at": ts})
        elif kind == "word":
            insert(conn, "attempts", {"kind": "word", "ref_id": data["word_id"], "correct": int(data["correct"]),
                                      "answer": data["hangul"] if data["correct"] else "", "ts": ts,
                                      "graded_by": "exact"})
            count_word(conn, data["word_id"], data["correct"], ts)
        elif kind == "pick":
            insert(conn, "word_picks", {"word_id": data["word_id"], "correct": int(data["correct"]),
                                        "choice": data["hangul"], "ts": ts})
        elif kind == "meaning":
            insert(conn, "meaning_attempts", {"word_id": data["word_id"], "correct": int(data["correct"]),
                                              "answer": data["english"] if data["correct"] else "", "ts": ts})
        elif kind == "grammar":
            insert(conn, "grammar_attempts", grammar_row(data["point_id"], "practice", data["correct"], ts))
        elif kind == "sentence":
            sentence, correct = data["sentence"], data["correct"]
            attempt = insert(conn, "attempts", {"kind": "sentence", "ref_id": sentence["id"], "correct": int(correct),
                                                "answer": sentence["korean_ref"] if correct else "", "ts": ts,
                                                "graded_by": "exact"})
            word_ids = json.loads(sentence["word_ids"])
            missed = None if correct else history.rng.choice(word_ids)
            for word_id in word_ids:
                insert(conn, "sentence_word_verdicts",
                       {"attempt_id": attempt, "word_id": word_id, "correct": int(word_id != missed)})
                count_word(conn, word_id, word_id != missed, ts)
            for point_id in json.loads(sentence["grammar"]):
                if point_id not in WEAK_POINTS:
                    insert(conn, "grammar_attempts", grammar_row(point_id, "sentence", True, ts))
    insert(conn, "settings", {"key": "daily_goal", "value": str(DAILY_GOAL)})
    conn.commit()


def copy_content(conn, content, word_ids, point_ids):
    for row in content["grammar_items"]:
        if row["point_id"] in point_ids and row["type"] != "conjugate" and not row.get("reported"):
            insert(conn, "grammar_items", row)
    for row in content["verb_classes"]:
        insert(conn, "verb_classes", row)
    kept = [s for s in content["sentences"]
            if s.get("grammar") and not s.get("reported") and s["english"] not in BAD_SENTENCES
            and set(json.loads(s["word_ids"])) <= word_ids and set(json.loads(s["grammar"])) <= point_ids]
    for row in kept:
        insert(conn, "sentences", row)
    return kept


def build(now=None, seed=9):
    now = now or datetime.now(timezone.utc)
    words, content = load_source()
    course = sorted((w for w in words if w["lesson"] <= LAST_LESSON), key=lambda w: (w["lesson"], w["id"]))
    course = course[:-WORDS_LEFT_TO_LEARN]
    points = sorted((p for p in grammar.points() if p["lesson"] <= LAST_LESSON),
                    key=lambda p: (p["lesson"], p["order"]))

    building = TARGET.with_name("demo.building.db")
    building.unlink(missing_ok=True)
    conn = connect(str(building))
    init_db(conn)
    for row in words:
        insert(conn, "words", row)
    sentences = copy_content(conn, content, {w["id"] for w in course}, {p["id"] for p in points})
    history = History(now, random.Random(seed))
    old = [s for s in sentences if s["english"] not in FRESH_SENTENCES]
    simulate(history, course, points, old)
    write(conn, history)
    return conn, building


def main():
    conn, building = build()
    offset = -int(datetime.now().astimezone().utcoffset().total_seconds() // 60)
    data = dashboard.dashboard(conn, offset)
    conn.close()
    building.replace(TARGET)
    print(f"Built {TARGET.name}")
    for key in ("tiles", "confidence", "streak", "goal"):
        print(f"  {key}: {data[key]}")
    print("  weak grammar:", [m["title"] for m in data["mistakes"]["grammar"]])
    print("  missed words:", len(data["mistakes"]["words"]))


if __name__ == "__main__":
    main()
