"""Builds wordlists/common.json from the NIKL word list and the NIKL Basic Korean Dictionary.

    python -I scripts/build_common.py wordlists/nikl_learner_words.txt

Needs KRDICT_API_KEY. With JEV_API_KEY, Jev picks the meaning where the list and the dictionary
alone cannot. Run it once; the result is committed.
"""
import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402,F401  (loads .env)
from app import jev, krdict  # noqa: E402

ENCODING = "cp949"
LEVEL = "A"
UNRANKED = 100_000  # a few words, mostly place names, have no frequency rank: they come last
RETRIES = 8
PAUSE = 2.0  # krdict drops connections when requests come too fast
# The list's part-of-speech codes. 보 (auxiliary verbs) are grammar rather than new words.
POS = {
    "명": {"명사"}, "동": {"동사"}, "형": {"형용사"}, "부": {"부사"}, "수": {"수사", "관형사"}, "대": {"대명사"},
    "관": {"관형사"}, "의": {"의존 명사"}, "감": {"감탄사"}, "고": {"고유 명사", "명사"}, "불": {"부사"},
}
AUXILIARY = "보"
BEGINNER = "초급"
HANJA = re.compile(r"[一-鿿豈-﫿]+")
SURE = 0.7
LEAD = 0.15
MAX_ENGLISH = 3
ATTRIBUTION = {
    "words": "한국어 학습용 어휘 목록 (국립국어연구원, 2003), level A. 공공누리 제1유형.",
    "words_url": "https://www.korean.go.kr/front_eng/down/down_02V.do?etc_seq=70",
    "meanings": f"{krdict.ATTRIBUTION}, {krdict.LICENSE}",
    "meanings_url": "https://krdict.korean.go.kr/eng",
}

TASK = ("Match an entry of a Korean learner word list to its entry in a Korean dictionary. Several dictionary "
        "entries share the spelling. The list entry's note is a hint: Chinese characters, a gloss, or an example "
        "phrase where ~ stands for the word. With no note, it is the everyday meaning a beginner needs first.")


def read_list(path):
    """The level A rows as {rank, key, hangul, number, pos, note}, most frequent first."""
    entries = []
    for line in Path(path).read_text(encoding=ENCODING).splitlines():
        cells = [c.strip() for c in line.split("\t")]
        if len(cells) != 5 or cells[4] != LEVEL:
            continue
        rank, word, pos, note, _ = cells
        hangul, number = re.fullmatch(r"(.*?)(\d*)", word).groups()
        entries.append({"rank": int(rank) if rank else UNRANKED, "key": f"{word}|{pos}", "hangul": hangul, "number": number,
                        "pos": pos, "note": note})
    return sorted(entries, key=lambda e: (e["rank"], e["key"]))


def usable(text):
    return bool(text) and "no equivalent" not in text.lower()


def parse_candidates(xml_text, hangul):
    """The dictionary entries spelled exactly like the word that have an English meaning."""
    root = ET.fromstring(xml_text)
    if root.tag == "error":
        raise krdict.KrdictError(f"krdict error {root.findtext('error_code')}: {root.findtext('message')}")
    found = []
    for item in root.iter("item"):
        if (item.findtext("word") or "").strip() != hangul:
            continue
        senses = []
        for sense in item.findall("sense"):
            word = " ".join((sense.findtext("translation/trans_word") or "").split())
            if usable(word):
                senses.append({"english": word, "definition": " ".join((sense.findtext("definition") or "").split())})
        if senses:
            found.append({"code": item.findtext("target_code"), "pos": (item.findtext("pos") or "").strip(),
                          "origin": (item.findtext("origin") or "").strip(),
                          "grade": (item.findtext("word_grade") or "").strip(), "senses": senses})
    return found


def hanja(text):
    return "".join(HANJA.findall(text))


def narrow(entry, candidates, siblings):
    """(the one dictionary entry, how it was found), or (None, the ones still possible).
    siblings: other list entries with this spelling and part of speech, which are other meanings."""
    pool = [c for c in candidates if c["pos"] in POS[entry["pos"]]]
    if len(pool) == 1:
        return pool[0], "only entry"
    if not pool:
        return None, []
    if hanja(entry["note"]):
        same = [c for c in pool if hanja(c["origin"]) == hanja(entry["note"])]
        if len(same) == 1:
            return same[0], "Chinese characters"
        pool = same or pool
    beginner = [c for c in pool if c["grade"] == BEGINNER]
    if len(beginner) == 1 and not siblings:
        return beginner[0], "only beginner entry"
    return None, beginner if len(beginner) > 1 else pool


def ask_jev(entry, pool, siblings):
    """The candidate Jev is clearly surest of, or None."""
    state = {"task": TASK, "list_entry": {"word": entry["hangul"], "part_of_speech": entry["pos"],
                                          "note": entry["note"], "frequency_rank": entry["rank"]},
             "other_list_entries_with_this_spelling": [{"note": s["note"]} for s in siblings]}
    questions = {}
    for i, candidate in enumerate(pool):
        meaning = "; ".join(f"{s['english']} ({s['definition']})" for s in candidate["senses"][:3])
        questions[f"c{i}"] = {"instructions": f"The list entry is this dictionary entry: {meaning}",
                              "criteria": {"true": "The list entry means this.",
                                           "false": "The list entry is a different word with the same spelling."}}
    answers = jev.ask(state, questions, timeout=30)
    ranked = sorted(range(len(pool)), key=lambda i: -answers[f"c{i}"])
    best = answers[f"c{ranked[0]}"]
    second = answers[f"c{ranked[1]}"] if len(ranked) > 1 else 0.0
    return pool[ranked[0]] if best >= SURE and best - second >= LEAD else None


def english_of(pos, candidate):
    parts = [p.strip() for p in candidate["senses"][0]["english"].split(";") if p.strip()][:MAX_ENGLISH]
    text = ", ".join(parts)
    prefix = {"동": "to ", "형": "to be "}.get(pos, "")
    return text if not prefix or text.startswith(("to ", "be ")) else prefix + text


def build(entries, lookup, pick=None):
    """(list entries with English, left out as (entry, reason), how each meaning was found)."""
    built, left_out, how = [], [], Counter()
    for entry in entries:
        if entry["pos"] == AUXILIARY:
            left_out.append((entry, "auxiliary verb (grammar)"))
            continue
        siblings = [e for e in entries if e is not entry and e["hangul"] == entry["hangul"]
                    and e["pos"] == entry["pos"] and e["number"] != entry["number"]]
        candidate, rest = narrow(entry, lookup(entry["hangul"]), siblings)
        if candidate is None:
            if not rest:
                left_out.append((entry, "no dictionary entry"))
                continue
            candidate = pick(entry, rest, siblings) if pick else None
            if candidate is None:
                left_out.append((entry, "meaning unclear"))
                continue
            rest = "Jev"
        how[rest] += 1
        built.append({"key": entry["key"], "rank": entry["rank"], "hangul": entry["hangul"],
                      "english": english_of(entry["pos"], candidate),
                      "meanings": [s["english"] for s in candidate["senses"]], "krdict": candidate["code"]})
    return built, left_out, how


def cached_lookup(cache):
    cache.mkdir(parents=True, exist_ok=True)

    def lookup(hangul):
        path = cache / f"{hangul}.xml"
        if not path.exists():
            for attempt in range(RETRIES):
                try:
                    text = krdict.fetch("search", {"q": hangul, "num": 50})
                    parse_candidates(text, hangul)
                    break
                except (krdict.KrdictError, ET.ParseError):
                    if attempt == RETRIES - 1:
                        raise
                    time.sleep(min(60, 5 * 2 ** attempt))
            path.write_text(text, encoding="utf-8")
            time.sleep(PAUSE)
        return parse_candidates(path.read_text(encoding="utf-8"), hangul)

    return lookup


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("list", help="the NIKL text file")
    parser.add_argument("--out", default=ROOT / "wordlists" / "common.json")
    parser.add_argument("--left-out", default=ROOT / "wordlists" / "common_left_out.tsv")
    parser.add_argument("--cache", default=ROOT / "data" / "krdict_cache", help="saved dictionary replies")
    args = parser.parse_args()

    entries = read_list(args.list)
    print(f"{len(entries)} level {LEVEL} entries", flush=True)
    built, left_out, how = build(entries, cached_lookup(Path(args.cache)), ask_jev if jev.available() else None)
    Path(args.out).write_text(
        json.dumps({"attribution": ATTRIBUTION, "entries": built}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    Path(args.left_out).write_text(
        "reason\trank\tword\tpart of speech\tnote\n"
        + "".join(f"{reason}\t{e['rank']}\t{e['hangul']}{e['number']}\t{e['pos']}\t{e['note']}\n"
                  for e, reason in left_out),
        encoding="utf-8")
    print(f"Built {len(built)} entries. Meanings found by: {dict(how)}")
    print(f"Left out {len(left_out)}: {dict(Counter(reason for _, reason in left_out))}")
    print(f"Jev requests: {jev.usage['calls']}, input tokens: {jev.usage['input_tokens']}")


if __name__ == "__main__":
    main()
