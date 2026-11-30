"""Builds a local common word file from the NIKL list and the English of an Anki deck you downloaded.

    python -I scripts/build_common_from_deck.py ~/Downloads/Korean_Vocabulary_by_Evita.apkg

The deck states no reuse terms, so its English stays on this computer: the output goes to data/,
which git ignores. No network or AI calls.
"""
import argparse
import html
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.common_words import LOCAL_JSON  # noqa: E402
from scripts.build_common import AUXILIARY, ENCODING, read_list  # noqa: E402

NIKL_LIST = ROOT / "wordlists" / "nikl_learner_words.txt"
SPLITS = ROOT / "wordlists" / "evita_splits.json"
DATABASES = ("collection.anki21", "collection.anki2")
MAX_DATABASE = 200_000_000
ATTRIBUTION = {
    "words": "한국어 학습용 어휘 목록 (국립국어연구원, 2003), level A. 공공누리 제1유형.",
    "meanings": "Korean Vocabulary by Evita (an Anki shared deck), used only on this computer. Not checked.",
}


def plain(text):
    return " ".join(re.sub(r"<[^>]+>|\[sound:[^\]]*\]", " ", html.unescape(text)).split())


def read_deck(path):
    """{Korean: (English, Hanja)} from the deck's Korean, English and Hanja fields."""
    with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory() as folder:
        name = next((n for n in DATABASES if n in archive.namelist()), None)
        if name is None or archive.getinfo(name).file_size > MAX_DATABASE:
            raise ValueError("This is not a deck this script can read. Export it with older Anki support.")
        database = Path(folder) / "collection.db"
        with archive.open(name) as source, open(database, "wb") as target:
            shutil.copyfileobj(source, target)
        conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        try:
            models = json.loads(conn.execute("SELECT models FROM col").fetchone()[0])
            columns = {}
            for model_id, model in models.items():
                names = [f["name"] for f in model["flds"]]
                if "Korean" in names and "English" in names:
                    columns[int(model_id)] = (names.index("Korean"), names.index("English"),
                                              names.index("Hanja") if "Hanja" in names else None)
            cards = {}
            for model_id, fields in conn.execute("SELECT mid, flds FROM notes ORDER BY id"):
                if model_id not in columns:
                    continue
                values = fields.split("\x1f")
                korean, english, hanja = (plain(values[i]) if i is not None else "" for i in columns[model_id])
                korean = unicodedata.normalize("NFC", korean)
                if korean and english:
                    cards.setdefault(korean, (english, hanja))
        finally:
            conn.close()
    if not cards:
        raise ValueError("The deck has no cards with Korean and English fields.")
    return cards


def parts_of(english):
    return [p.strip() for p in english.split(";") if p.strip()]


def homonym_numbers(path):
    """{spelling: the different word numbers it has on any level of the whole list}."""
    numbers = defaultdict(set)
    for line in Path(path).read_text(encoding=ENCODING).splitlines():
        cells = [c.strip() for c in line.split("\t")]
        if len(cells) == 5:
            hangul, number = re.fullmatch(r"(.*?)(\d*)", cells[1]).groups()
            numbers[hangul].add(number)
    return numbers


def may_mix_words(parts, hanja, listed_numbers, all_numbers):
    """True when one card might be several different words: the beginner list has several, or the card
    has several parts and the whole list knows several words with the spelling."""
    return len(listed_numbers) > 1 or (len(parts) > 1 and len(all_numbers) > 1) or "," in hanja


def tidy(text):
    return re.sub(r"\(\s*(.*?)\s*\)", r"(\1)", text)


def build(entries, cards, numbers, splits):
    """(list entries with the deck's English, left out as (entry, reason)). A card that might mix
    words is used only through the split table, so two words never share one record."""
    listed = defaultdict(set)
    for entry in entries:
        if entry["pos"] != AUXILIARY:
            listed[entry["hangul"]].add(entry["number"])
    built, left_out = [], []
    for entry in entries:
        hangul = entry["hangul"]
        if entry["pos"] == AUXILIARY:
            left_out.append((entry, "auxiliary verb (grammar)"))
            continue
        if hangul not in cards:
            left_out.append((entry, "not in the deck"))
            continue
        english, hanja = cards[hangul]
        parts = parts_of(english)
        split = splits.get(hangul)
        if split or may_mix_words(parts, hanja, listed[hangul], numbers.get(hangul, set())):
            if not split or split["parts"] != len(parts):
                left_out.append((entry, "card may mix different words"))
                continue
            positions = split["words"].get(entry["key"])
            if not positions:
                left_out.append((entry, "this meaning is not on the card"))
                continue
            parts = [parts[i] for i in positions]
        built.append({"key": entry["key"], "rank": entry["rank"], "hangul": hangul,
                      "english": tidy(", ".join(parts)),
                      "meanings": [tidy(m.strip()) for p in parts for m in p.split(",") if m.strip()]})
    return built, left_out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("deck", help="the downloaded .apkg file")
    parser.add_argument("--out", default=LOCAL_JSON)
    args = parser.parse_args()
    try:
        cards = read_deck(args.deck)
    except (OSError, ValueError, zipfile.BadZipFile, sqlite3.Error) as e:
        raise SystemExit(f"Error: {e}")
    built, left_out = build(read_list(NIKL_LIST), cards, homonym_numbers(NIKL_LIST),
                            json.loads(SPLITS.read_text(encoding="utf-8")))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"attribution": ATTRIBUTION, "entries": built}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    out.with_name("common_local_left_out.tsv").write_text(
        "reason\tword\tpart of speech\tnote\n"
        + "".join(f"{reason}\t{e['hangul']}{e['number']}\t{e['pos']}\t{e['note']}\n" for e, reason in left_out),
        encoding="utf-8")
    print(f"Built {len(built)} entries in {out}")
    print(f"Left out {len(left_out)}: {dict(Counter(reason for _, reason in left_out))}")
    print("Next: python -m app.common_words")


if __name__ == "__main__":
    main()
