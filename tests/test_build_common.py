from scripts.build_common import build, english_of, narrow, parse_candidates, read_list


def item(code, pos, english, grade="", origin="", word="눈"):
    senses = "".join(f"<sense><definition>d</definition><translation><trans_word><![CDATA[{e}]]></trans_word>"
                     "</translation></sense>" for e in english)
    return (f"<item><target_code>{code}</target_code><word>{word}</word><pos>{pos}</pos><origin>{origin}</origin>"
            f"<word_grade>{grade}</word_grade>{senses}</item>")


def candidates(*items, hangul="눈"):
    return parse_candidates(f"<channel>{''.join(items)}</channel>", hangul)


def listed(word="눈01", pos="명", note="", rank=5):
    return {"rank": rank, "key": f"{word}|{pos}", "hangul": word.rstrip("0123456789"),
            "number": word.lstrip("눈차가보"), "pos": pos, "note": note}


def test_reads_only_level_a_in_rank_order(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("순위\t단어\t품사\t풀이\t등급\n\n900\t눈04\t명\t~이 내리다\tA\n10\t가게\t명\t\tA\n5\t가격03\t명\t價格\tB\n",
                    encoding="cp949")
    entries = read_list(path)
    assert [(e["hangul"], e["number"], e["rank"], e["key"]) for e in entries] == [
        ("가게", "", 10, "가게|명"), ("눈", "04", 900, "눈04|명")]


def test_candidates_need_the_exact_spelling_and_english():
    found = candidates(item(1, "명사", ["eye"]), item(2, "명사", ["no equivalent expression"]),
                       item(3, "명사", ["snow"], word="눈사람"))
    assert [c["code"] for c in found] == ["1"]


def test_part_of_speech_decides_first():
    found = candidates(item(1, "명사", ["eye"]), item(2, "동사", ["wink"]))
    assert narrow(listed(), found, [])[0]["code"] == "1"


def test_chinese_characters_decide_between_homonyms():
    found = candidates(item(1, "명사", ["car"], "초급", "車", "차"), item(2, "명사", ["tea"], "초급", "茶", "차"), hangul="차")
    assert narrow(listed("차09", note="茶"), found, [])[0]["code"] == "2"


def test_the_beginner_entry_wins_only_when_the_list_has_one_meaning():
    found = candidates(item(1, "명사", ["eye"], "초급"), item(2, "명사", ["bud"], "고급"))
    assert narrow(listed(), found, [])[0]["code"] == "1"
    chosen, rest = narrow(listed(), found, [listed("눈04")])
    assert chosen is None and [c["code"] for c in rest] == ["1", "2"]


def test_two_beginner_entries_are_left_for_jev():
    found = candidates(item(1, "명사", ["eye"], "초급"), item(2, "명사", ["snow"], "초급"), item(3, "명사", ["bud"]))
    assert [c["code"] for c in narrow(listed(), found, [])[1]] == ["1", "2"]


def test_build_leaves_out_auxiliaries_unknown_and_unclear_words():
    found = candidates(item(1, "명사", ["eye"], "초급"), item(2, "명사", ["snow"], "초급"))
    entries = [listed(), listed("보다01", "보"), listed("없는말")]
    lookup = {"눈": found, "없는말": []}.get
    built, left_out, _ = build(entries, lookup)
    assert built == [] and [reason for _, reason in left_out] == [
        "meaning unclear", "auxiliary verb (grammar)", "no dictionary entry"]
    built, _, how = build(entries[:1], lookup, pick=lambda entry, rest, siblings: rest[1])
    assert built[0]["english"] == "snow" and how == {"Jev": 1}


def test_english_follows_the_course_style():
    candidate = {"senses": [{"english": "go; travel; head; leave", "definition": ""}]}
    assert english_of("동", candidate) == "to go, travel, head"
    assert english_of("형", {"senses": [{"english": "big", "definition": ""}]}) == "to be big"
    assert english_of("명", {"senses": [{"english": "eye", "definition": ""}]}) == "eye"
