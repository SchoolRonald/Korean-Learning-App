import difflib
import random
import unicodedata
from datetime import datetime, timezone

from app.checker import answer_variants, check_entry, demonstrative_partner

CHOICE_BELOW = 0.5  # words less confident than this are asked as multiple choice
CHOICES = 4
NEAR_POOL = 10  # wrong choices are drawn from this many of the most similar spellings


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def grade_word(conn, word_id, answer):
    """Check an answer for a word. Returns None if the word does not exist."""
    word = conn.execute("SELECT hangul, english FROM words WHERE id = ?", (word_id,)).fetchone()
    if word is None:
        return None
    result = check_entry(word[0], answer)
    if not result["correct"]:
        # Another word with the same English meaning is also a right answer.
        others = conn.execute(
            "SELECT hangul FROM words WHERE lower(english) = lower(?) AND id != ?", (word[1], word_id)
        ).fetchall()
        if any(check_entry(o[0], answer)["correct"] for o in others):
            result.update(correct=True, note=f"Also correct. This card's word is {word[0]}.")
        else:
            partner = demonstrative_partner(word[0], word[1])
            if partner and check_entry(partner, answer)["correct"]:
                near, far = sorted([word[0], partner], key=lambda w: w.startswith("저"))
                result.update(correct=True, note=f"Also correct: both {word[0]} and {partner} mean \"{word[1]}\". "
                              f"{near} is near the listener, {far} is far from both of you.")
    return result


def choices_for(conn, word_id, rng=random):
    """The word and three wrong choices in random order, or None when there are not enough. Wrong
    choices look like the word, so picking takes some care with spelling. None of them shares a
    meaning with it or would be accepted as a typed answer."""
    from app.learn import meanings
    word = conn.execute("SELECT hangul, english FROM words WHERE id = ?", (word_id,)).fetchone()
    answer = answer_variants(word[0])[0]
    verb_like = answer.endswith("다")
    wanted = unicodedata.normalize("NFD", answer)

    def likeness(form):
        spelling = difflib.SequenceMatcher(None, wanted, unicodedata.normalize("NFD", form)).ratio()
        return spelling + (form.endswith("다") == verb_like) - 0.1 * abs(len(form) - len(answer))

    others = {}
    for hangul, english in conn.execute("SELECT hangul, english FROM words WHERE id != ?", (word_id,)):
        form = answer_variants(hangul)[0]
        if form != answer and not meanings(english) & meanings(word[1]):
            others.setdefault(form, likeness(form))
    near = []
    for form in sorted(others, key=lambda f: (-others[f], f)):
        if not grade_word(conn, word_id, form)["correct"]:
            near.append(form)
        if len(near) == NEAR_POOL:
            break
    if len(near) < CHOICES - 1:
        return None
    options = [answer, *rng.sample(near, CHOICES - 1)]
    rng.shuffle(options)
    return options


def record_pick(conn, word_id, choice, correct, ts=None):
    """A multiple-choice answer. Kept apart from typed answers: it does not count toward accuracy."""
    conn.execute("INSERT INTO word_picks (word_id, choice, correct, ts) VALUES (?, ?, ?, ?)",
                 (word_id, choice, int(correct), ts or now_iso()))
    conn.commit()


def record_word_attempt(conn, word_id, answer, correct, ts=None):
    ts = ts or now_iso()
    conn.execute(
        "INSERT INTO attempts (kind, ref_id, answer, correct, ts) VALUES ('word', ?, ?, ?, ?)",
        (word_id, answer, int(correct), ts),
    )
    conn.execute(
        """INSERT INTO stats (word_id, attempts, fails, last_seen) VALUES (?, 1, ?, ?)
           ON CONFLICT (word_id) DO UPDATE SET
             attempts = attempts + 1, fails = fails + excluded.fails, last_seen = excluded.last_seen""",
        (word_id, int(not correct), ts),
    )
    conn.commit()
