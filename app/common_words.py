"""Adds the common words to the word list without ever making the same word twice.

    python -m app.common_words

A word is one row of the words table, whichever lists it is on. A common word that is already a
course word only gets a rank on that row. Where the spelling matches and the meaning is unclear,
the word is held until you mark it in the review file.
"""
import argparse
import csv
import json
from pathlib import Path

from app.checker import answer_variants, normalize
from app.db import connect, init_db
from app.learn import meanings

ROOT = Path(__file__).resolve().parent.parent
COMMON_JSON = ROOT / "wordlists" / "common.json"
LOCAL_JSON = ROOT / "data" / "common_local.json"
SOURCE_SETTING = "common_meanings"
REVIEW_CSV = Path("data") / "common_review.csv"
REVIEW_FIELDS = ["decision", "key", "korean", "common_meaning", "course_meaning"]
DECISIONS = ("same", "different")


def default_list():
    """The committed list, else the one built on this computer, else None."""
    return next((path for path in (COMMON_JSON, LOCAL_JSON) if path.exists()), None)


def load_list(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def meaning_source(conn):
    """Who wrote the loaded common words' English, for the page to name."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SOURCE_SETTING,)).fetchone()
    return row[0] if row else ""


def apply_list(conn, data, review=REVIEW_CSV):
    counts = apply_common(conn, data["entries"], review)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                 (SOURCE_SETTING, data.get("attribution", {}).get("meanings", "")))
    conn.commit()
    return counts


def read_marks(path):
    """The marked rows of the review file, as {(key, course meaning): row}."""
    if not Path(path).exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    marks = {}
    for line, row in enumerate(rows, start=2):
        decision = (row.get("decision") or "").strip().lower()
        if not decision:
            continue
        if decision not in DECISIONS:
            raise ValueError(f'{path} line {line}: write "same", "different" or nothing, not "{decision}"')
        marks[(row["key"], row["course_meaning"])] = {**{f: row[f] for f in REVIEW_FIELDS}, "decision": decision}
    return marks


def write_review(path, held, marks):
    """Every marked row, which a later run needs again, then one row for each course word a held
    entry might still be."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, REVIEW_FIELDS)
        writer.writeheader()
        writer.writerows(marks.values())
        for entry, candidates in held:
            for word in candidates:
                if (entry["key"], word["english"]) not in marks:
                    writer.writerow({"decision": "", "key": entry["key"], "korean": entry["hangul"],
                                     "common_meaning": entry["english"], "course_meaning": word["english"]})


def all_meanings(texts):
    return set().union(*(meanings(t) for t in texts)) if texts else set()


def agree(entry, english):
    return bool(all_meanings(entry["meanings"]) & meanings(english))


def spelled(word, hangul):
    return normalize(hangul) in answer_variants(word["hangul"])


def match(entry, course, decisions):
    """("same", course word), ("new", None) or ("held", candidate course words)."""
    candidates = [w for w in course if spelled(w, entry["hangul"])]
    if not candidates:
        return "new", None
    marked = {w["id"]: decisions.get((entry["key"], w["english"])) for w in candidates}
    chosen = [w for w in candidates if marked[w["id"]] == "same"]
    if chosen:
        return "same", chosen[0]
    undecided = [w for w in candidates if marked[w["id"]] != "different"]
    if not undecided:
        return "new", None
    agreeing = [w for w in undecided if agree(entry, w["english"])]
    if len(agreeing) > 1:
        primary = [w for w in agreeing if meanings(w["english"]) & meanings(entry["english"])]
        agreeing = primary or agreeing
    if len(agreeing) == 1:
        return "same", agreeing[0]
    return "held", undecided


HISTORY = ("SELECT 1 FROM learned WHERE word_id = ?", "SELECT 1 FROM stats WHERE word_id = ?",
           "SELECT 1 FROM sentence_word_verdicts WHERE word_id = ?",
           "SELECT 1 FROM attempts WHERE kind = 'word' AND ref_id = ?")


def has_history(conn, word_id):
    return any(conn.execute(query, (word_id,)).fetchone() for query in HISTORY)


def replace_in_sentences(conn, old, new):
    for sentence_id, word_ids, tokens in conn.execute("SELECT id, word_ids, tokens FROM sentences").fetchall():
        ids = json.loads(word_ids)
        parsed = json.loads(tokens) if tokens else None
        if old not in ids and not any(t.get("word_id") == old for t in parsed or []):
            continue
        for token in parsed or []:
            if token.get("word_id") == old:
                token["word_id"] = new
        conn.execute("UPDATE sentences SET word_ids = ?, tokens = ? WHERE id = ?",
                     (json.dumps(sorted({new if i == old else i for i in ids})),
                      json.dumps(parsed, ensure_ascii=False) if parsed is not None else None, sentence_id))


def merge_words(conn, old, new):
    """Moves everything learned about one word row to another and removes the first. Needed when a
    word added as a common word turns out to be a course word."""
    conn.execute("""INSERT OR IGNORE INTO learned (word_id, learned_at)
                    SELECT ?, learned_at FROM learned WHERE word_id = ?""", (new, old))
    conn.execute("""INSERT INTO stats (word_id, attempts, fails, last_seen)
                    SELECT ?, attempts, fails, last_seen FROM stats WHERE word_id = ?
                    ON CONFLICT (word_id) DO UPDATE SET attempts = attempts + excluded.attempts,
                      fails = fails + excluded.fails,
                      last_seen = max(coalesce(last_seen, ''), coalesce(excluded.last_seen, ''))""", (new, old))
    conn.execute("UPDATE attempts SET ref_id = ? WHERE kind = 'word' AND ref_id = ?", (new, old))
    conn.execute("UPDATE sentence_word_verdicts SET word_id = ? WHERE word_id = ?", (new, old))
    replace_in_sentences(conn, old, new)
    delete_word(conn, old)


def delete_word(conn, word_id):
    for table in ("learned", "stats", "topic_scores"):
        conn.execute(f"DELETE FROM {table} WHERE word_id = ?", (word_id,))
    conn.execute("DELETE FROM words WHERE id = ?", (word_id,))


def set_rank(conn, word_id, rank):
    conn.execute("UPDATE words SET common_rank = min(coalesce(common_rank, ?), ?) WHERE id = ?", (rank, rank, word_id))


def apply_common(conn, entries, review=REVIEW_CSV):
    """Matches every common entry against the word list. Safe to run again.
    Returns the counts of entries that were the same as a course word, new, or held."""
    marks = read_marks(review)
    decisions = {key: row["decision"] for key, row in marks.items()}
    course = [dict(r) for r in conn.execute("SELECT id, hangul, english FROM words WHERE lesson IS NOT NULL ORDER BY id")]
    extra = [dict(r) for r in conn.execute("SELECT id, hangul, english FROM words WHERE lesson IS NULL ORDER BY id")]
    counts = {"same": 0, "new": 0, "held": 0}
    held, used = [], set()
    conn.execute("UPDATE words SET common_rank = NULL")

    for entry in sorted(entries, key=lambda e: e["rank"]):
        kind, found = match(entry, course, decisions)
        # The row this entry (or one with the same meaning) already has among the common-only words.
        own = next((w for w in extra if normalize(w["hangul"]) == normalize(entry["hangul"])
                    and (w["english"] == entry["english"] or agree(entry, w["english"]))), None)
        counts[kind] += 1
        if kind == "same":
            set_rank(conn, found["id"], entry["rank"])
            if own:
                merge_words(conn, own["id"], found["id"])
                extra.remove(own)
        elif kind == "new":
            if own is None:
                word_id = conn.execute("INSERT INTO words (hangul, english, lesson) VALUES (?, ?, NULL)",
                                       (entry["hangul"], entry["english"])).lastrowid
                own = {"id": word_id, "hangul": entry["hangul"], "english": entry["english"]}
                extra.append(own)
            set_rank(conn, own["id"], entry["rank"])
            used.add(own["id"])
        else:
            held.append((entry, found))
            if own and has_history(conn, own["id"]):
                set_rank(conn, own["id"], entry["rank"])
                used.add(own["id"])

    for word in extra:
        if word["id"] not in used and not has_history(conn, word["id"]):
            delete_word(conn, word["id"])
    conn.commit()
    write_review(review, held, marks)
    return counts


def report(counts, review=REVIEW_CSV):
    lines = [f"Common words: {counts['same']} are course words, {counts['new']} are new, {counts['held']} are held."]
    if counts["held"]:
        lines.append(f'To decide the held words, write "same" or "different" in the first column of {review}, '
                     "then run: python -m app.common_words")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Add the common words to the word list.")
    parser.add_argument("--db", help="database path (default: GONGBU_DB or gongbu.db)")
    parser.add_argument("--list", help="common word file")
    parser.add_argument("--review", default=REVIEW_CSV, help="review file for held words")
    args = parser.parse_args()
    path = args.list or default_list()
    if path is None:
        raise SystemExit("Error: no common word file. See README: Common words.")
    conn = connect(args.db)
    init_db(conn)
    try:
        counts = apply_list(conn, load_list(path), args.review)
    except (ValueError, OSError) as e:
        conn.rollback()
        raise SystemExit(f"Error: {e}")
    print(report(counts, args.review))


if __name__ == "__main__":
    main()
