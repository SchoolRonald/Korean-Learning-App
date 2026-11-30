"""Compares Haiku and Jev at picking a topic's words. Makes real, paid API calls.

    python -m scripts.compare_topics --db path/to/gongbu.db
"""
import argparse
import sqlite3
import time
from pathlib import Path

from app import jev, llm, topics

TOPICS = ["food", "transportation", "family", "time and days", "school"]
CUTOFFS = (0.5, 0.7)
LISTED_FROM = 0.3
JEV_PRICE_PER_TOKEN = 0.042 / 1_000_000


def load_words(path):
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    return conn.execute("SELECT id, hangul, english FROM words ORDER BY id").fetchall()


def timed(score, topic, words, usage):
    before = dict(usage)
    start = time.perf_counter()
    scores = score(topic, words)
    spent = {key: usage[key] - before[key] for key in before}
    return scores, time.perf_counter() - start, spent


def listing(title, ids, lines, scores):
    ranked = sorted(ids, key=lambda i: -scores[i])
    body = "\n".join(f"- [ ] {lines[i]}  (Jev {scores[i]:.2f})" for i in ranked) or "- none"
    return f"### {title} ({len(ranked)})\n\n{body}\n"


def topic_report(topic, words):
    lines = {word_id: f"{hangul} = {english}" for word_id, hangul, english in words}
    haiku, haiku_seconds, haiku_usage = timed(topics.score_with_haiku, topic, words, llm.usage)
    scores, jev_seconds, jev_usage = timed(topics.score_with_jev, topic, words, jev.usage)
    picked = {i for i, p in haiku.items() if p}
    rows = [f"## {topic}\n",
            f"- Haiku: {len(picked)} words, {haiku_seconds:.1f}s, {haiku_usage['input_tokens']} input and "
            f"{haiku_usage['output_tokens']} output tokens",
            f"- Jev: {jev_seconds:.1f}s, {jev_usage['input_tokens']} input tokens, "
            f"${jev_usage['input_tokens'] * JEV_PRICE_PER_TOKEN:.4f}"]
    for cutoff in CUTOFFS:
        chosen = {i for i, p in scores.items() if p >= cutoff}
        rows.append(f"- Jev at {cutoff}: {len(chosen)} words, {len(chosen & picked)} also chosen by Haiku")
    main_set = {i for i, p in scores.items() if p >= CUTOFFS[0]}
    near = {i for i, p in scores.items() if LISTED_FROM <= p < CUTOFFS[0]} - picked
    rows += ["",
             listing(f"Both chose (Jev at {CUTOFFS[0]})", main_set & picked, lines, scores),
             listing("Only Jev chose", main_set - picked, lines, scores),
             listing("Only Haiku chose", picked - main_set, lines, scores),
             listing(f"Near misses (Jev {LISTED_FROM} to {CUTOFFS[0]}, not chosen by Haiku)", near, lines, scores)]
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True)
    parser.add_argument("--out", default="data/topic_eval/report.md")
    args = parser.parse_args()

    words = load_words(args.db)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sections = [f"# Topic test: Haiku and Jev on {len(words)} words\n\n"
                "Mark each word that belongs to the topic. An unmarked word does not belong.\n"]
    for topic in TOPICS:
        print(topic, flush=True)
        sections.append(topic_report(topic, words))
        out.write_text("\n".join(sections), encoding="utf-8")
    print(f"Wrote {out.resolve()}")


if __name__ == "__main__":
    main()
