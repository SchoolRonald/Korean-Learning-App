from collections import Counter
from datetime import datetime, timedelta, timezone

from app import grammar, practice
from app.memory import word_stats

STRONG = 0.8  # confidence at or above this is "strong"; below practice.WEAK is "weak"
DEFAULT_GOAL = 20
MAX_GOAL = 500
CALENDAR_DAYS = 26 * 7
MISSED_WORDS = 10
MISSED_POINTS = 5


def local_date(ts, tz_minutes):
    """The learner's calendar date for a stored UTC timestamp. tz_minutes is the browser's
    getTimezoneOffset(): minutes to add to local time to get UTC (300 for UTC-5)."""
    moment = ts if isinstance(ts, datetime) else datetime.fromisoformat(ts)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (moment.astimezone(timezone.utc) - timedelta(minutes=tz_minutes)).date()


def get_goal(conn):
    row = conn.execute("SELECT value FROM settings WHERE key = 'daily_goal'").fetchone()
    return int(row[0]) if row else DEFAULT_GOAL


def set_goal(conn, target):
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('daily_goal', ?)", (str(target),))
    conn.commit()


def bucket(item):
    if not item["attempts"]:
        return "never"
    if item["confidence"] >= STRONG:
        return "strong"
    return "fading" if item["confidence"] >= practice.WEAK else "weak"


def buckets(items):
    counts = Counter(bucket(i) for i in items)
    return {name: counts[name] for name in ("strong", "fading", "weak", "never")}


def average(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def lesson_rows(words, points):
    rows = []
    for lesson in sorted({w["lesson"] for w in words} | {p["lesson"] for p in points}):
        lw = [w for w in words if w["lesson"] == lesson]
        lp = [p for p in points if p["lesson"] == lesson]
        learned = [i for i in lw + lp if i["learned"]]
        rows.append({
            "lesson": lesson,
            "words_total": len(lw), "words_learned": sum(w["learned"] for w in lw),
            "grammar_total": len(lp), "grammar_learned": sum(p["learned"] for p in lp),
            "complete": len(learned) == len(lw) + len(lp),
            "avg_confidence": average(i["confidence"] for i in learned),
        })
    return rows


def learned_over_time(word_days, point_days, today):
    """Running totals of learned words and grammar points, one row per day from the first
    day anything was learned up to today."""
    if not word_days and not point_days:
        return []
    per_word, per_point = Counter(word_days), Counter(point_days)
    day, words, points, rows = min(word_days + point_days), 0, 0, []
    while day <= today:
        words += per_word[day]
        points += per_point[day]
        rows.append({"date": day.isoformat(), "words": words, "grammar": points})
        day += timedelta(days=1)
    return rows


def streaks(active, today):
    """{current, best} runs of active days. Today not being active yet does not break the
    current run: it counts back from yesterday until the day is over."""
    day = today if today in active else today - timedelta(days=1)
    current = 0
    while day in active:
        current += 1
        day -= timedelta(days=1)
    best, run, previous = 0, 0, None
    for d in sorted(active):
        run = run + 1 if previous is not None and d - previous == timedelta(days=1) else 1
        best = max(best, run)
        previous = d
    return {"current": current, "best": best}


def next_steps(words, points, goal, max_lesson):
    learned_words = [w for w in words if w["learned"]]
    learned_points = sorted((p for p in points if p["learned"]), key=lambda p: (p["confidence"], p["lesson"]))
    steps = []
    left = goal["target"] - goal["today"]
    if left > 0:
        steps.append({"text": f"Answer {left} more to reach today's goal of {goal['target']}", "href": "/practice/words"})
    review = sum(1 for w in learned_words if w["confidence"] < STRONG)
    if review:
        steps.append({"text": f"Review {review} words that are weak or fading", "href": "/practice/words"})
    new_words = len(words) - len(learned_words)
    if new_words:
        steps.append({"text": f"Learn new words ({new_words} left up to lesson {max_lesson})", "href": "/learn/words"})
    if learned_points and learned_points[0]["confidence"] < STRONG:
        p = learned_points[0]
        steps.append({"text": f"Review your weakest grammar point: {p['title']}", "href": f"/learn/grammar?point={p['id']}"})
    new_points = len(points) - len(learned_points)
    if new_points:
        steps.append({"text": f"Learn a new grammar point ({new_points} left up to lesson {max_lesson})", "href": "/learn/grammar"})
    return steps


def missed_points(conn, points):
    """Grammar points in scope with the most incorrect or almost answers."""
    in_scope = {p["id"]: p for p in points}
    rows = conn.execute(
        """SELECT point_id, sum(verdict = 'incorrect'), sum(verdict = 'almost'), count(*)
           FROM grammar_attempts GROUP BY point_id"""
    ).fetchall()
    missed = [{"id": pid, "title": in_scope[pid]["title"], "lesson": in_scope[pid]["lesson"],
               "incorrect": wrong, "almost": almost, "attempts": total}
              for pid, wrong, almost, total in rows if pid in in_scope and wrong + almost]
    return sorted(missed, key=lambda p: (-(p["incorrect"] + p["almost"]), -p["incorrect"], p["lesson"]))[:MISSED_POINTS]


def dashboard(conn, max_lesson, tz_minutes=0, now=None):
    now = now or datetime.now(timezone.utc)
    today = local_date(now, tz_minutes)
    words = word_stats(conn, max_lesson, now)
    points = practice.point_stats(conn, max_lesson, now, learned_only=False)
    learned_words = [w for w in words if w["learned"]]
    learned_points = [p for p in points if p["learned"]]
    lessons = lesson_rows(words, points)

    # Answers and learning are habits, so they count across the whole course, not just the scope.
    answer_days = [local_date(r[0], tz_minutes) for r in conn.execute(
        "SELECT ts FROM attempts UNION ALL SELECT ts FROM grammar_attempts")]
    word_learned = [(r[0], local_date(r[1], tz_minutes)) for r in conn.execute(
        "SELECT w.lesson, l.learned_at FROM learned l JOIN words w ON w.id = l.word_id")]
    point_lessons = {p["id"]: p["lesson"] for p in grammar.points()}
    point_learned = [(point_lessons[r[0]], local_date(r[1], tz_minutes)) for r in conn.execute(
        "SELECT point_id, learned_at FROM grammar_learned") if r[0] in point_lessons]
    answers = Counter(answer_days)
    learned = Counter(d for _, d in word_learned + point_learned)

    goal = {"target": get_goal(conn), "today": answers[today]}
    start = today - timedelta(days=CALENDAR_DAYS - 1)
    activity = [{"date": (start + timedelta(days=i)).isoformat(),
                 "answers": answers[start + timedelta(days=i)], "learned": learned[start + timedelta(days=i)]}
                for i in range(CALENDAR_DAYS)]
    missed_words = sorted((w for w in words if w["fails"]), key=lambda w: (-w["fails"], -w["fail_rate"], w["id"]))

    return {
        "today": today.isoformat(),
        "tiles": {
            "words_learned": len(learned_words), "words_total": len(words),
            "grammar_learned": len(learned_points), "grammar_total": len(points),
            "lessons_complete": sum(r["complete"] for r in lessons), "lessons_total": len(lessons),
            "word_confidence": average(w["confidence"] for w in learned_words),
            "grammar_confidence": average(p["confidence"] for p in learned_points),
        },
        "confidence": {"words": buckets(learned_words), "grammar": buckets(learned_points)},
        "lessons": lessons,
        "learned_over_time": learned_over_time(
            [d for lesson, d in word_learned if lesson <= max_lesson],
            [d for lesson, d in point_learned if lesson <= max_lesson], today),
        "activity": activity,
        "streak": streaks(set(answers) | set(learned), today),
        "goal": goal,
        "next": next_steps(words, points, goal, max_lesson),
        "mistakes": {
            "words": [{k: w[k] for k in ("id", "hangul", "english", "lesson", "fails", "attempts", "fail_rate", "confidence")}
                      for w in missed_words[:MISSED_WORDS]],
            "grammar": missed_points(conn, points),
        },
    }
