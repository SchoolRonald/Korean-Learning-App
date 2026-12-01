from collections import Counter
from datetime import datetime, timedelta, timezone

from app import grammar, practice
from app.memory import trouble, word_stats

STRONG = 0.8  # confidence at or above this is "strong"; below practice.WEAK is "weak"
DEFAULT_GOAL = 20
MAX_GOAL = 500
CALENDAR_DAYS = 26 * 7
MISSED_WORDS = 10
MISSED_POINTS = 5
MISS_FIELDS = ("latest_fails", "latest_attempts", "confidence")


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


def answer_days(conn, tz_minutes):
    """The local day of every answer of any kind."""
    return [local_date(r[0], tz_minutes) for r in conn.execute(
        """SELECT ts FROM attempts UNION ALL SELECT ts FROM grammar_attempts
           UNION ALL SELECT ts FROM word_picks UNION ALL SELECT ts FROM meaning_attempts""")]


def goal_progress(conn, tz_minutes=0, now=None):
    today = local_date(now or datetime.now(timezone.utc), tz_minutes)
    return {"target": get_goal(conn), "today": answer_days(conn, tz_minutes).count(today)}


def header(conn, tz_minutes=0, now=None):
    now = now or datetime.now(timezone.utc)
    learned = [local_date(r[0], tz_minutes) for r in conn.execute(
        "SELECT learned_at FROM learned UNION ALL SELECT learned_at FROM grammar_learned")]
    active = set(answer_days(conn, tz_minutes)) | set(learned)
    return {"goal": goal_progress(conn, tz_minutes, now),
            "streak": streaks(active, local_date(now, tz_minutes))}


def bucket(item):
    if not item["attempts"] and not item.get("picks"):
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


def next_steps(words, points, goal):
    learned_words = [w for w in words if w["learned"]]
    learned_points = sorted((p for p in points if p["learned"]), key=lambda p: (p["confidence"], p["lesson"]))
    steps = []
    if not learned_words and not learned_points:
        steps.append({"text": "New to Korean? Start with the alphabet in Hangul basics", "href": "/learn/basics"})
    left = goal["target"] - goal["today"]
    if left > 0 and (learned_words or learned_points):
        steps.append({"text": f"Answer {left} more to reach today's goal of {goal['target']}", "href": "/practice/daily"})
    review = sum(1 for w in learned_words if w["confidence"] < STRONG)
    if review:
        noun = "word that is" if review == 1 else "words that are"
        steps.append({"text": f"Review {review} {noun} weak or fading", "href": "/practice/words"})
    new_words = len(words) - len(learned_words)
    if new_words:
        steps.append({"text": f"Learn new words ({new_words} left)", "href": "/learn/words"})
    if learned_points and learned_points[0]["confidence"] < STRONG:
        p = learned_points[0]
        steps.append({"text": f"Review your weakest grammar point: {p['title']}", "href": f"/learn/grammar?point={p['id']}"})
    new_points = len(points) - len(learned_points)
    if new_points:
        steps.append({"text": f"Learn a new grammar point ({new_points} left)", "href": "/learn/grammar"})
    return steps


def dashboard(conn, tz_minutes=0, now=None):
    now = now or datetime.now(timezone.utc)
    today = local_date(now, tz_minutes)
    words = word_stats(conn, now)
    points = practice.point_stats(conn, now, learned_only=False)
    learned_words = [w for w in words if w["learned"]]
    learned_points = [p for p in points if p["learned"]]
    lessons = lesson_rows(words, points)

    word_days = [local_date(r[0], tz_minutes) for r in conn.execute("SELECT learned_at FROM learned")]
    point_ids = {p["id"] for p in grammar.points()}
    point_days = [local_date(r[1], tz_minutes) for r in conn.execute(
        "SELECT point_id, learned_at FROM grammar_learned") if r[0] in point_ids]
    answers = Counter(answer_days(conn, tz_minutes))
    learned = Counter(word_days + point_days)

    goal = {"target": get_goal(conn), "today": answers[today]}
    start = today - timedelta(days=CALENDAR_DAYS - 1)
    activity = [{"date": (start + timedelta(days=i)).isoformat(),
                 "answers": answers[start + timedelta(days=i)], "learned": learned[start + timedelta(days=i)]}
                for i in range(CALENDAR_DAYS)]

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
        "learned_over_time": learned_over_time(word_days, point_days, today),
        "activity": activity,
        "streak": streaks(set(answers) | set(learned), today),
        "goal": goal,
        "next": next_steps(words, points, goal),
        "mistakes": {
            "words": [{k: w[k] for k in ("id", "hangul", "english", "lesson", *MISS_FIELDS)}
                      for w in trouble(learned_words)[:MISSED_WORDS]],
            "grammar": [{k: p[k] for k in ("id", "title", "lesson", *MISS_FIELDS)}
                        for p in trouble(learned_points)[:MISSED_POINTS]],
        },
    }
