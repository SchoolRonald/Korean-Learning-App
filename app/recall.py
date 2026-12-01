"""Korean to English: the learner sees a learned word and types what it means.

These answers have their own confidence. Word confidence estimates spelling, which reading a word
does not show."""
import random
from datetime import datetime, timezone

from app import synonyms
from app.drill import now_iso
from app.learn import english_ok, word_meanings
from app.memory import confidence_parts, in_scope, recent_counts, word_stats
from app.scheduler import TOP_K


def meaning_stats(conn, now=None):
    """Meaning confidence by word id, for the words answered at least once."""
    now = now or datetime.now(timezone.utc)
    answers = conn.execute("SELECT word_id, correct, ts FROM meaning_attempts ORDER BY id").fetchall()
    words = {}
    for index, (word_id, correct, ts) in enumerate(answers):
        w = words.setdefault(word_id, {"results": [], "streak": 0, "last_correct": None, "last_index": None})
        w["results"].append(bool(correct))
        w["streak"] = w["streak"] + 1 if correct else 0
        if correct:
            w["last_correct"], w["last_index"] = ts, index
    stats = {}
    for word_id, w in words.items():
        recent = recent_counts(w["results"])
        gap = len(answers) - w["last_index"] - 1 if w["last_index"] is not None else 0
        parts = confidence_parts(recent["recent_attempts"], recent["recent_fails"], w["streak"], w["last_correct"],
                                 now, gap)
        stats[word_id] = {"attempts": len(w["results"]), **recent, "confidence": parts["confidence"]}
    return stats


def meaning_confidence(conn, word_id):
    return meaning_stats(conn).get(word_id, {}).get("confidence", 0.0)


def next_word(conn, rng=random, exclude=None, topic_ids=None):
    """One of the learned words whose meaning is least certain, or None when there are none."""
    stats = meaning_stats(conn)
    words = in_scope(word_stats(conn), topic_ids, learned_only=True)
    words = [w for w in words if w["id"] != exclude] or words
    if not words:
        return None
    rng.shuffle(words)
    words.sort(key=lambda w: stats.get(w["id"], {}).get("confidence", 0.0))
    return rng.choice(words[:TOP_K])


def grade(conn, word_id, answer):
    """Checks and records a typed meaning. Returns None if the word does not exist. A spelling that
    is several words (저: "I" and "that") accepts any of their meanings, since only it is shown."""
    word = conn.execute("SELECT hangul FROM words WHERE id = ?", (word_id,)).fetchone()
    if word is None:
        return None
    expected = "; ".join(r[0] for r in conn.execute(
        "SELECT english FROM words WHERE hangul = ? ORDER BY id != ?, id", (word[0], word_id)))
    verdict = synonyms.check(conn, word[0], expected, answer, english_ok, word_meanings(conn))
    correct = verdict["correct"]
    before = meaning_confidence(conn, word_id)
    cur = conn.execute("INSERT INTO meaning_attempts (word_id, answer, correct, ts) VALUES (?, ?, ?, ?)",
                       (word_id, answer, int(correct), now_iso()))
    conn.commit()
    return {"correct": correct, "note": verdict["note"], "expected": expected, "hangul": word[0],
            "attempt_id": cur.lastrowid,
            "confidence_before": before, "confidence": meaning_confidence(conn, word_id)}
