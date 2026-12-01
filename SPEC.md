# Spec: Gongbu, an adaptive Korean learning tool

## Overview

Gongbu teaches Korean vocabulary and grammar, following the lesson order of howtostudykorean.com (HTSK). A learner first learns to read and type Hangul. Then the learner learns words and grammar points a few at a time, drills them, practices them in AI-generated sentences, and tracks progress. The app adapts in two ways:

1. It scores how well each word and grammar point is remembered (its **confidence**) and drills the weakest first.
2. It explains grammar in the way that works for the learner, and it learns that way from what the learner asks for.

The menu on every page has five sections: **Home**, **Learn**, **Practice**, **Progress** and **Settings**. Learn pages teach. Practice pages test. Learn and Practice show a second menu row with their own pages (see DECISIONS.md D-013).

| Section | Page | URL | Purpose |
|---|---|---|---|
| Home | Home | `/` | At-a-glance progress, study habit, daily goal, what to do next, common mistakes |
| Learn | Learn | `/learn` | Choose what to learn |
| | Hangul basics | `/learn/basics` | Read and type Hangul: alphabet, keyboard, letter quiz |
| | Words | `/learn/words` | Introduce new words, 5 at a time |
| | Grammar | `/learn/grammar` | Pick a grammar point, read its lesson step by step, then try it |
| | Ask AI | `/learn/ask` | Ask your own questions about Korean |
| Practice | Practice | `/practice` | Choose what to practice |
| | Words | `/practice/words` | Spelling drill on learned words |
| | Sentences | `/practice/sentences` | Translate AI-generated sentences built from learned words and grammar |
| | Grammar review | `/practice/grammar` | Questions on learned grammar points, weakest first |
| Progress | Progress | `/progress` | Detailed lists of learned words and grammar |
| Settings | Settings | `/settings` | Romanization, the Debug checkbox, and how the learner likes things explained |

The Learn and Practice pages show one card for each of their pages, with a title and one sentence of help. The menu comes from one list in `static/common.js`.

The old URLs redirect to the new ones and keep the query: `/basics`, `/grammar`, `/words`, `/sentences`, `/dashboard` (to `/`) and `/stats`.

In this spec, "Learn Words" and "Learn Grammar" mean Learn > Words and Learn > Grammar. "Words" and "Sentences" mean the Practice pages.

Stack: Python, FastAPI, SQLite (no ORM), one static HTML/JS file per page (no build step), the Anthropic API (Haiku and Sonnet, see Shared parts: AI usage), TypeSafe Jev for fast grading of free answers, and the NIKL Basic Korean Dictionary API (krdict) as the grammar source.

Project-wide decisions, and the reasons for them, are in [DECISIONS.md](DECISIONS.md).

## Shared parts

### Word data

- Word lists are purchased CSVs from howtostudykorean.com, copyrighted, so they live in `data/` (gitignored) and each user downloads their own.
- `python -m app.loader <csv>` loads a list into the `words` table (`hangul`, `english`, `lesson`). The "Simple List" files have no header row: Korean, English, and a lesson tag like `Unit1_Lesson25`. The lesson is the last number in the tag, since lessons are numbered across units. Columns can be given by number (no header) or by name (header row). Reloading a file inserts nothing new.
- Some Korean cells hold notes. Every page accepts each listed form: `아기 / 애기` (either), `1월 (일월)` (numeral or spelled out), `평생 (동안)` (optional extra word), `옛 _____` (blank), `어때?` (punctuation ignored).

### Picking new words

There is no lesson limit setting. A learner picks **new** words in two ways on Learn Words. A learned word counts everywhere, and every Practice page uses everything that was learned (see DECISIONS.md D-014).

1. **Course**: the HowToStudyKorean lessons in order.
2. **Topic**: words about a topic the learner types.

Some code must limit words the learner has **not** learned, such as the spare verbs in conjugation drills. It uses the **course position**: the highest course lesson with a learned word or grammar point, at least 1.

### Topics

- The learner types a topic in their own words ("food", "days of the week"). It works over the whole word list.
- Every topic box shows the **earlier topics** that found words as buttons, newest first. Choosing one applies it. It costs nothing unless words were added since. `GET /api/topics` lists them.
- **Jev** answers one yes/no question for each word ("this word belongs to the topic"), in requests of 200 words. A word is in the topic at 0.7 or more. The best matches come first.
- Scores are saved in `topic_scores`, so a topic is scored once. Words added later are scored when the topic is next used.
- When Jev has no key or fails, one Haiku call picks the words instead. It copies the chosen lines (`커피 = coffee`) and the server matches them by text. (Numeric ids were tried first and the AI often wrote the wrong ones.) When both fail, nothing is saved.
- Jev calls are outside the 500 call cap, so each server run allows 20 new topics through Jev (`GONGBU_TOPIC_CAP`).
- In a test on 2026-11-29 over 1,030 words and 5 topics, Jev took about 1.3 seconds and $0.0039 a topic. Haiku took 3.5 to 9.6 seconds. At 0.7, Jev kept 199 of Haiku's 204 words and added clear ones that Haiku missed. `python -m scripts.compare_topics --db gongbu.db` repeats the test. It makes paid calls.
- Words, Sentences and Progress have an optional topic box that narrows them to learned topic words. It is remembered per browser. The page says "picked by AI, not validated" and has a Clear button. A topic does not filter grammar points.

### Learned words

A word becomes **learned** by finishing it in Learn Words or by "I already know this word". Words, Sentences and Progress use learned words only. Learned words are stored in the `learned` table.

### Confidence and word selection

Confidence estimates the chance (0 to 100%) that the learner can spell a word right now:

- confidence = accuracy × time decay × answer decay
- **Accuracy** = (correct + 1) / (attempts + 2) over the last 10 answers, so one lucky answer is not certainty (1/1 is 67%, 10/10 is 92%) and old mistakes stop counting.
- Both decays count from the **last correct answer**. Time decay halves every half-life in days. Answer decay halves every half-life × 10 answers since then (Words-drill answers to any word, including misses of this one, and Sentence answers), so forgetting also shows within one session.
- The half-life is 1 after a miss and doubles with each correct answer in a row, up to 64 (64 days, 640 answers).
- A word never answered correctly is 0%. A wrong answer can never raise confidence and a right answer can never lower it.
- Words-drill answers count. Sentence answers also count, with one verdict for each word (see Sentences). Learn Words results do not count.
- Answer decay counts Words-drill answers and Sentence answers. One Sentence answer counts as one answer, not one per word.

Grammar points have their own confidence with the same formula. See Learn Grammar.

**Pick credit.** A right multiple-choice pick (see Words) raises confidence by much less than typing, because it shows recognition, not spelling. confidence = typed + max(0.7 − typed, 0) × credit, where typed is the formula above.

- credit = (1 − 0.5^picks) × fade. **Picks** counts the right picks since the word's last miss, typed or picked. A miss sets it to 0.
- **Fade** halves in 1 day or 10 typed answers, counted from the last right answer of either kind. It does not grow with a streak.
- For a new word, one right pick gives 35%, two give 52%. Typing it right once gives 67%. Picks alone never pass 70%.
- A pick does not count as a typed answer: it changes no accuracy, streak or fail rate, and it does not decay other words. It counts toward the daily goal and activity.

The Words drill picks the next word at random from the 5 least confident learned words (never the word just answered, unless it is the only one). Unpracticed words are 0%, so newly learned words come up first.

**Weak lists.** Progress and Home list a word or grammar point only when it was missed in its last 5 answers. The most misses come first, then the lowest confidence. Five right answers in a row clear it.

### Corrections

- **I was right** shows under an answer graded wrong or "almost" in Meanings, Sentences and grammar practice. It counts the answer as right. For a sentence, every word and grammar verdict of that answer turns right. In a lesson's practice, it also takes back the repeat that the miss added.
- **Report** shows in Sentences and grammar practice, and asks to confirm. The sentence or item is never served again. A reported conjugation drill (verb and ending) is not made again. The grades it gave are removed.
- Before each change, the original rows are saved in the `corrections` table. They show how often the AI was wrong.
- Confirmations show in the page, in place of the button. The app does not use browser dialogs.
- API: `POST /api/sentence/accept`, `/api/grammar/accept` and `/api/recall/accept` take `{attempt_id}`. `POST /api/sentence/report {sentence_id}` and `/api/grammar/report {item_id}`.

### AI usage

- `claude-sonnet-5-5` (medium effort) does the work that teaches or decides what is correct: grammar lessons, other explanations, answers to free questions, writing practice items, and the second call that checks each item set.
- `claude-haiku-5-5` does the rest: sentence generation (low effort), topics and the curriculum build (medium), learner notes, "Why is this wrong?" explanations, and grading when Jev cannot be reached.
- Every call asks for JSON with a fixed schema. Malformed output, refusals and API errors become a friendly message, never a crash. An account out of credit says so ("The Anthropic account is out of credit").
- At most 500 AI calls per server run (`GONGBU_LLM_CAP`). Restart the server to reset. Each call's duration and tokens are logged to the console and `llm_usage.log`.
- **Jev** (TypeSafe, `jev-1.14.0`, key `JEV_API_KEY`) grades free answers that do not match exactly, in Sentences and grammar practice. It answers yes/no questions with probabilities in a fraction of a second: "same meaning as the English", "spelled and conjugated exactly right" and, in grammar practice, "uses the point". An answer is correct only when every probability is at least 0.7, so a typo is always wrong. Jev gives no reason, so a wrong answer has a **Why is this wrong?** button that asks Haiku to explain. The explanation never changes the recorded grade. If Haiku thinks the answer was right after all, the page says so. When Jev fails, Haiku grades as before. Jev calls are not counted in the 500 cap, and are logged the same way.
- Keys come from `.env` (a real environment variable wins): `ANTHROPIC_API_KEY` (required for AI), `JEV_API_KEY` (optional: without it, Haiku grades), and `KRDICT_API_KEY` (for the curriculum build and verb classes).
- Tests never reach a real API: `tests/conftest.py` gives the AI module a client with no key and hides `JEV_API_KEY` and `KRDICT_API_KEY`. Tests that need AI output use fakes.

### AI call counter

When Debug is allowed (see Settings), every page has the **Debug** checkbox in its menu. With Debug on, every page shows a small, muted counter in the bottom-left corner: "AI calls: N / 500 · Jev: M". N is the number of AI calls in this server run. It updates after each action that can make an AI call. M is the number of Jev calls. API: `GET /api/usage` returns `{calls, cap, jev_calls}`.

### Page updates

Every response sends `Cache-Control: no-cache`, so the browser checks with the server before it reuses a saved page or script. Without it, a browser kept an old `common.js` after an update, and the new Learn Grammar page broke.

### Debug panel (Words and Sentences)

For demos: a **Debug** checkbox in the menu (remembered per browser, off by default) shows every learned word, least confident first, with confidence, accuracy, time decay, answers since last right (and that decay), streak and half-life. After each answer the word just answered is bold with its before and after confidence; other words' small decay is light red. Highlighted rows are where the next pick comes from: on Words, the next-word pool; on Sentences, the weak words the next sentence's focus words are drawn from. API: `GET /api/debug?lesson&topic&exclude`.

### Typing Korean

Every Korean answer box handles the Korean input method: pressing Enter while the last syllable is still being composed waits for it to finish, so the whole answer is submitted.

## Hangul basics (`/learn/basics`)

### Goal

The other pages assume you can already read Hangul and type it on a Korean keyboard. This page teaches both, for a complete beginner: the Korean alphabet, the Korean 2-set (두벌식) keyboard layout, how to turn Korean typing on, and a short letter quiz. It does not use the scope selector.

### What the page shows

1. **Turn on Korean typing**
   - Windows: Settings → Time & language → Language & region → Add a language → Korean. Switch keyboards with Win+Space.
   - Mac: System Settings → Keyboard → Input Sources → Edit → + → Korean → 2-Set Korean. Switch with Ctrl+Space.
   - How syllables are built: letters stack into blocks. ㅎ + ㅏ + ㄴ = 한, typed as G K S.
2. **Alphabet chart**: 40 letters in 4 groups:
   - 14 basic consonants
   - 5 double consonants
   - 10 basic vowels
   - 11 combined vowels

   Each card shows the letter, its romanization, its name, and an example word with its English meaning. Clicking a card lights up the key(s) that type it on the keyboard below. A letter that takes two key presses (for example ㅘ = H then K) shows the steps numbered 1 and 2.
3. **Keyboard**: a drawn QWERTY keyboard with each key's Korean letter, its Shift letter (ㅃ ㅉ ㄸ ㄲ ㅆ ㅒ ㅖ), and the English key letter.
   - All keys are the same width. Rows are staggered like a real keyboard: the A row starts a quarter key right of Q, the Z row (after a Shift key) three quarters, so the top row, ending in ㅔ, reaches furthest right.
   - While Shift is held anywhere on the page, keys with a Shift letter show it large (ㅐ → ㅒ, ㅔ → ㅖ, ㄱ → ㄲ ...) with the plain letter in the corner, and the Shift key is highlighted. It switches back when Shift is released or the window loses focus.
4. **Practice box**: as you type in it, each key you press lights up on the keyboard.
   - With the Korean keyboard on, browsers report key presses as "Process", so the keys are worked out from the typed text: the most recent letter of the last character (한 → ㄴ, 하 → ㅏ, 닭 → ㄱ, 와 → ㅗ then ㅏ numbered).
   - With English typing, keys light up by the physical key, and the page tells you to switch to the Korean keyboard.
5. **Letter quiz**: 10 random letters, in one of two modes:
   - **See letter, type it**: the page shows ㄱ, you type ㄱ.
   - **See sound, type the letter**: the page shows "g/k", you type ㄱ.

   - You answer each question with Enter. The page then shows ✓ or ✗ right away. A ✗ says the correct letter, its sound and its key(s), and lights up those keys. Enter again (or Next) goes to the next question.
   - A vowel typed with the silent ㅇ in front (아 for ㅏ) counts as correct. The page also adds a note that 아 is ㅏ with the silent ㅇ, so both count, and that the letter on its own is ㅏ.
   - An answer in English letters does not count. The page shows the "switch to Korean" hint instead and lets you try again.
   - After the 10th question the page shows your score and a review in two lists: "✗ To review" (shown first) and "✓ Correct". Each row shows what was asked, your answer, the correct letter and its key(s). Clicking a row lights up its keys on the keyboard.
   - "Try again" starts a new quiz.

### Letter data

All letter and keyboard data is in `static/hangul.json`, so it lives in one place and the tests can check it.

- `letters`: groups, each `{name, letters: [...]}`. Each letter is `{char, name, roman, example: {word, english}, keys}`.
  - `name` is the Korean name plus its romanization, e.g. `기역 (giyeok)`.
  - `roman` is unique across all 40 letters, so the sound quiz has one right answer. The strong (aspirated) consonants are marked, e.g. ㅋ is `k (strong)`, while ㄱ is `g/k`.
  - `keys` is the key presses that type the letter, using browser key codes: `["KeyR"]` for ㄱ, `["Shift+KeyR"]` for ㄲ, `["KeyH", "KeyK"]` for ㅘ.
- `keyboard`: 3 rows of keys, each `{code, latin, char, shift}` (`shift` is null when Shift gives no new letter).

### Out of scope

- No database tables and no server API: the page is static and runs in the browser.
- Quiz results are not saved and do not appear on Progress.
- No AI calls.
- Example words are a fixed list, not taken from the loaded vocab.

### Acceptance criteria

- `/learn/basics` loads, and the Learn menu links to it first.
- Clicking ㄱ lights up R. Clicking ㅘ lights up H (1) and K (2). Clicking ㄲ lights up R and Shift.
- With the Korean keyboard on, typing in the practice box lights up each key pressed (typing 한국 lights ㅎ, ㅏ, ㄴ, ㄱ, ㅜ, ㄱ in turn).
- All keys are the same width, and the top row ends further right than the other two.
- Holding Shift shows ㅃ ㅉ ㄸ ㄲ ㅆ ㅒ ㅖ on their keys; releasing it shows the plain letters again.
- Both quiz modes run 10 questions. Each answer shows ✓ or ✗ before moving on, and the quiz ends with the ✗/✓ review lists.
- Answering 아 for ㅏ shows ✓ plus the silent-ㅇ note.
- Typing English letters in the quiz or practice box shows the switch hint.
- `pytest` passes, including tests that check `hangul.json`: 40 unique letters (14/5/10/11), every field present, every key exists on the keyboard, single-key letters match their key, and romanizations are unique.

## Learn Words (`/learn/words`)

### Goal

Introduce new words before they are drilled, so practice only ever uses words the learner has seen.

### Choosing words

The page has two tabs.

1. **Course** (the default): a **Continue** card, then every lesson with a progress bar. Continue goes to the lesson of the latest learned course word. When that lesson is complete, it goes to the first unfinished lesson. Any lesson can be started.
2. **Topic**: a topic box, then every matching word with ✓ when learned and its course lesson. **Learn 5 new words** starts a batch.

A lesson and a topic have their own address, so a reload keeps the place. A batch shows a link back.

### What the page shows

- A batch: the next 5 unlearned words of the chosen lesson (list order) or topic (best match first).
- Each batch runs step by step across all 5 words, which spaces out the repetition:
  1. **Type it over** (3 times per word): the word is shown large with its meaning, and the answer box shows it in gray; the learner types over the gray text, monkeytype-style. Typed syllables turn green or red; the syllable still being composed by the input method stays uncolored. A repetition finishes on a match (spacing ignored). All three tries are on screen: a finished one stays as a green row with ✓ above the box, and the ones still to come are empty rows below. A line says how many are done. After the third, the three green rows stay for a moment before the next word. Enter on a wrong try (or a space after a full-length one) shakes the box and names the first wrong, missing or extra syllable. The text stays, to be fixed.
  2. **Pick the meaning**: the word is shown with up to four meanings.
  3. **Pick the Korean**: a meaning is shown with up to four words.
  4. **Korean to English**: the word is shown; the learner types its meaning.
  5. **Fill the blank** (words of 2 or more syllables): the word is shown with one random syllable missing (`한_`), in gray in the answer box; the learner types the whole word over it (or just the missing syllable). Not colored while typing, so the blank is not given away.
- In the two picking steps, the learner clicks a choice or presses its number. The words come in a new random order. The wrong choices are the other words of the batch, topped up from the same lesson and then other lessons when the batch is too small. No choice shares a meaning or a spelling with another. The page marks the right choice and shows the word with its meaning. With romanization on, the word in the first step and each Korean choice in the second show it.
- A miss in steps 2 to 5 shows the answer and puts the word back at the end of that step. No penalty.
- **I already know this word** (any step): after a confirmation, marks the word learned and drops it from the rest of the batch. If the whole batch is skipped, the next batch loads. Each skipped word has an Undo button.
- The batch in progress is saved in the browser. A reload continues at the same step, as long as its words are still the next new ones.
- At the end: "Learned: ...", "Already knew: ...", "Learn 5 more", a link back and a link to practice. When the lesson or topic is done, the page says so.

### Rules

- The English check is lenient: case, a/an/the, punctuation and apostrophe style are ignored; a meaning is accepted without a leading "to " or "to be " ("big" for "to be big"); bracketed notes may be left out or written out ("that" or "that thing" for "that (thing)"); several meanings may be listed if each is right ("I, me"); one small typo is allowed in words of 4+ letters: two letters swapped, one missing or extra, a neighboring key, or one vowel for another. Each word's first letter must be right, and a meaning of another listed word is never a typo.
- Learn Words results do not change confidence. A newly learned word starts at 0%, so the Words drill brings it up first.

### API

`GET /api/learn/map` (the course lessons with progress), `GET /api/learn/topic?topic` (a topic's words), `GET /api/learn/batch` with one of `lesson` or `topic`, `POST /api/learn/check {word_id, step: english|cloze, answer, index}`, `POST /api/learn/done {word_id}`, `POST /api/learn/undo {word_id}` (unlearns; the answers are kept).

### Acceptance criteria

- With nothing learned, Words says to learn some first; after finishing a batch, those words appear in Words.
- Every one of the 1030 Unit 1 entries accepts its own English text, and its bracketed notes written out; a wrong answer ("dog") is rejected.
- "I already know this word" marks the word learned only after the confirmation.
- Finishing a batch sends its "done" requests at once without server errors.

## Learn Grammar (`/learn/grammar`)

### Goal

Grammar is the hardest part of Korean for an English speaker. Textbooks explain each point one way only. If that way does not work for the learner, the learner has no other path. Many apps give no explanation at all: they show a sentence and its translation and expect the learner to find the rule.

This page teaches each grammar point with an explanation that adapts to the learner, many examples, and practice that shows how the point is used and where its nuance is.

### Grammar data

The grammar data has three layers. Each layer is saved, so the app does not generate the same content again.

1. **Curriculum** (`grammar/curriculum.json`, committed):
   - The grammar point names and their lesson numbers come from the public HTSK lesson list (https://www.howtostudykorean.com/other-stuff/lesson-list/). Point names and order are facts. The app copies no HTSK lesson text.
   - The first curriculum covers only the lessons in the loaded word CSVs. Today that is Unit 1, Lessons 1 to 25.
   - The lesson topics are typed into `grammar/htsk_lessons.json` (committed), one entry per lesson.
   - Some lessons hold several points (Lesson 12: 들, 만, 에서, 부터, 까지, (으)로). For each lesson, the build makes two AI calls:
     1. **Split**: the lesson becomes points. For each point the AI also names the exact krdict headwords to look up, with their part of speech (`은` particle, `-아요` ending, `-고 싶다` pattern).
     2. **Summarize**: the AI gets each point's candidate krdict entries. It keeps only the entries that really are the point (the same spelling can be a different word: 이 is "this" and also "two"), and writes the summary from them. If the call leaves out a point, it is asked again once for the missing points.
   - Each point has: `id` (a slug, for example `particle-eseo`), `lesson`, `title`, `pattern` (for example `N + 에서`), `kind` (`particle`, `ending`, `conjugation`, `expression` or `usage`), `summary` (the core rule in one or two sentences), `related` (ids of similar points to compare), `lookups` (the krdict headwords searched, so `--refresh` can redo sources and summaries without a new split), and `sources`.
   - Some lessons are about usage more than grammar (Lesson 10: numbers and counters, Lesson 21: question words). They become points of kind `usage`.
2. **Sources** (`grammar/sources.json`, committed):
   - For each point, the build saves the chosen entries from the NIKL Basic Korean Dictionary (krdict): definitions, English translations, usage notes, up to 3 Korean examples per sense, and the entry URL. The file also holds the attribution and license.
   - krdict content is CC BY-SA 2.0 KR. Every page that shows krdict content shows "Source: NIKL Basic Korean Dictionary (CC BY-SA 2.0 KR)" with a link to the entry.
   - A point with no krdict entry (for example "word order") is marked `sources: []`. Its AI content is then grounded only on the curriculum summary, and the page says so.
3. **Generated content** (database, created on first use):
   - Explanations, examples and practice items. See below.

Build command: `python -m app.curriculum --lessons 1-25`. It needs `ANTHROPIC_API_KEY` and `KRDICT_API_KEY` (both in `.env`). It is run once by the developer, and the two JSON files are committed. Running it again keeps existing points and adds only missing lessons.

The krdict API: `https://krdict.korean.go.kr/api/search` and `/api/view`, XML responses, 50,000 calls per day, key from https://krdict.korean.go.kr/eng/openApi/openApiRegister. The app calls krdict only from build steps and the verb-class lookup, never on each page load. Verb-class lookups time out after 5 seconds, and after a failure the app stops asking krdict for 10 minutes, so practice never waits on it.

### Learned points

- A point becomes **learned** when the learner finishes its practice or confirms "I already know this". **Unlearn** on the point's page removes it after a confirmation (`POST /api/grammar/unlearn {point}`), and keeps its answers. Learned points are stored in the `grammar_learned` table.
- New points come in curriculum order (lesson, then position in the lesson).

### The lesson

Each point has one main lesson. It is written once (Sonnet), saved, and free to show again. The lesson has these parts, in this order:

1. **Intro**: why the point matters to the learner, in one or two short paragraphs.
2. **Sections**: three to five, numbered. Each has a heading, a body, and optionally:
   - a **table** of forms (after a vowel, after a consonant, irregular cases), each with an example,
   - **examples**: 10 asked for in the whole lesson (a lesson with fewer than 6 usable ones is refused), simple to harder, covering every form. Each has the Korean with the grammar part highlighted (only the grammar part, such as 는 in 저는), the English, a breakdown into labeled parts (저 "I" + 는 "topic particle"), and a short note,
   - **quizzes**: one or two multiple-choice questions after the teaching they test. A click shows right or wrong at once, with a one-sentence reason for every choice, and the learner can try again. The lesson has at least two quizzes, one in a middle section and one in the last section,
   - **nuances**: one to four fine points, shown last in the section as "Nuance 1:", "Nuance 2:" and so on. The model writes the text and the page adds the label.
3. **Worked example**: one problem solved in steps.
4. **Common mix-ups**: two or three, each with the wrong sentence, the right one, and why.
5. **Summary**: three to five bullets.
6. The source line (see Grammar data) and "AI-written, not validated by a native speaker".

The server keeps a quiz only when it has 2 to 4 different choices and exactly one correct choice, and the correct choice passes the fixed spelling rules. It shuffles the choices once, so the right answer is not always first. A section with no heading or body is dropped. Lessons saved before sections existed (rule, table, examples, one nuance) are shown as plain sections and are not regenerated, so they have no quizzes and no summary.

When an ending merges with the stem (오 + 아요 → 와요), its own text is not in the sentence. For points other than particles, the page then highlights the merged syllables (와요), found from the example's parts. This also works for saved lessons.

Examples use learned words where possible. They may use at most 2 unlearned words. Unlearned words and names are underlined with a hover hint, the same as on Sentences.

The server removes any example, or "right" sentence in Common mistakes, with a spelling mistake the model often makes (see Practice: fixed rules). A lesson left with fewer than 6 examples is refused, and the page shows an error.

**No waiting between points**: when a point opens, the server writes the next unlearned point's lesson in the background. Usually it is ready when the learner gets there. A lock makes sure the page and the background job never write the same lesson twice.

**Points about a set of words** (numbers, counters, colors) have a `covers` list in the curriculum: the words the lesson must teach. The dictionary lookups cover only a few words of such a set, and a lesson written from them alone stopped at the number three. The prompt names the words, and the server refuses a main lesson whose tables leave any of them out. These three lists and their summaries were written by hand and are not checked by a native speaker. Custom explanations need not cover the list.

**Rewriting a saved lesson**: `python -m app.rewrite_lesson <point id> ...` makes one paid AI call for each point. Only when the new lesson is accepted does it replace the saved one. The old lesson stays in the database, and the point's unanswered practice items are no longer served, so new ones are written.

**Working indicator**: while the AI writes anything (a lesson, another explanation, an answer), the page shows a spinner, what is being written, and the seconds so far. The two long waits, for a new lesson and for a practice item, use a large highlighted box below the title (on Learn Grammar practice, below "Back to the lesson").

### Adapting the explanation

Each step of a lesson has a **Confused? Ask AI about this lesson** button. It opens one panel with these controls:

1. **Explain it differently**: one AI call writes a new explanation from an angle the earlier ones did not use (an analogy, a story, a contrast with English, taking sentences apart).
2. **One text box** with two buttons:
   - **Answer my question** (also the Enter key): one AI call (Sonnet) answers the question ("why is it 를 here and not 가?"). The answer uses the point's summary, its sources and the explanation on screen. Questions and answers stay in the panel for this point and are saved.
   - **Rewrite the lesson this way**: one AI call writes an explanation that follows the request ("with food examples", "like I am 10"). A request can be at most 200 characters.
3. A link to **How you like things explained** on Settings.

The app also learns how the learner likes things explained and shapes new lessons to fit (see Learner profile).

New explanations are saved per point. When a point has any, a **Version** row ("Original", "New angle 1", "with food examples") switches between them and the main lesson. Each version has its own steps, and switching starts at step 1.

### Learner profile

The profile is a short list of plain-English notes on how the learner likes grammar explained ("likes food examples", "wants a comparison with English first"). It is stored in the `learner_notes` table.

- **Inferred**: the app records each "Explain it differently" and "Rewrite the lesson this way" request, and which explanation was on screen when the learner then answered the point's first practice item right or wrong. After every 3 new records, one AI call (Haiku) turns them into at most 5 notes.
- **Set by the learner**: Settings shows the notes under a "How you like things explained" heading. The learner can remove a note or type a new one ("Always compare with English").
  - The AI never rewrites the learner's own notes, and never adds back a note the learner removed.
  - The notes update runs in the background, so nothing on the page waits for it. If it fails, the records are kept for the next update.
- Every new lesson, "Explain it differently" and "Rewrite the lesson this way" prompt includes the notes. Lessons already saved do not change.

### Practice types

| Type | Task | Checking |
|---|---|---|
| Conjugation | "가다 + past polite" → 갔어요 | Made and checked by the conjugation engine. No AI. |
| Fill the blank | "저___ 학생이에요" → 는 | Exact match first, then Jev (Haiku if Jev fails). |
| Compare | Pick between related points: "저(는/가) 학생이에요" | Deterministic. An item may accept both, and then the feedback explains the difference in meaning. |
| Transform | Change a sentence as told: to the past, to the negative, to the honorific | Exact match first, then Jev (Haiku if Jev fails). |
| Translate | English to Korean, using the point | Exact match first, then Jev (Haiku if Jev fails). |
| Spot the error | Find and fix the one grammar error in a sentence | Exact match with the corrected sentence first, then Jev (Haiku if Jev fails). |

- Each answer gets feedback right away, with the accepted answers and a short reason that names the rule ("after a consonant, use 은").
  - Exact matches and Jev give correct or incorrect. Only the Haiku fallback can say "almost".
  - When Jev marks an answer wrong, the item's own reason shows as "About the answer", with a "Why is this wrong?" button.
  - A wrong Conjugation answer shows the engine's rule for the ending and the verb class.
- Spot the error and Transform start with the shown sentence already in the answer box, ready to edit.
- One AI call (Sonnet) writes a set of 3 items of every type that fits the point, and saves them in the `grammar_items` table with their accepted answers and reasons. Sonnet writes them because the saved answers decide what is correct.
- The set is written in the background when the lesson opens, but only when the point has no unseen items at all. When a request asks for a type with no unseen item left, that request writes a new set. So a type the check keeps dropping never costs a set on every visit. A lock makes sure two requests never write the same set.
- The server drops broken items: a blank that is missing or appears twice, Compare answers that are not among the choices, or a Spot the error sentence that is already correct.
- Free answers (Fill the blank, Translate, Spot the error, Transform) that match no accepted answer are graded by Jev: correct only with the same meaning, exact spelling, and the point used. So correct Korean that skips the point (에 where 으로 is practiced) is wrong, and "Why is this wrong?" explains that. If Jev fails, Haiku grades: any mistake in the point being practiced is "incorrect", and "almost" is only for one small slip outside it.
- **Item check**: every new item set is reviewed by a second Sonnet call, as a strict native teacher. It keeps an item (and may add missing correct answers), fixes its answers and reason, or drops it.
  - The verdict and the problem it found are saved on the item, as a record for native-speaker review.
  - Only checked items are served. Items saved before the check existed are checked before they are served.
  - Items that get no verdict are sent to the check once more. A fix that breaks the item rules drops the item.
- **Fixed rules** for mistakes the model makes often: a space before the copula (학생 이에요), 에요 after a vowel (뭐에요, but 아니에요 is right), 이예요, 것이에요, a dictionary form as an answer at the end of a sentence (이다 where 예요 belongs), and a Compare item whose wrong choice is only the dictionary form of the answer (가요 or 가다). A misspelled accepted answer is removed from its item. An item left with no correct answer is dropped.
- Items use learned words where possible, with at most 2 other words. Unlike explanations, items do not underline unlearned words yet.
- A point uses only the types that fit it. Compare needs related points. Conjugation and Transform need a point the engine supports (tenses, honorific, negation, ~고 forms, the modifier, 아/어지다, and the irregular classes); `CONJ_POINTS` in `app/practice.py` lists them with their endings and verb classes.

### Conjugation engine

A deterministic engine conjugates verbs and adjectives. It does not need AI for most answers.

- It covers the endings in Lessons 1 to 25: present polite (아요/어요), past (았/었어요), future (ㄹ/을 거예요), formal (ㅂ니다/습니다), honorific (으세요, 으셨어요), negation (안 + verb, 지 않아요), ~고, ~고 싶어요, ~고 있어요, adjective modifier (ㄴ/은), and 아/어지다.
- It handles the classes: regular, 하다, 아니다, ㄷ, ㅂ, ㅅ, ㅎ, 르, 으, and ㄹ. The copula 이다 attaches to nouns, so it is practiced through Fill the blank and Transform, not the engine.
- It accepts every valid form, including contractions (되어요 and 돼요, 보아요 and 봐요), and the special honorific verbs (드세요 for 먹다, 주무세요 for 자다, 계세요 for 있다).
- 안 goes in front of the verb, except for noun + 하다 verbs (공부 안 해요). 좋아하다 and 하다-adjectives take 안 in front (안 좋아해요, 안 깨끗해요).
- **Verb classes**: the spelling of a verb does not show its class (입다 is regular, but 돕다 is ㅂ-irregular). The app looks the word up in krdict, tries each class the spelling allows, and keeps the one whose forms match krdict's listed forms (도와, 도우니). The result is saved in the `verb_classes` table.
  - Some spellings are several words with different classes (묻다: "to ask" is ㄷ-irregular, "to bury" is regular). The English meaning in the word list picks the entry. When it stays unclear, the verb is not drilled.
  - Lookups happen when a drill needs verbs, at most 6 new words per request. krdict is free. A lookup times out after 5 seconds, and a failure pauses lookups for 10 minutes. Until then, drills use the verbs already classified and the built-in list.
  - A built-in list of common verbs with known classes makes sure every irregular class can be drilled before the learner's vocabulary has one.
- **Conjugation items** come from the engine, not the AI: a learned verb (or a listed one) with an ending the point teaches. They use only verb types that were taught. The first verb lesson (`verb-adjective-basics`) drills regular verbs. An irregular lesson drills its own type. Every other point drills regular and 하다 verbs, plus each irregular type whose lesson is learned. Endings for adjectives only (the modifier, 아/어지다) use adjectives, and endings for verbs only (~고 싶어요, ~고 있어요) use verbs. They cost nothing and are checked exactly. A wrong answer shows the right forms and the rule for the ending and the class ("ㅂ-irregular: before a vowel the final ㅂ becomes 우").

### The point list

`/learn/grammar` opens here. It makes no AI call.

1. Every lesson folds closed, except the one with the next point.
2. A **Next up** card with the next unlearned point. When every point is learned, the card says so.
3. Every point, grouped by lesson. Each lesson heading shows how many points are learned ("3 of 5 learned"). Each row shows ✓ when learned, the title and the pattern.

A row opens `/learn/grammar?point=<id>`, learned or not. Progress, Home and Sentences link to points the same way. New points come in curriculum order.

### Reading a lesson

1. The top of the page has "← All grammar points", the lesson number, the title, the pattern, and **I already know this** (or "✓ Learned").
2. The lesson shows one step at a time:
   - the intro,
   - one step for each section, with its table, examples, quizzes and nuances,
   - **Put it together**: the worked example and the common mix-ups,
   - **Summary**.

   A step with no content is skipped. **Practice this point** is on the last step. Lessons saved before sections existed have no summary, so their last step holds the button.
3. **Back** and **Next** move between steps. A row of progress bars shows the place, and each one jumps to its step. A quiz does not block Next. A quiz answer stays when the learner leaves the step and comes back.
4. The address holds the step (`#step=3`), so a reload keeps the place.
5. Every step shows the Confused? Ask AI about this lesson button, the "AI-written, not validated by a native speaker" label and the source line.
6. When the lesson cannot be written, the page shows the reason and a **Try again** button.

### Practice a point

1. **Practice this point** starts 4 practice items. For a point the engine supports: Conjugation, Fill the blank, Transform, Translate. For other points: Fill the blank, Compare (or another type when the point has no related points), Spot the error, Translate.
2. A miss shows the answer and the reason, and puts the item type back at the end, at most twice per type. "← Back to the lesson" and "Show the lesson" are always there.
3. After the items, the point is learned. The end screen shows "✓ Learned", **Next point** (the next unlearned point) and **All grammar points**.
4. **I already know this** asks to confirm, then marks the point learned and shows the same end screen.

No review items appear between lessons. Review is a Practice page.

### Grammar review (`/practice/grammar`)

- It shows practice items for learned points, weakest point first.
- It picks the next point at random from the 3 least confident learned points, never the point just answered unless it is the only one.
- Each item comes from a random type that fits the point.
- Every practice item, here and in Learn Grammar, has a collapsible "Show the lesson" that shows the point's saved lesson.
- With no learned point, the page links to Learn Grammar. After any other error it shows **Try again**.

### Grammar confidence

- Same formula as word confidence: accuracy × time decay × answer decay, from the last correct answer.
- Answer decay counts grammar answers only: Grammar review answers, Learn Grammar practice answers, and Sentence grammar verdicts.
- All practice answers count, including AI-graded ones. "Almost" counts as a miss.
- An "ungraded" answer (AI failed) is not recorded.

### Debug panel (Learn Grammar and Grammar review)

With Debug on, both pages show:

- Every learned point, least confident first, with the same columns as the word Debug panel.
- The learner notes and the records they were made from.

### Rules

- Grammar points are not filtered by topic.
- Every AI output on the grammar pages is labeled "AI-written, not validated by a native speaker".
- AI calls follow Shared parts: AI usage. Explanations, items and answers are JSON with a fixed schema.

### API

- `GET /api/grammar/outline` returns `next` (the next unlearned point, or null) and `lessons`: each lesson with its learned count and its points. It makes no AI call.
- `GET /api/grammar/point?id` returns one point and its saved custom explanations. It writes the following point's lesson in the background. The point has its `practice_plan`, the 4 item types of its practice in order.
- `GET /api/grammar/explain?point` returns the point's saved lesson, or writes it.
- `POST /api/grammar/explain {point, request}` makes an explanation from a free style request. An empty request makes one from a new angle.
- `POST /api/grammar/ask {point, question, explanation_id}` answers a free question about the explanation on screen.
- `GET /api/grammar/item?point&type` returns an unseen practice item of that type for the point.
- `GET /api/grammar/review?exclude` returns an item for one of the 3 least confident learned points. 404 when there is none.
- `GET /api/grammar/debug?exclude` returns every learned point with its confidence parts, the review pool, and the profile.
- `POST /api/grammar/answer {item_id, answer, source, shown}` checks an answer, records it in `grammar_attempts`, and returns the verdict, reason, accepted answers, who graded it (`exact`, `jev` or `llm`), and the point's confidence before and after. `shown` is sent with a new point's first practice answer and names the explanation on screen, for the learner profile.
- `POST /api/grammar/why {item_id, answer}` returns Haiku's verdict and reason for an answer. It records nothing.
- `POST /api/grammar/done {point}` marks a point learned.
- `GET /api/grammar/profile` returns the learner notes, how many records remain until the next update, and the latest records. `POST /api/grammar/profile {add, remove}` adds or removes a note.

### Acceptance criteria

- `grammar/curriculum.json` has points for every lesson from 1 to 25. Every point has all fields, and every `related` id exists.
- Every point with sources shows the source line and a working krdict link.
- The first point's lesson shows the rule and forms before at least 6 examples, each with a breakdown.
- Opening a point with a saved lesson makes no AI call. Opening a point writes the next point's lesson in the background.
- "Explain it differently" and "Rewrite the lesson this way" add a version, and switching versions makes no AI call.
- A spinner with elapsed seconds shows while the AI writes.
- "Ask about this point" answers and keeps the answer on the page after a reload.
- The conjugation engine gives the right forms for a fixed test list that covers every class and every listed ending, including both contracted and full forms.
- 저가 for "저___ 학생이에요" (expected 는) is marked wrong with a reason. A Compare item that accepts both forms marks both correct.
- After an answer, the point's confidence changes by the same rules as a word: a wrong answer never raises it, and a right answer never lowers it.
- The point list makes no AI call. A lesson shows one step at a time, and a reload keeps the step.
- No review item appears between lessons.
- After 3 "Rewrite the lesson this way: with food examples" requests, a note about food examples appears and the next lesson prompt includes it.
- A free answer with a one-letter typo (학상 for 학생) is graded wrong. "Why is this wrong?" explains it and does not change the recorded grade.
- No item is served whose accepted answer is misspelled (뭐에요) or a dictionary form (이다 in "저것은 나무___.").
- Conjugation items make no AI call.

## Ask AI (`/learn/ask`)

### Goal

A learner often has a question that belongs to no single grammar point ("how do I order food politely?"). This page answers it.

### What the page shows

- A question box.
- The current chat, oldest question first. Each answer can have example sentences.
- **Start a new chat**, and a closed list of earlier chats, most recently used first, each named by its first question.
- The label "AI-written, not validated by a native speaker".
- The address holds the chat (`?chat=2`), so a reload keeps it. The menu link opens a new chat.

### Rules

- Only the Korean language and Korean culture. The model marks each question as on or off topic. For an off-topic question the server shows a fixed refusal and drops what the model wrote. The model makes this choice, so it is not a strict filter.
- One Sonnet call per question (medium effort), with the shared call limit, log and error messages.
- The prompt has the course position, the learned grammar point titles, the learner notes and the last 6 turns of the chat.
- A question has 1 to 500 characters.
- The server removes example sentences that break the fixed spelling rules.
- A failed call saves nothing, and the question stays in the box.
- Ask AI does not change confidence or the learner notes.
- Chats are stored in the `ask_messages` table. There is no way to delete a chat yet.

### API

- `POST /api/ask {chat, question}` answers and saves. `chat` is null for a new chat. It returns the chat number, the answer and the examples.
- `GET /api/ask?chat` returns the chat's messages. 404 for an unknown chat.
- `GET /api/ask/chats` returns every chat with its first question and number of questions.

### Acceptance criteria

- A follow-up question ("and for coffee?") is answered with the earlier turns in mind.
- An off-topic question gets the fixed refusal.
- A saved chat shows again after a reload with no AI call.

## Words (`/practice/words`)

### Goal

Drill the spelling of learned words, weakest first, with feedback precise enough to show which part of a syllable was wrong.

### What the page shows

- An English prompt; the learner types the Korean and presses Enter (Enter again or Next for the next word).
- **Multiple choice.** A word below 50% confidence shows four Korean words instead of the text box. The learner clicks one or presses 1 to 4. The wrong ones are the course words spelled most like the answer (verbs and adjectives with verbs and adjectives). None shares a meaning with it or would be accepted as a typed answer. With romanization on, each choice shows it. The page then marks the right and wrong choices and shows the confidence change. So a new word is typed after two right picks.
- A **Multiple choice for weak words** checkbox turns this off (saved per browser, on by default). Turning it off lets the current word be typed at once. Turning it on starts with the next word.
- Feedback: correct or not, the answer with wrong syllables underlined, and per-syllable messages naming the wrong part ("Syllable 2: expected 생, you typed 샹 (vowel wrong)"), missing or extra syllables, and a hint if the answer has English letters.
- The Debug panel (see Shared parts).

### Rules

- Checking is deterministic: answers are compared in Unicode NFD and aligned syllable by syllable, so one missing syllable does not shift the rest.
- Accepted as correct: any listed form of the entry; different spacing (with a note on the usual spacing); another word in the list with the same English meaning (with a note naming the card's word); for a card meaning plain "that" or "there", the other demonstrative (그 or 저, 거기 or 저기), with a note on near and far. A card that says which (저: "that (when something is far away)") requires that word.
- Each answer is recorded (`attempts`, `stats`) and updates confidence. The next word is never the one just answered.

### API

`GET /api/next?topic&exclude&choices` (with `choices=true`, a word below 50% comes with its four `choices`), `POST /api/answer {word_id, answer}`, `POST /api/pick {word_id, choice}` (grades, saves to `word_picks`, and returns the confidence before and after).

### Acceptance criteria

- Only learned words are asked (with a topic, only its words).
- 선샹님 for 선생님 says syllable 2's vowel is wrong; 고이 for 고양이 says 양 is missing.
- 일월 is accepted for "January"; 저 is accepted for 그 "that" but 그 is not accepted for 저 "that (when something is far away)".
- A wrong answer never raises the word's confidence; a right one never lowers it.

## Meanings (`/practice/meanings`)

### Goal

Practice the other direction: read a learned Korean word and recall what it means.

### What the page shows

- A Korean word. The learner types the English and presses Enter, then Enter again for the next word.
- The result, the full meaning, and the change in meaning confidence. A wrong answer has **I was right**.
- The optional topic box.

### Rules

- The English check is the one in Learn Words. A spelling that is several words (저: "I" and "that") accepts any of their meanings.
- Answers are saved in `meaning_attempts`. Meaning confidence uses the same formula as spelling confidence, from these answers only. It does not change spelling confidence (DECISIONS.md D-018).
- The next word is random among the 5 with the lowest meaning confidence, never the word just answered unless it is the only one.
- Each answer counts toward the daily goal, activity and streak.

### API

`GET /api/recall/next?topic&exclude`, `POST /api/recall/answer {word_id, answer}`.

## Daily review (`/practice/daily`)

- Home has a **Start daily review** button. The page shows today's progress toward the goal and a Start button.
- The run moves between Words, Meanings, Grammar review and Sentences. It repeats this order: words, words, meanings, words, grammar, sentences. An activity with nothing to practice is left out. Sentences come up least, because a new one needs a paid AI call.
- Each practice page shows a bar with today's count, **Skip to the next one** and **Stop**. Its Next button goes to the next step.
- The run ignores the saved topic. When the goal is reached, Next returns to the daily page, which offers **Keep going**.
- API: `GET /api/daily?tz` returns the goal and the order. The step number is in the page address (`?daily=N`).

## Sentences (`/practice/sentences`)

### Goal

Practice learned words and learned grammar in context: translate a short English sentence into Korean. This page is also the main place where grammar is practiced in real use.

### What the page shows

- An English sentence built from the learner's learned words and learned grammar points. Words that need a Korean word the learner has not learned, and names, are underlined; hover or click shows the Korean ("호텔 = hotel (new word)", "민호 = Minho (name)"). A line says how many words are not learned yet.
- The learner types the Korean and presses Enter. The reference translation appears at once, and the verdict follows (in a fraction of a second with Jev). Every word in the reference shows its meaning on hover or click.
- Grading is labeled: "Graded by exact match with the reference", "Checked by Jev (AI, unvalidated)", or "Graded by AI (unvalidated)", each with "Compare with the reference yourself" for AI grading.
- After grading, the grammar points the sentence uses, each with ✓ or ✗ and a link to its lesson, and the learned words, each with ✓ or ✗ and its meaning on hover.
- An answer Jev marks wrong has a "Why is this wrong?" button (see Shared parts: AI usage).
- The AI call count ("AI calls: N / 500") and the Debug panel.

### Rules

- Needs at least 5 learned words (and, with a topic, at least one learned topic word), and every grammar point of Lesson 1 learned. Otherwise the page says what is missing and points to Learn Words or Learn Grammar.
- **Generation** (one AI call): the vocabulary is the learned words (newest first, up to 2000); 3 focus words are sampled from the 8 least confident (from the topic, if one is set); the 20 most recent sentences are listed to avoid repeats. The AI returns the English, the Korean, and one token per Korean word (form, dictionary form, meaning, matching English words, whether it is a name).
- **Grammar in generation**: the prompt lists the learned grammar points (id, title, pattern) and says to use only these. One focus point is sampled from the 3 least confident learned points. The AI returns the ids of the points the sentence uses. The server rejects a sentence that lists an unknown or unlearned point, or does not use the focus point. This check trusts the AI's list, so it is labeled unvalidated like the rest of generation.
- Saved sentences from before this change have no grammar list. They are not served.
- The server checks the tokens against the list: the list's meaning replaces the AI's; an attached copula is stripped (뭐예요 → 뭐); for a spelling with several entries (저: "I" or "that"), the AI's meaning picks the entry; a list word can never be called a name. A sentence is rejected if it uses no learned word, more than 2 unlearned words (names do not count), no topic word (with a topic), or repeats a saved sentence.
- **Caching**: sentences are saved. A saved sentence not yet attempted is served first; while the learner answers, the next one is generated in the background, so "New sentence" is usually instant. If generation fails, the least recently practiced saved sentence is reused. "New word" flags are recomputed each time, so hints disappear as words are learned.
- **Grading**: an exact match with the reference (spacing and punctuation ignored), or with the reference with 그/저-type words swapped when they mean "that/there", is correct with no AI call. Otherwise Jev decides correct or incorrect (see Shared parts: AI usage); either 그- or 저- forms are accepted unless the English says which. "Why is this wrong?" asks Haiku for the reason. If Jev fails, one Haiku call returns correct, almost or incorrect with a reason. If grading fails, the answer is "ungraded" and not recorded.
- **Verdicts per word and point**: grading also returns a verdict for each learned word in the reference and each grammar point the sentence uses: correct or wrong. Word verdicts are stored in `sentence_word_verdicts`, linked to the sentence answer, and grammar verdicts in `grammar_attempts` with source `sentence`.
  - An exact match makes every verdict correct with no AI call.
  - With Jev, the same call asks one yes/no question per learned word ("a correct word for this meaning, used correctly") and per grammar point. An answer Jev marks correct makes every verdict correct. With the Haiku fallback, the grader names the wrong words and points. A different correct word with the same meaning counts as right, which is why verdicts are per word: one English word can have several right Korean words.
  - Unlearned words and names get no verdict.
- Word verdicts change word confidence. Grammar verdicts change grammar confidence. An "ungraded" answer changes nothing.

### API

- `GET /api/sentence?topic&exclude`
- `POST /api/sentence/answer {sentence_id, answer}` returns the verdict, reason, reference, who graded it, and the verdicts per learned word (`words`) and per grammar point (`grammar`).
- `POST /api/sentence/why {sentence_id, answer}` returns Haiku's verdict and reason. It records nothing.

### Acceptance criteria

- A sentence is only generated from learned words, with at most 2 unlearned words, each underlined with its Korean on hover.
- Names are labeled as names, not new words, and are never added to the word list.
- In "This tree is in Korea.", the hint for "is" underlines the word "is", not the "is" in "This".
- Malformed AI output, refusals, a missing API key and API errors show a message instead of an error page.
- With Lesson 1 grammar not learned, the page points to Learn Grammar.
- A sentence lists only learned grammar points, and always includes the focus point.
- A wrong word in an otherwise right answer lowers only that word's confidence.

## Home (`/`)

### Goal

Show at a glance how far the learner is through the course, whether they are keeping a study habit, and what to do next. Progress keeps the detailed lists.

### What the page shows

The page covers everything. It has no lesson selector and no topic box.

1. **Summary tiles**:
   - words learned, out of all words
   - grammar points learned, out of all points
   - lessons complete: a lesson is complete when every word and grammar point in it is learned
   - average confidence of learned words
   - average confidence of learned grammar points ("—" when nothing is learned)
2. **Today's goal**:
   - a bar of today's answers toward the daily target
   - "✓ Goal reached" once it is met
   - a box to change the target
   - Every answer in the Words drill, Sentences and grammar practice or review counts. Learn Words steps do not.
   - The target is a whole number from 1 to 500, saved in the database, with a default of 20.
3. **What to do next**: links to the right page, in this order, leaving out lines that do not apply:
   - answers left for today's goal
   - learned words below 80% confidence to review
   - new words left to learn
   - the weakest learned grammar point below 80%
   - new grammar points left to learn
4. **Study streak**:
   - the current and best runs of active days
   - A day is active if it has at least one answer or one word or grammar point learned.
   - When today has no activity yet, the current streak counts back from yesterday, so it only breaks once a whole day is missed.
5. **Activity calendar**:
   - the last 26 weeks, one square per day, with Sunday at the top
   - The shade shows the day's answers against the daily goal: none, under a quarter, under half, under the goal, goal met.
   - Today has an outline. Hovering a day shows its answers and items learned.
6. **Learned over time**:
   - a line chart of the running totals of learned words and grammar points, one point per day from the first day anything was learned to today
   - It has a legend and end labels. Hovering shows a crosshair with both values for that day.
7. **Confidence breakdown**:
   - one stacked bar for learned words and one for learned grammar points
   - The segments are strong (80% and up), fading (50–79%), weak (under 50%) and not practiced yet.
   - The counts are also shown as text.
8. **Lesson progress**:
   - a row per lesson with a words bar, a grammar bar and the average confidence of what is learned
   - complete lessons are marked ✓
9. **Common mistakes** (see Shared parts: Weak lists):
   - up to 10 learned words, counting Words-drill answers and Sentence verdicts
   - up to 5 learned grammar points, each linking to the point

Days are the learner's local days. The page sends the browser's time zone offset, and the server converts the stored UTC times (see DECISIONS.md D-012). Charts are drawn as inline SVG with no chart library.

### API

- `GET /api/dashboard?tz` returns `today`, `tiles`, `confidence`, `lessons`, `learned_over_time`, `activity`, `streak`, `goal`, `next` and `mistakes`. `tz` is `getTimezoneOffset()` in minutes, from −840 to 840.
- `POST /api/dashboard/goal {target}` saves the daily goal. A target outside 1 to 500 returns 422.

### Acceptance criteria

- The tile counts match Progress for the same lesson.
- Answering in Words, Sentences or grammar practice raises today's goal bar and today's calendar square.
- A new goal is still set after a reload.
- An answer at 9 p.m. local time counts for that local day, even when it is already the next day in UTC.
- Missing yesterday and today breaks the current streak. Not having studied yet today does not.
- An empty database shows zeros, "—" and empty-state text instead of errors.

## Progress (`/progress`)

### Goal

Show progress for words and grammar, and explain how confidence works.

### What the page shows

- Summary: "Learned X of Y words, practiced Z. Average confidence of learned words N%."
- **Weakest words**: up to 10 learned words from the weak list (see Shared parts: Weak lists), with recent misses and confidence.
- **Not seen in a while**: the 10 practiced words seen longest ago.
- A link to the word list.
- **Grammar**: "Learned X of Y grammar points. Average confidence N%." Then the 5 weakest points, and all learned points by confidence (collapsible), each linking to its explanation.
- **About confidence**: the formula and rules in plain words (see Shared parts).

### API

`GET /api/stats?topic` returns the word numbers, `grammar` (total, learned, average confidence, weakest, all learned points).

### Acceptance criteria

- With a topic, word counts and lists cover only its words. Lists cover only learned words.
- A word with no miss in its last 5 answers never appears under Weakest words.
- Grammar counts and lists cover all points.

## Word list (`/progress/words`)

- Every learned word, with lesson, spelling confidence, meaning confidence and **Unlearn** (which asks to confirm). A checkbox adds the words not learned yet.
- A search box matches the Korean, the English or the romanization. A click on a column title sorts by it.
- The page shows the first 200 matches.
- API: `GET /api/words`.

## Settings (`/settings`)

### What the page shows

0. **Dark mode**. Until the learner changes it, it follows the computer's theme. `static/theme.js` applies it before the page draws. Colors are variables in `static/style.css`.
1. **Show romanization** (off by default). It shows Revised Romanization under Korean text.
2. **Allow Debug** (on by default). When on, every page has the Debug checkbox, and the change shows at once. When off, no page shows the Debug checkbox, the Debug panels or the AI call counter, even when Debug was on before. When allowed again, Debug starts unchecked.
3. **How you like things explained**: the learner notes (see Learn Grammar: Learner profile). The learner adds and removes them here. Each note says whether the learner or the app wrote it.

The switches are saved per browser. The notes are saved in the database.

### Romanization

- `static/romanize.js` makes it from rules, with no AI call. It applies the sound changes between syllables that spelling alone decides: a final consonant moves to a following vowel, nasal sounds (입니다 imnida), ㄹ changes (신라 silla), ㅎ changes (좋아요 joayo, 좋고 joko) and 같이 gachi. It does not show tensed consonants, as the system does not. It cannot know changes that depend on the word, so a few words sound different from the line shown.
- It never gives away an answer:
  - Learn Words shows it in the type-over and meaning steps, not in the fill-the-blank step until the answer shows.
  - A typed spelling drill word and Sentences show it only with the answer. Multiple-choice words show it under each Korean choice, which does not say which one is right.
  - Grammar practice shows it under the question's Korean (the blank stays a blank) and under the accepted answers.
- It also shows in grammar lessons (examples, tables, the worked example, the right sentences in mix-ups), question answers, topic word lists, Progress and Home. Grammar Compare choices and quizzes do not show it.

### Acceptance criteria

- `pytest` checks the romanization of a fixed word list (it needs Node, and is skipped without it).
- With Debug allowed, every page shows the Debug checkbox. With Debug not allowed, no page shows it.
- With romanization on, the spelling drill shows none before an answer.

## Out of scope (whole app)

Accounts and login, audio, deployment, an error taxonomy, a "this looks wrong" button for AI output, and styling beyond readable. AI output (sentences, grading, topic word lists, grammar explanations and items) is labeled as unvalidated rather than checked by a person. Review of AI output by native speakers happens outside the app. Grammar for lessons beyond the loaded word lists is not built.

## Build order

This section is history. It uses the tab names of that time.

The grammar feature was built in these steps, in this order. All six are done. Each step ended with passing tests and a working page, so the learner could test it before the next step started. Changes made along the way are in the sections above, and the main ones are:

- After step 2, the four explanation style tabs became one rule-first lesson per point, written by Sonnet and written ahead in the background, because waiting for each tab was slow.
- After step 3, the item check and the fixed spelling rules were added, after a wrong item (이다 where 예요 belongs) reached the learner.
- After step 3, Jev replaced Haiku as the first grader of free answers, because Haiku took 2 to 3 seconds.
- In step 4, verb classes that krdict leaves unclear are skipped instead of tagged by AI, to save API calls.

1. **Data**: krdict client, `python -m app.curriculum`, `grammar/curriculum.json` and `grammar/sources.json` for Lessons 1 to 25, tests on both files, and the AI cap of 500.
2. **Learn Grammar, explain**: the tab, menu changes (Learn becomes Learn Words), Learn new with one rule-first lesson per point written ahead in the background, a working spinner, "Explain it differently", "Explain it like...", "Ask about this point", "I already know this", and the Debug call counter.
3. **Practice and confidence**: Fill the blank, Compare, Translate, and Spot the error, the item bank, grammar confidence, Review mode, mixed review, Focus, and the grammar Debug panel.
4. **Conjugation engine**: verb classes from krdict, the engine with its test list, and the Conjugation and Transform types.
5. **Learner profile**: request records, AI-made notes, notes the learner adds or removes, and notes in lesson prompts.
6. **Sentences and Stats**: grammar in generation, the Lesson 1 minimum, per-word and per-point verdicts, confidence updates from Sentences, and the Stats grammar sections.

## Points to review

These are choices the learner did not make. Each one has a default in this spec.

1. Profile: notes are remade after every 3 new records, at most 5 notes.
2. Practice length in Learn Grammar: 4 items per point.
3. Ask AI sends the last 6 turns of a chat.
4. Review picks from the 3 least confident points. Words picks from 5.
5. "Almost" counts as a miss for grammar confidence.
6. Sentences minimum: 5 learned words and all Lesson 1 points.
7. One Sentence answer counts as one answer for word answer decay.
8. Saved sentences from before this change are not served.
9. The lesson order: intro, rule, forms, examples, nuance, mistakes.
10. Jev threshold: every yes/no probability must be at least 0.7.
11. In grammar practice, correct Korean that skips the practiced point is wrong (Jev). The Haiku fallback calls it "almost".
12. Item sets: 3 items per type, and the background writes a set only when a point has no unseen items.
13. krdict: at most 6 new verb lookups per request, a 5-second timeout, and a 10-minute pause after a failure.

