import difflib
import random
import re

from app.checker import answer_variants, check, normalize
from app.drill import now_iso

BATCH_SIZE = 5
COMMON_GROUP = 100
TYPO_RATIO = 0.85
HANGUL = re.compile(r"[가-힣]")


def cloze(form, rng=random):
    """Mask one syllable of a word with 2+ syllables, e.g. 선생님 -> 선_님. None for 1 syllable."""
    positions = [i for i, ch in enumerate(form) if HANGUL.match(ch)]
    if len(positions) < 2:
        return None
    i = rng.choice(positions)
    return {"index": i, "masked": form[:i] + "_" + form[i + 1:]}


def course_map(conn):
    """Each course lesson with its progress, and the lesson to continue with: the one of the latest
    learned course word, or the first unfinished one when that is complete. None when all are done."""
    lessons = [{"lesson": r[0], "total": r[1], "learned": r[2]} for r in conn.execute(
        """SELECT w.lesson, count(*), count(l.word_id) FROM words w LEFT JOIN learned l ON l.word_id = w.id
           WHERE w.lesson IS NOT NULL GROUP BY w.lesson ORDER BY w.lesson""")]
    unfinished = [x["lesson"] for x in lessons if x["learned"] < x["total"]]
    latest = conn.execute(
        """SELECT w.lesson FROM learned l JOIN words w ON w.id = l.word_id WHERE w.lesson IS NOT NULL
           ORDER BY l.learned_at DESC, l.rowid DESC LIMIT 1""").fetchone()
    following = latest[0] if latest and latest[0] in unfinished else next(iter(unfinished), None)
    return {"continue": following, "lessons": lessons}


def course_position(conn):
    """The highest course lesson the learner has reached, at least 1. Use it only to limit words the
    learner has not learned: practice is already limited to what was learned."""
    from app import grammar
    words = conn.execute("SELECT max(w.lesson) FROM learned l JOIN words w ON w.id = l.word_id").fetchone()[0]
    learned = grammar.learned_points(conn)
    return max([1, words or 1] + [p["lesson"] for p in grammar.points() if p["id"] in learned])


def common_ids(conn):
    """The common words' ids, most frequent first."""
    return [r[0] for r in conn.execute("SELECT id FROM words WHERE common_rank IS NOT NULL ORDER BY common_rank, id")]


def common_group_ids(conn, group):
    return common_ids(conn)[(group - 1) * COMMON_GROUP:group * COMMON_GROUP] if group > 0 else []


def common_map(conn):
    """The common words in groups by rank, each with its progress, and the first unfinished group."""
    ids = common_ids(conn)
    learned = {r[0] for r in conn.execute("SELECT word_id FROM learned")}
    groups = []
    for first in range(0, len(ids), COMMON_GROUP):
        part = ids[first:first + COMMON_GROUP]
        groups.append({"group": len(groups) + 1, "first": first + 1, "last": first + len(part),
                       "total": len(part), "learned": sum(i in learned for i in part)})
    following = next((g["group"] for g in groups if g["learned"] < g["total"]), None)
    return {"continue": following, "groups": groups}


def topic_words(conn, ids):
    """The topic's words in the given order, each marked learned or not."""
    rows = {r[0]: r for r in conn.execute(
        """SELECT w.id, w.hangul, w.english, l.word_id IS NOT NULL, w.lesson, w.common_rank FROM words w
           LEFT JOIN learned l ON l.word_id = w.id""")}
    return [{"hangul": rows[i][1], "english": rows[i][2], "learned": bool(rows[i][3]),
             "lesson": rows[i][4], "common": rows[i][5] is not None} for i in ids]


def batch(conn, lesson=None, ids=None, size=BATCH_SIZE, rng=random):
    """The next words to learn from one course lesson, or from a list of ids (a topic or a group of
    common words) in the list's order."""
    rows = conn.execute(
        """SELECT w.id, w.hangul, w.english, w.lesson, w.common_rank FROM words w
           WHERE NOT EXISTS (SELECT 1 FROM learned l WHERE l.word_id = w.id) ORDER BY w.lesson, w.id"""
    ).fetchall()
    if lesson is not None:
        rows = [r for r in rows if r[3] == lesson]
    if ids is not None:
        order = {word_id: i for i, word_id in enumerate(ids)}
        rows = sorted((r for r in rows if r[0] in order), key=lambda r: order[r[0]])
    words = []
    for word_id, hangul, english, word_lesson, rank in rows[:size]:
        form = answer_variants(hangul)[0]
        words.append({
            "id": word_id, "hangul": hangul, "english": english, "lesson": word_lesson, "common": rank is not None,
            "form": form, "cloze": cloze(form, rng),
        })
    return words


def normalize_english(text):
    text = re.sub(r"['’]", "", text.lower())  # mother’s, mother's -> mothers
    words = re.sub(r"[^\w\s]", " ", text).split()
    return " ".join(w for w in words if w not in ("a", "an", "the"))


def split_meanings(text, keep_notes=False):
    """Separate meanings on , / ; and drop asterisks. Bracketed notes are dropped, or with
    keep_notes kept as plain words ("that (thing)" -> "that thing")."""
    text = re.sub(r"[()]", " ", text) if keep_notes else re.sub(r"\([^)]*\)", "", text)
    parts = re.split(r"[,/;]", text.replace("*", ""))
    return [m for m in (normalize_english(p) for p in parts) if m]


def meanings(english):
    """Accepted English answers: "to be interested in" also accepts "be interested in" and "interested in",
    and "that (thing)" accepts "that" and "that thing"."""
    accepted = set()
    for meaning in split_meanings(english) + split_meanings(english, keep_notes=True):
        accepted.add(meaning)
        for prefix in ("to be ", "to "):
            if meaning.startswith(prefix):
                accepted.add(meaning[len(prefix):])
    return accepted


def english_ok(english, answer):
    """Lenient check of a typed English meaning, allowing a small typo.
    An answer listing several meanings ("I, me") is accepted when each one is right.
    """
    accepted = meanings(english)

    def close(typed):
        return typed in accepted or len(typed) >= 4 and any(
            difflib.SequenceMatcher(None, typed, m).ratio() >= TYPO_RATIO for m in accepted
        )

    typed = split_meanings(answer)
    return bool(typed) and all(close(t) for t in typed)


def cloze_check(form, index, answer):
    """Check a filled-in blank: either just the missing syllable, or the whole word typed over."""
    if len(normalize(answer).replace(" ", "")) <= 1:
        return {**check(form[index], answer), "expected": form}
    return check(form, answer)


def get_word(conn, word_id):
    return conn.execute("SELECT hangul, english FROM words WHERE id = ?", (word_id,)).fetchone()


def mark_learned(conn, word_id, ts=None):
    conn.execute("INSERT OR IGNORE INTO learned (word_id, learned_at) VALUES (?, ?)", (word_id, ts or now_iso()))
    conn.commit()
