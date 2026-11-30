import random
import re

from app.checker import answer_variants, check, normalize
from app.drill import now_iso

BATCH_SIZE = 5
WRONG_CHOICES = 3
TYPO_MIN_LENGTH = 4
VOWEL_LETTERS = set("aeiou")
KEY_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
KEY_SPOTS = {key: (row, column + row / 2) for row, keys in enumerate(KEY_ROWS) for column, key in enumerate(keys)}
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
           GROUP BY w.lesson ORDER BY w.lesson""")]
    unfinished = [x["lesson"] for x in lessons if x["learned"] < x["total"]]
    latest = conn.execute(
        """SELECT w.lesson FROM learned l JOIN words w ON w.id = l.word_id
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


def topic_words(conn, ids):
    """The topic's words in the given order, each marked learned or not."""
    rows = {r[0]: r for r in conn.execute(
        """SELECT w.id, w.hangul, w.english, l.word_id IS NOT NULL, w.lesson FROM words w
           LEFT JOIN learned l ON l.word_id = w.id""")}
    return [{"hangul": rows[i][1], "english": rows[i][2], "learned": bool(rows[i][3]), "lesson": rows[i][4]}
            for i in ids]


def batch(conn, lesson=None, ids=None, size=BATCH_SIZE, rng=random):
    """The next words to learn from one course lesson, or from a topic's ids in their order."""
    rows = conn.execute(
        """SELECT w.id, w.hangul, w.english, w.lesson FROM words w
           WHERE NOT EXISTS (SELECT 1 FROM learned l WHERE l.word_id = w.id) ORDER BY w.lesson, w.id"""
    ).fetchall()
    if lesson is not None:
        rows = [r for r in rows if r[3] == lesson]
    if ids is not None:
        order = {word_id: i for i, word_id in enumerate(ids)}
        rows = sorted((r for r in rows if r[0] in order), key=lambda r: order[r[0]])
    words = []
    for word_id, hangul, english, word_lesson in rows[:size]:
        form = answer_variants(hangul)[0]
        words.append({
            "id": word_id, "hangul": hangul, "english": english, "lesson": word_lesson,
            "form": form, "cloze": cloze(form, rng),
        })
    if words:
        spares = [{"form": answer_variants(r[0])[0], "english": r[1], "lesson": r[2]}
                  for r in conn.execute("SELECT hangul, english, lesson FROM words ORDER BY id")]
        for word in words:
            word["wrong"] = wrong_choices(word, [w for w in words if w is not word], spares, rng)
    return words


def wrong_choices(word, mates, spares, rng=random):
    """Up to 3 wrong choices for a word in the multiple-choice steps: the other words of its batch,
    topped up from spares. None of them shares a meaning or a spelling with it or with each other."""
    chosen, forms, taken = [], {word["form"]}, meanings(word["english"])
    mates, spares = list(mates), list(spares)
    rng.shuffle(mates)
    rng.shuffle(spares)
    for other in mates + sorted(spares, key=lambda s: s["lesson"] != word["lesson"]):
        if len(chosen) == WRONG_CHOICES:
            break
        senses = meanings(other["english"])
        if other["form"] in forms or senses & taken:
            continue
        forms.add(other["form"])
        taken |= senses
        chosen.append({"form": other["form"], "english": other["english"]})
    return chosen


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


def keys_touch(a, b):
    if a not in KEY_SPOTS or b not in KEY_SPOTS:
        return False
    (row_a, x_a), (row_b, x_b) = KEY_SPOTS[a], KEY_SPOTS[b]
    return abs(row_a - row_b) <= 1 and abs(x_a - x_b) <= 1


def is_slip(typed, meaning):
    """One typing or spelling slip: two letters swapped, one letter missing or extra, a wrong
    neighboring key, or one vowel for another. The first letter must be right, so "laughter" is not
    "daughter" and "fountain" is not "mountain"."""
    if len(meaning) < TYPO_MIN_LENGTH or [w[0] for w in typed.split()] != [w[0] for w in meaning.split()]:
        return False
    if len(typed) != len(meaning):
        shorter, longer = sorted((typed, meaning), key=len)
        return len(longer) - len(shorter) == 1 and any(
            longer[:i] + longer[i + 1:] == shorter for i in range(len(longer)))
    wrong = [i for i, (a, b) in enumerate(zip(typed, meaning)) if a != b]
    if len(wrong) == 2:
        i, j = wrong
        return j == i + 1 and typed[i] == meaning[j] and typed[j] == meaning[i]
    if len(wrong) != 1:
        return False
    a, b = typed[wrong[0]], meaning[wrong[0]]
    return {a, b} <= VOWEL_LETTERS or keys_touch(a, b)


def word_meanings(conn):
    """Every meaning in the word list. Typing one of these is a different word, never a typo."""
    return set().union(*(meanings(r[0]) for r in conn.execute("SELECT english FROM words")))


def english_ok(english, answer, other_meanings=frozenset()):
    """Lenient check of a typed English meaning, allowing a small typo.
    An answer listing several meanings ("I, me") is accepted when each one is right.
    """
    accepted = meanings(english)

    def close(typed):
        if typed in accepted or typed.replace(" ", "") in {m.replace(" ", "") for m in accepted}:
            return True
        return typed not in other_meanings and any(is_slip(typed, m) for m in accepted)

    typed = split_meanings(answer)
    return bool(typed) and all(close(t) for t in typed)


def cloze_check(form, index, answer):
    """Check a filled-in blank: either just the missing syllable, or the whole word typed over."""
    if len(normalize(answer).replace(" ", "")) <= 1:
        return {**check(form[index], answer), "expected": form}
    return check(form, answer)


def get_word(conn, word_id):
    return conn.execute("SELECT hangul, english FROM words WHERE id = ?", (word_id,)).fetchone()


def unmark_learned(conn, word_id):
    """Takes a word out of practice. Its answers are kept, so learning it again brings them back."""
    conn.execute("DELETE FROM learned WHERE word_id = ?", (word_id,))
    conn.commit()


def mark_learned(conn, word_id, ts=None):
    conn.execute("INSERT OR IGNORE INTO learned (word_id, learned_at) VALUES (?, ?)", (word_id, ts or now_iso()))
    conn.commit()
