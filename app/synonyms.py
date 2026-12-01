"""A second opinion on a typed English meaning that the word list does not spell out.

The word list gives one or two meanings ("refrigerator"), and the lenient check only forgives typos,
so a right answer in other words ("fridge") would count as wrong. Haiku decides those, once per
word and answer: the verdict is saved and reused."""
from app.drill import now_iso
from app.learn import normalize_english
from app.llm import LLMError, call_json

SYSTEM = """A beginner learning Korean saw a Korean word and typed what it means in English.
The word list gives its meaning. Decide whether the learner's answer is also a right meaning of the Korean word.

Accept:
- synonyms and other common ways to say the same thing ("fridge" for "refrigerator", "chilly" for "to be cold")
- British or American spellings and short informal forms
- another form of the same meaning ("cook" for "to cook", "happy" for "to be happy", "car" for "cars")
- another real meaning of the Korean word, even if the list leaves it out

Reject:
- a different meaning, a related but different thing ("freezer" for "refrigerator", "teacher" for "student")
- an answer that is much broader or narrower ("animal" for "dog", "food" for "rice")
- an answer that only matches part of a phrase meaning

reason: one short sentence for the learner, in plain English."""

SCHEMA = {
    "type": "object",
    "properties": {"correct": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["correct", "reason"],
    "additionalProperties": False,
}


def judge(conn, hangul, expected, answer):
    """{correct, reason} for an answer the lenient check refused, or None when no verdict can be had."""
    key = normalize_english(answer)
    if not key:
        return None
    row = conn.execute("SELECT correct, reason FROM meaning_judgments WHERE hangul = ? AND answer = ?",
                       (hangul, key)).fetchone()
    if row:
        return {"correct": bool(row[0]), "reason": row[1]}
    try:
        data = call_json("meaning-check", SYSTEM,
                         f"Korean word: {hangul}\nMeaning in the word list: {expected}\nLearner's answer: {answer}",
                         SCHEMA, max_tokens=300)
    except LLMError:
        return None
    if not isinstance(data.get("correct"), bool):
        return None
    verdict = {"correct": data["correct"], "reason": str(data.get("reason", "")).strip()}
    conn.execute("INSERT OR REPLACE INTO meaning_judgments (hangul, answer, correct, reason, created_at) "
                 "VALUES (?, ?, ?, ?, ?)", (hangul, key, int(verdict["correct"]), verdict["reason"], now_iso()))
    conn.commit()
    return verdict


def check(conn, hangul, expected, answer, english_ok, other_meanings):
    """{correct, note}: the lenient check first, then Haiku for an answer it refuses."""
    if english_ok(expected, answer, other_meanings):
        return {"correct": True, "note": None}
    verdict = judge(conn, hangul, expected, answer)
    if verdict and verdict["correct"]:
        return {"correct": True, "note": f"Also right: {verdict['reason']} (checked by AI)"}
    return {"correct": False, "note": None}
