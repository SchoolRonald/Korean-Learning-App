import os
import time

from app import krdict
from app.drill import now_iso
from app.learn import meanings, split_meanings
from app.llm import LLMError, call_json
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


AI_SYSTEM = """For each Korean vocabulary word, give its part of speech for the English meaning shown.
Use one of: """ + ", ".join(dict.fromkeys(TYPES.values())) + """, or "unclear" when you are not sure."""


def ai_types(words):
    """Haiku's part of speech for each word, for when krdict cannot be reached. {} when it fails too."""
    allowed = list(dict.fromkeys(TYPES.values())) + ["unclear"]
    schema = {"type": "object", "properties": {"types": {"type": "array", "items": {
        "type": "object", "properties": {"index": {"type": "integer"}, "type": {"type": "string", "enum": allowed}},
        "required": ["index", "type"], "additionalProperties": False}}},
        "required": ["types"], "additionalProperties": False}
    lines = "\n".join(f"{i}. {w['form']} = {w['english']}" for i, w in enumerate(words))
    try:
        data = call_json("word-types", AI_SYSTEM, lines, schema, max_tokens=1500)
    except LLMError:
        return {}
    return {t["index"]: t["type"] for t in data.get("types", [])
            if isinstance(t, dict) and t.get("type") in allowed and t["type"] != "unclear"}


def add_types(conn, words, get=quick_fetch, ask_ai=None):
    """Sets each word's "type", looking up in krdict the ones not saved yet. A word has None when
    its type is unclear or krdict cannot be reached. An unreachable krdict is left alone for a while."""
    global _paused_until
    online = bool(os.environ.get("KRDICT_API_KEY")) and time.time() >= _paused_until
    missing = []
    for word in words:
        row = conn.execute("SELECT type FROM word_types WHERE hangul = ? AND english = ?",
                           (word["hangul"], word["english"])).fetchone()
        word["type"] = row[0] if row else None
        if row:
            continue
        if not online:
            missing.append(word)
            continue
        try:
            matches = [m for m in krdict.search(word["form"], get) if m["word"] == word["form"]]
        except krdict.KrdictError:
            _paused_until = time.time() + PAUSE_AFTER_FAILURE
            online = False
            missing.append(word)
            continue
        word["type"] = choose_type(matches, word["english"])
        conn.execute("INSERT OR REPLACE INTO word_types (hangul, english, type, created_at) VALUES (?, ?, ?, ?)",
                     (word["hangul"], word["english"], word["type"], now_iso()))
        conn.commit()
    if missing:
        for i, kind in (ask_ai or ai_types)(missing).items():
            if 0 <= i < len(missing):
                missing[i]["type"] = kind
                conn.execute("INSERT OR REPLACE INTO word_types (hangul, english, type, created_at) VALUES (?, ?, ?, ?)",
                             (missing[i]["hangul"], missing[i]["english"], kind, now_iso()))
        conn.commit()
    return words
