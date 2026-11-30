import bisect
from datetime import datetime, timezone


def days_since(last_seen, now):
    seen = datetime.fromisoformat(last_seen)
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    return max((now - seen).total_seconds() / 86400, 0)


MAX_HALF_LIFE = 64  # cap on the streak multiplier: 64 days, 640 answers
ANSWERS_PER_DAY = 10  # half-life in answers per day of half-life: a miss means 1 day or 10 answers


RECENT_ANSWERS = 10  # accuracy looks only this far back, so old mistakes stop counting
TROUBLE_ANSWERS = 5  # a miss this recent puts an item on the weak lists


def recent_counts(results):
    """results: right or wrong (True or False) for one item, oldest first."""
    recent, latest = results[-RECENT_ANSWERS:], results[-TROUBLE_ANSWERS:]
    return {"recent_attempts": len(recent), "recent_fails": recent.count(False),
            "latest_attempts": len(latest), "latest_fails": latest.count(False)}


def trouble(items):
    """The items with a recent miss, most recent misses first, then least confident."""
    return sorted((i for i in items if i["latest_fails"]),
                  key=lambda i: (-i["latest_fails"], i["confidence"], i["lesson"]))


def confidence_parts(attempts, fails, streak, last_correct, now, gap=0):
    """The pieces of confidence: accuracy x time decay x answer decay. attempts and fails cover the
    last RECENT_ANSWERS answers only.

    Smoothed accuracy: one lucky answer is not certainty (1/1 -> 0.67, 10/10 -> 0.92).
    Both decays count from the last *correct* answer, since only a correct answer shows the word
    is remembered: time decay halves every half_life days since then, and answer decay every
    half_life * ANSWERS_PER_DAY drill answers since then (gap, including misses of this word).
    Each correct answer in a row doubles the half-life. So a wrong answer (lower accuracy,
    streak reset, one more answer) can never raise confidence, and a right one never lowers it.
    A word never answered correctly is 0.
    """
    if not attempts or last_correct is None:
        accuracy = (attempts - fails + 1) / (attempts + 2) if attempts else 0.0
        return {"accuracy": accuracy, "time_decay": 0.0, "answer_decay": 0.0, "half_life": 1, "confidence": 0.0}
    accuracy = (attempts - fails + 1) / (attempts + 2)
    half_life = min(2 ** streak, MAX_HALF_LIFE)
    time_decay = 0.5 ** (days_since(last_correct, now) / half_life)
    answer_decay = 0.5 ** (gap / (half_life * ANSWERS_PER_DAY))
    return {"accuracy": accuracy, "time_decay": time_decay, "answer_decay": answer_decay,
            "half_life": half_life, "confidence": accuracy * time_decay * answer_decay}


def confidence(attempts, fails, streak, last_correct, now, gap=0):
    """Estimated chance (0 to 1) that you know the word right now."""
    return confidence_parts(attempts, fails, streak, last_correct, now, gap)["confidence"]


def word_events(conn):
    """Every answer about a word as (word id, correct, ts, attempt id): Words-drill answers, and the
    per-word verdicts of Sentence answers, which carry the id and time of their sentence answer."""
    rows = conn.execute("SELECT ref_id, correct, ts, id FROM attempts WHERE kind = 'word'").fetchall()
    rows += conn.execute(
        """SELECT v.word_id, v.correct, a.ts, a.id FROM sentence_word_verdicts v
           JOIN attempts a ON a.id = v.attempt_id"""
    ).fetchall()
    return [tuple(r) for r in rows]


def since_correct(conn):
    """For each word answered correctly at least once: when it last was, and how many answers
    (Words-drill answers to any word, and Sentence answers, one each) came after it."""
    last = {}
    for word_id, correct, ts, attempt_id in word_events(conn):
        if correct and attempt_id > last.get(word_id, (-1, None))[0]:
            last[word_id] = (attempt_id, ts)
    answer_ids = sorted(r[0] for r in conn.execute("SELECT id FROM attempts WHERE kind IN ('word', 'sentence')"))
    return {word_id: (ts, len(answer_ids) - bisect.bisect_right(answer_ids, attempt_id))
            for word_id, (attempt_id, ts) in last.items()}


def streaks(conn):
    """Number of correct answers in a row, counting back from the latest, per word id."""
    result, finished = {}, set()
    rows = sorted(word_events(conn), key=lambda e: (e[0], e[2], e[3]), reverse=True)
    for word_id, correct, _, _ in rows:
        if word_id in finished:
            continue
        if correct:
            result[word_id] = result.get(word_id, 0) + 1
        else:
            result.setdefault(word_id, 0)
            finished.add(word_id)
    return result


PICK_CEILING = 0.7  # multiple choice alone can never take a word past this: it shows recognition, not spelling
PICK_STEP = 0.5  # each right pick in a row covers this share of what is left of the ceiling


def pick_runs(conn, last_typed):
    """For each word with a multiple-choice answer: how many right picks it has since its last miss
    (typed or picked), when it was last answered right, how many typed answers came after that, and
    how many picks it has in all. last_typed: since_correct() output."""
    picks = conn.execute("SELECT word_id, correct, ts FROM word_picks ORDER BY ts, id").fetchall()
    if not picks:
        return {}
    last_miss = {}
    misses = [(w, ts) for w, correct, ts, _ in word_events(conn) if not correct]
    misses += [(w, ts) for w, correct, ts in picks if not correct]
    for word_id, ts in misses:
        last_miss[word_id] = max(ts, last_miss.get(word_id, ""))
    typed_times = sorted(r[0] for r in conn.execute("SELECT ts FROM attempts WHERE kind IN ('word', 'sentence')"))
    runs = {}
    for word_id, correct, ts in picks:
        run = runs.setdefault(word_id, {"run": 0, "right": last_typed.get(word_id, (None, 0))[0], "picks": 0})
        run["picks"] += 1
        if correct:
            run["right"] = max(ts, run["right"] or "")
            run["run"] += ts > last_miss.get(word_id, "")
    for run in runs.values():
        run["gap"] = len(typed_times) - bisect.bisect_right(typed_times, run["right"]) if run["right"] else 0
    return runs


def pick_credit(run, now):
    """0 to 1: how much right picks count now. It fades by half in a day or in 10 typed answers,
    counted from the last right answer of either kind, and any miss clears it."""
    if not run or not run["run"]:
        return 0.0
    fade = 0.5 ** days_since(run["right"], now) * 0.5 ** (run["gap"] / ANSWERS_PER_DAY)
    return (1 - PICK_STEP ** run["run"]) * fade


def with_picks(typed, credit):
    """Confidence from typing, raised toward the ceiling by pick credit. It rises with either one,
    so a right answer never lowers it and a miss never raises it."""
    return typed + max(PICK_CEILING - typed, 0) * credit


def results_by_word(conn):
    """Right or wrong for every typed answer about each word, oldest first."""
    results = {}
    for word_id, correct, _, _ in sorted(word_events(conn), key=lambda e: (e[2], e[3])):
        results.setdefault(word_id, []).append(bool(correct))
    return results


def word_stats(conn, now=None):
    now = now or datetime.now(timezone.utc)
    streak_by_id = streaks(conn)
    correct_by_id = since_correct(conn)
    picks_by_id = pick_runs(conn, correct_by_id)
    results = results_by_word(conn)
    rows = conn.execute(
        """SELECT w.id, w.hangul, w.english, w.lesson,
                  coalesce(s.attempts, 0), coalesce(s.fails, 0), s.last_seen, l.word_id IS NOT NULL
           FROM words w LEFT JOIN stats s ON s.word_id = w.id LEFT JOIN learned l ON l.word_id = w.id
           ORDER BY w.lesson, w.id"""
    ).fetchall()
    words = []
    for word_id, hangul, english, lesson, attempts, fails, last_seen, learned in rows:
        streak = streak_by_id.get(word_id, 0)
        last_correct, gap = correct_by_id.get(word_id, (None, 0))
        recent = recent_counts(results.get(word_id, []))
        parts = confidence_parts(recent["recent_attempts"], recent["recent_fails"], streak, last_correct, now, gap)
        run = picks_by_id.get(word_id)
        credit = pick_credit(run, now)
        parts["confidence"] = with_picks(parts["confidence"], credit)
        words.append({
            "id": word_id, "hangul": hangul, "english": english, "lesson": lesson,
            "attempts": attempts, "fails": fails,
            "fail_rate": fails / attempts if attempts else None,
            "last_seen": last_seen,
            "days_since": days_since(last_seen, now) if last_seen else None,
            "streak": streak,
            "last_correct": last_correct,
            "gap": gap,
            **recent,
            **parts,
            "picks": run["picks"] if run else 0,
            "pick_credit": credit,
            "learned": bool(learned),
        })
    return words


def in_scope(words, topic_ids=None, learned_only=False):
    """Narrow word_stats() output to a topic's words and/or to learned words."""
    return [
        w for w in words
        if (topic_ids is None or w["id"] in topic_ids) and (w["learned"] or not learned_only)
    ]
