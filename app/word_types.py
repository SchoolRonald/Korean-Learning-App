import os
import time

from app import krdict
from app.drill import now_iso
from app.learn import meanings, split_meanings
from app.verbs import PAUSE_AFTER_FAILURE, english_words, quick_fetch

TYPES = {
    "명사": "noun", "대명사": "pronoun", "수사": "number", "조사": "particle", "동사": "verb",
    "형용사": "adjective", "관형사": "determiner", "부사": "adverb", "감탄사": "interjection",
    "의존 명사": "dependent noun", "보조 동사": "auxiliary verb", "보조 형용사": "auxiliary adjective",
}
PREDICATES = {"동사", "형용사", "보조 동사", "보조 형용사"}
_paused_until = 0.0


def choose_type(matches, english):
    """The type of the dictionary entries that mean what the word list says. Entries that tie are
    all named (다 is "all" as a noun and as an adverb). None when the meaning cannot decide."""
    matches = [m for m in matches if m["pos"] in TYPES]
    if english.lower().startswith("to "):
        matches = [m for m in matches if m["pos"] in PREDICATES] or matches
    wanted, wanted_words = meanings(english), english_words(english)

    def score(match):
        senses = [s for text in match["english"] for s in split_meanings(text)]
        phrases = {m for s in senses for m in meanings(s)}
        return len(wanted & phrases), len(wanted_words & english_words(" ".join(senses)))

    scores = [score(m) for m in matches]
    best = max(scores, default=(0, 0))
    if best == (0, 0):
        kinds = {m["pos"] for m in matches}
        return TYPES[kinds.pop()] if len(kinds) == 1 else None
    return " / ".join(dict.fromkeys(TYPES[m["pos"]] for m, s in zip(matches, scores) if s == best))


def add_types(conn, words, get=quick_fetch):
    """Sets each word's "type", looking up in krdict the ones not saved yet. A word has None when
    its type is unclear or krdict cannot be reached. An unreachable krdict is left alone for a while."""
    global _paused_until
    online = bool(os.environ.get("KRDICT_API_KEY")) and time.time() >= _paused_until
    for word in words:
        row = conn.execute("SELECT type FROM word_types WHERE hangul = ? AND english = ?",
                           (word["hangul"], word["english"])).fetchone()
        word["type"] = row[0] if row else None
        if row or not online:
            continue
        try:
            matches = [m for m in krdict.search(word["form"], get) if m["word"] == word["form"]]
        except krdict.KrdictError:
            _paused_until = time.time() + PAUSE_AFTER_FAILURE
            online = False
            continue
        word["type"] = choose_type(matches, word["english"])
        conn.execute("INSERT OR REPLACE INTO word_types (hangul, english, type, created_at) VALUES (?, ?, ?, ?)",
                     (word["hangul"], word["english"], word["type"], now_iso()))
        conn.commit()
    return words
