import bisect
from datetime import datetime, timezone


def days_since(last_seen, now):
    seen = datetime.fromisoformat(last_seen)
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    return max((now - seen).total_seconds() / 86400, 0)


MAX_HALF_LIFE = 64  # cap on the streak multiplier: 64 days, 640 answers
ANSWERS_PER_DAY = 10  # half-life in answers per day of half-life: a miss means 1 day or 10 answers


def confidence_parts(attempts, fails, streak, last_correct, now, gap=0):
    """The pieces of confidence: accuracy x time decay x answer decay.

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


def word_stats(conn, now=None):
    now = now or datetime.now(timezone.utc)
    streak_by_id = streaks(conn)
    correct_by_id = since_correct(conn)
    rows = conn.execute(
        """SELECT w.id, w.hangul, w.english, w.lesson,
                  coalesce(s.attempts, 0), coalesce(s.fails, 0), s.last_seen, l.word_id IS NOT NULL, w.common_rank
           FROM words w LEFT JOIN stats s ON s.word_id = w.id LEFT JOIN learned l ON l.word_id = w.id
           ORDER BY w.lesson, w.id"""
    ).fetchall()
    words = []
    for word_id, hangul, english, lesson, attempts, fails, last_seen, learned, rank in rows:
        streak = streak_by_id.get(word_id, 0)
        last_correct, gap = correct_by_id.get(word_id, (None, 0))
        parts = confidence_parts(attempts, fails, streak, last_correct, now, gap)
        words.append({
            "id": word_id, "hangul": hangul, "english": english, "lesson": lesson,
            "attempts": attempts, "fails": fails,
            "fail_rate": fails / attempts if attempts else None,
            "last_seen": last_seen,
            "days_since": days_since(last_seen, now) if last_seen else None,
            "streak": streak,
            "last_correct": last_correct,
            "gap": gap,
            **parts,
            "learned": bool(learned),
            "common": rank is not None,
        })
    return words


def course_order(word):
    """Sorts words by course lesson, with the words that are not in the course last."""
    return (word["lesson"] is None, word["lesson"] or 0, word["id"])


def list_counts(words):
    """Learned and total for the course and for the common words. A word on both counts in both."""
    lists = {"course": [w for w in words if w["lesson"] is not None], "common": [w for w in words if w["common"]]}
    return {name: {"learned": sum(w["learned"] for w in members), "total": len(members)} for name, members in lists.items()}


def in_scope(words, topic_ids=None, learned_only=False):
    """Narrow word_stats() output to a topic's words and/or to learned words."""
    return [
        w for w in words
        if (topic_ids is None or w["id"] in topic_ids) and (w["learned"] or not learned_only)
    ]
