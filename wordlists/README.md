# Word lists

## nikl_learner_words.txt

한국어 학습용 어휘 목록, published by the National Institute of the Korean Language (국립국어연구원), May 2003. It is the original text file, unchanged, in the CP949 encoding. Columns: frequency rank, word, part of speech, note, level.

License: 공공누리 (Korea Open Government License) type 1. You may use it when you name the source.

Source: https://www.korean.go.kr/front_eng/down/down_02V.do?etc_seq=70 (downloaded 2026-11-29).

## common.json and common_left_out.tsv

Made by `scripts/build_common.py` from the level A rows of the list above. `common_left_out.tsv` names each entry that is not in `common.json`, with the reason.

The English meanings come from the NIKL Basic Korean Dictionary (한국어기초사전, https://krdict.korean.go.kr), licensed CC BY-SA 2.0 KR (https://creativecommons.org/licenses/by-sa/2.0/kr/). So `common.json` is shared under CC BY-SA 2.0 KR too. It was changed from the dictionary: only some fields are kept, and the English is shortened and written in the course style.

The HowToStudyKorean course lists are not here. They are copyrighted (see DECISIONS.md D-002).
