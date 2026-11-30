"""Compares Haiku and Jev at picking a topic's words. Makes real, paid API calls.

    python -m scripts.compare_topics --db path/to/gongbu.db
"""
import argparse
import sqlite3
import time
from pathlib import Path

from app import jev, llm, topics

TOPICS = ["food", "transportation", "family", "time and days", "school"]
CHUNK = 200
CUTOFFS = (0.5, 0.7)
LISTED_FROM = 0.3
JEV_PRICE_PER_TOKEN = 0.042 / 1_000_000

TASK = "A Korean learner wants to study vocabulary by topic. Decide for each word whether it belongs to the topic."
CRITERIA = {
    "true": 'The word clearly belongs to the topic as a learner would understand it (for example "food" includes '
            "dishes, ingredients, drinks, and eating and cooking words).",
    "false": "The word is unrelated to the topic, or only loosely related.",
}


def load_words(path):
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    return conn.execute("SELECT hangul, english FROM words ORDER BY lesson, id").fetchall()


def haiku_pick(topic, words):
    lines = {f"{hangul} = {english}" for hangul, english in words}
    prompt = f"Topic: {topic}\n\nVocabulary (Korean = English):\n" + "\n".join(f"{h} = {e}" for h, e in words)
    before = dict(llm.usage)
    start = time.perf_counter()
    data = llm.call_json("topic-eval", topics.TOPIC_SYSTEM, prompt, topics.TOPIC_SCHEMA,
                         max_tokens=8000, effort="medium")
    picked = {" ".join(str(p).split()) for p in data.get("words") or []} & lines
    return {
        "picked": picked,
        "seconds": time.perf_counter() - start,
        "input_tokens": llm.usage["input_tokens"] - before["input_tokens"],
        "output_tokens": llm.usage["output_tokens"] - before["output_tokens"],
    }


def ask_with_retry(state, questions, attempts=4):
    for attempt in range(attempts):
        try:
            return jev.ask(state, questions)
        except jev.JevError:
            if attempt == attempts - 1:
                raise
            time.sleep(2 ** attempt)


def jev_score(topic, words):
    scores = {}
    before = jev.usage["input_tokens"]
    start = time.perf_counter()
    for first in range(0, len(words), CHUNK):
        chunk = words[first:first + CHUNK]
        questions = {
            f"w{i}": {"instructions": f'The Korean vocabulary word "{h}" (English: {e}) belongs to the topic.',
                      "criteria": CRITERIA}
            for i, (h, e) in enumerate(chunk)
        }
        answers = ask_with_retry({"task": TASK, "topic": topic}, questions)
        for i, (h, e) in enumerate(chunk):
            scores[f"{h} = {e}"] = answers[f"w{i}"]
    return {"scores": scores, "seconds": time.perf_counter() - start,
            "input_tokens": jev.usage["input_tokens"] - before}


def listing(title, lines, scores):
    ranked = sorted(lines, key=lambda line: -scores[line])
    body = "\n".join(f"- [ ] {line}  (Jev {scores[line]:.2f})" for line in ranked) or "- none"
    return f"### {title} ({len(ranked)})\n\n{body}\n"


def topic_report(topic, haiku, scored):
    scores = scored["scores"]
    rows = [f"## {topic}\n",
            f"- Haiku: {len(haiku['picked'])} words, {haiku['seconds']:.1f}s, "
            f"{haiku['input_tokens']} input and {haiku['output_tokens']} output tokens",
            f"- Jev: {scored['seconds']:.1f}s, {scored['input_tokens']} input tokens, "
            f"${scored['input_tokens'] * JEV_PRICE_PER_TOKEN:.4f}"]
    for cutoff in CUTOFFS:
        chosen = {line for line, p in scores.items() if p >= cutoff}
        rows.append(f"- Jev at {cutoff}: {len(chosen)} words, {len(chosen & haiku['picked'])} also chosen by Haiku")
    main = {line for line, p in scores.items() if p >= CUTOFFS[0]}
    near = {line for line, p in scores.items() if LISTED_FROM <= p < CUTOFFS[0]} - haiku["picked"]
    rows += ["",
             listing(f"Both chose (Jev at {CUTOFFS[0]})", main & haiku["picked"], scores),
             listing("Only Jev chose", main - haiku["picked"], scores),
             listing("Only Haiku chose", haiku["picked"] - main, scores),
             listing(f"Near misses (Jev {LISTED_FROM} to {CUTOFFS[0]}, not chosen by Haiku)", near, scores)]
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True)
    parser.add_argument("--out", default="data/topic_eval/report.md")
    args = parser.parse_args()
    jev.TIMEOUT = 60.0

    words = load_words(args.db)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sections = [f"# Topic test: Haiku and Jev on {len(words)} words\n\n"
                "Mark each word that belongs to the topic. An unmarked word does not belong.\n"]
    for topic in TOPICS:
        print(topic, flush=True)
        sections.append(topic_report(topic, haiku_pick(topic, words), jev_score(topic, words)))
        out.write_text("\n".join(sections), encoding="utf-8")
    print(f"Wrote {out.resolve()}")


if __name__ == "__main__":
    main()
