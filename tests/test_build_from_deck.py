import json
import sqlite3
import zipfile

import pytest

from scripts.build_common_from_deck import SPLITS, build, read_deck


def make_deck(tmp_path, notes, database_name="collection.anki2"):
    database = tmp_path / "source.db"
    conn = sqlite3.connect(database)
    conn.execute("CREATE TABLE col (models TEXT)")
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, mid INTEGER, flds TEXT)")
    model = {"flds": [{"name": n} for n in ("Korean", "English", "Hanja", "Audio")]}
    conn.execute("INSERT INTO col VALUES (?)", (json.dumps({"7": model}),))
    conn.executemany("INSERT INTO notes (mid, flds) VALUES (7, ?)", [("\x1f".join(n),) for n in notes])
    conn.commit()
    conn.close()
    deck = tmp_path / "deck.apkg"
    with zipfile.ZipFile(deck, "w") as archive:
        archive.write(database, database_name)
    return deck


def test_reads_the_fields_as_plain_text(tmp_path):
    deck = make_deck(tmp_path, [["있다", "to exist;<div>to have</div>", "", "[sound:a.mp3]"],
                                ["선생", "teacher&nbsp;(formal)", "先生", ""], ["빈", "", "", ""]])
    assert read_deck(deck) == {"있다": ("to exist; to have", ""), "선생": ("teacher (formal)", "先生")}


def test_an_unknown_deck_format_is_refused(tmp_path):
    with pytest.raises(ValueError, match="not a deck"):
        read_deck(make_deck(tmp_path, [["물", "water", "", ""]], database_name="other.db"))


def listed(word, pos="명", rank=1):
    hangul = word.rstrip("0123456789")
    return {"rank": rank, "key": f"{word}|{pos}", "hangul": hangul, "number": word[len(hangul):], "pos": pos, "note": ""}


NUMBERS = {"눈": {"01", "04"}, "말": {"01", "05"}, "집": {""}}


def test_a_plain_card_gives_its_english():
    built, left_out = build([listed("집")], {"집": ("house, home; family", "")}, NUMBERS, {})
    assert built[0]["english"] == "house, home, family" and built[0]["meanings"] == ["house", "home", "family"]
    assert left_out == []


def test_a_split_card_gives_each_word_its_own_part():
    splits = {"눈": {"parts": 2, "words": {"눈01|명": [0], "눈04|명": [1]}}}
    built, _ = build([listed("눈01"), listed("눈04")], {"눈": ("eye; snow", "")}, NUMBERS, splits)
    assert [(b["key"], b["english"]) for b in built] == [("눈01|명", "eye"), ("눈04|명", "snow")]


@pytest.mark.parametrize("entries, card, splits", [
    ([listed("눈01"), listed("눈04")], {"눈": ("eye; snow", "")}, {}),
    ([listed("눈01"), listed("눈04")], {"눈": ("eye", "")}, {}),
    ([listed("말01")], {"말": ("words; horse", "")}, {}),
    ([listed("말01")], {"말": ("words; horse; end", "")}, {"말": {"parts": 2, "words": {"말01|명": [0]}}}),
])
def test_a_card_that_may_mix_words_is_never_used_whole(entries, card, splits):
    built, left_out = build(entries, card, NUMBERS, splits)
    assert built == [] and {reason for _, reason in left_out} == {"card may mix different words"}


def test_missing_words_meanings_and_auxiliaries_are_left_out_with_a_reason():
    splits = {"눈": {"parts": 1, "words": {"눈01|명": [0]}}}
    entries = [listed("눈01"), listed("눈04"), listed("없다"), listed("보다01", "보")]
    built, left_out = build(entries, {"눈": ("eye", "")}, NUMBERS, splits)
    assert [b["key"] for b in built] == ["눈01|명"]
    assert [r for _, r in left_out] == ["this meaning is not on the card", "not in the deck", "auxiliary verb (grammar)"]


def test_the_split_table_holds_keys_and_positions_only():
    for spelling, split in json.loads(SPLITS.read_text(encoding="utf-8")).items():
        for key, positions in split["words"].items():
            assert key.startswith(spelling) and positions and all(0 <= i < split["parts"] for i in positions)
