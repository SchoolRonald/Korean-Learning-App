# Word lists

## nikl_learner_words.txt

한국어 학습용 어휘 목록, published by the National Institute of the Korean Language (국립국어연구원), May 2003. It is the original text file, unchanged, in the CP949 encoding. Columns: frequency rank, word, part of speech, note, level.

License: 공공누리 (Korea Open Government License) type 1. You may use it when you name the source.

Source: https://www.korean.go.kr/front_eng/down/down_02V.do?etc_seq=70 (downloaded 2026-11-29).

## evita_splits.json

For each Anki card that mixes several words, which of its parts belong to which NIKL word. It holds NIKL word keys and part positions only, with no text from the deck. Made by hand on 2026-11-29 from the NIKL notes and Chinese characters, and not checked by a native speaker.

The deck "Korean Vocabulary by Evita" (https://ankiweb.net/shared/info/4066961604) states no reuse terms, so nothing built from its English is committed (see DECISIONS.md D-015).

## common.json and common_left_out.tsv (not built yet)

`scripts/build_common.py` makes them from the level A rows of the NIKL list. The English comes from the NIKL Basic Korean Dictionary (한국어기초사전, https://krdict.korean.go.kr), licensed CC BY-SA 2.0 KR (https://creativecommons.org/licenses/by-sa/2.0/kr/). So `common.json` will be shared under CC BY-SA 2.0 KR too, with only some fields kept and the English shortened.

The HowToStudyKorean course lists are not here. They are copyrighted (see DECISIONS.md D-002).
