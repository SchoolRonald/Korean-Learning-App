"""The learner's corrections to AI work: "I was right" on a grade, and reports of bad content.
Each one keeps a copy of what it changed in the corrections table, to measure the AI later."""
import json

from app.drill import now_iso
from app.memory import word_events


class CorrectionError(Exception):
    """A correction that cannot be made, with a message safe to show the user."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def rows(conn, query, *args):
    return [dict(r) for r in conn.execute(query, args)]


def one(conn, query, *args):
    found = rows(conn, query, *args)
    if not found:
        raise CorrectionError("That answer or item was not found.", 404)
    return found[0]


def keep(conn, kind, ref_id, before):
    conn.execute("INSERT INTO corrections (kind, ref_id, before, ts) VALUES (?, ?, ?, ?)",
                 (kind, ref_id, json.dumps(before, ensure_ascii=False), now_iso()))


def must_be_wrong(attempt):
    if attempt["correct"]:
        raise CorrectionError("This answer already counts as right.")


def sentence_grades(conn, attempt):
    """The word and grammar verdicts that came with one sentence answer."""
    return {
        "attempt": attempt,
        "words": rows(conn, "SELECT * FROM sentence_word_verdicts WHERE attempt_id = ?", attempt["id"]),
        "grammar": rows(conn, "SELECT * FROM grammar_attempts WHERE source = 'sentence' AND ts = ?", attempt["ts"]),
    }


def accept_sentence(conn, attempt_id):
    attempt = one(conn, "SELECT * FROM attempts WHERE id = ? AND kind = 'sentence'", attempt_id)
    must_be_wrong(attempt)
    grades = sentence_grades(conn, attempt)
    keep(conn, "accept_sentence", attempt["ref_id"], grades)
    conn.execute("UPDATE attempts SET correct = 1 WHERE id = ?", (attempt_id,))
    for verdict in grades["words"]:
        if not verdict["correct"]:
            conn.execute("UPDATE stats SET fails = max(fails - 1, 0) WHERE word_id = ?", (verdict["word_id"],))
    conn.execute("UPDATE sentence_word_verdicts SET correct = 1 WHERE attempt_id = ?", (attempt_id,))
    conn.execute("UPDATE grammar_attempts SET correct = 1, verdict = 'correct' WHERE source = 'sentence' AND ts = ?",
                 (attempt["ts"],))
    conn.commit()


def accept_grammar(conn, attempt_id):
    """Returns the grammar point of the accepted answer."""
    attempt = one(conn, "SELECT * FROM grammar_attempts WHERE id = ? AND source != 'sentence'", attempt_id)
    must_be_wrong(attempt)
    keep(conn, "accept_grammar", attempt["item_id"], {"attempt": attempt})
    conn.execute("UPDATE grammar_attempts SET correct = 1, verdict = 'correct' WHERE id = ?", (attempt_id,))
    conn.commit()
    return attempt["point_id"]


def accept_meaning(conn, attempt_id):
    """Returns the word of the accepted answer."""
    attempt = one(conn, "SELECT * FROM meaning_attempts WHERE id = ?", attempt_id)
    must_be_wrong(attempt)
    keep(conn, "accept_meaning", attempt["word_id"], {"attempt": attempt})
    conn.execute("UPDATE meaning_attempts SET correct = 1 WHERE id = ?", (attempt_id,))
    conn.commit()
    return attempt["word_id"]


def forget_word_answer(conn, word_id, correct):
    conn.execute("UPDATE stats SET attempts = attempts - 1, fails = max(fails - ?, 0) WHERE word_id = ?",
                 (int(not correct), word_id))
    conn.execute("DELETE FROM stats WHERE word_id = ? AND attempts <= 0", (word_id,))
    times = [ts for event_word, _, ts, _ in word_events(conn) if event_word == word_id]
    if times:
        conn.execute("UPDATE stats SET last_seen = ? WHERE word_id = ?", (max(times), word_id))


def report_sentence(conn, sentence_id):
    """Never serves the sentence again, and takes back every grade it gave."""
    sentence = one(conn, "SELECT * FROM sentences WHERE id = ?", sentence_id)
    if sentence["reported"]:
        return
    graded = [sentence_grades(conn, a) for a in
              rows(conn, "SELECT * FROM attempts WHERE kind = 'sentence' AND ref_id = ?", sentence_id)]
    keep(conn, "report_sentence", sentence_id, {"sentence": sentence, "answers": graded})
    for grades in graded:
        attempt = grades["attempt"]
        conn.execute("DELETE FROM sentence_word_verdicts WHERE attempt_id = ?", (attempt["id"],))
        conn.execute("DELETE FROM grammar_attempts WHERE source = 'sentence' AND ts = ?", (attempt["ts"],))
        conn.execute("DELETE FROM attempts WHERE id = ?", (attempt["id"],))
        for verdict in grades["words"]:
            forget_word_answer(conn, verdict["word_id"], verdict["correct"])
    conn.execute("UPDATE sentences SET reported = ? WHERE id = ?", (now_iso(), sentence_id))
    conn.commit()


def report_item(conn, item_id):
    """Never serves the practice item again, and takes back every grade it gave."""
    item = one(conn, "SELECT * FROM grammar_items WHERE id = ?", item_id)
    if item["reported"]:
        return
    answers = rows(conn, "SELECT * FROM grammar_attempts WHERE item_id = ?", item_id)
    keep(conn, "report_item", item_id, {"item": item, "answers": answers})
    conn.execute("DELETE FROM grammar_attempts WHERE item_id = ?", (item_id,))
    conn.execute("UPDATE grammar_items SET reported = ? WHERE id = ?", (now_iso(), item_id))
    conn.commit()
