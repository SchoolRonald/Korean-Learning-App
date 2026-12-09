# Gongbu: Adaptive Korean Learning Tool

Gongbu (공부, "study") is a class project. It is a web app that teaches Korean words and grammar in the lesson order of howtostudykorean.com. It adapts to the learner in two ways:

1. It gives each word and grammar point a **confidence** score and drills the weakest items first.
2. It uses AI to write grammar lessons, make practice sentences from the learner's own words, and grade free answers.

The app runs on your own computer. It uses Python, FastAPI and SQLite. Each page is one static HTML file, so there is no build step.

## Contents

1. [Quick start](#quick-start)
2. [Requirements](#requirements)
3. [Setup in detail](#setup-in-detail)
4. [API keys and what works without them](#api-keys-and-what-works-without-them)
5. [Run the tests](#run-the-tests)
6. [Suggested walkthrough](#suggested-walkthrough)
7. [Project layout](#project-layout)
8. [Feature reference](#feature-reference)
9. [Command line tools](#command-line-tools)
10. [Troubleshooting](#troubleshooting)

## Quick start

These commands set up the app with the made-up sample word list and start it. You do not need to buy the lists to test the app.

macOS or Linux:

```
git clone https://github.com/SchoolRonald/Korean-Learning-App.git gongbu
cd gongbu
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q
.venv/bin/python -m app.loader sample/basic_words.csv
.venv/bin/uvicorn app.main:app
```

Windows (PowerShell or Command Prompt):

```
git clone https://github.com/SchoolRonald/Korean-Learning-App.git gongbu
cd gongbu
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pytest -q
.venv\Scripts\python -m app.loader sample\basic_words.csv
.venv\Scripts\uvicorn app.main:app
```

Then open http://localhost:8000 in a web browser. Press Ctrl+C in the terminal to stop the server.

The app starts without API keys. The AI features need an Anthropic API key. See [API keys and what works without them](#api-keys-and-what-works-without-them).

## Requirements

- Python 3.12 or newer. The app is tested on Python 3.12 and 3.14.
- A modern web browser.
- Internet access, only for the AI features.
- A Korean keyboard (input method) in your operating system, to type Hangul. **Learn > Hangul basics** in the app shows how to turn it on in Windows and macOS. Some steps are multiple choice, but most answers need typed Hangul.

The Python packages are in `requirements.txt`: `fastapi`, `uvicorn`, `anthropic`, `httpx`, `python-dotenv` and `pytest`.

## Setup in detail

### 1. Make a virtual environment and install the packages

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

On Windows, use `py` in place of `python3` and `.venv\Scripts\` in place of `.venv/bin/` in all commands in this file.

### 2. Load words

A new copy of the repository has no words in its database. You must load a word list before the word pages show anything.

The real word lists are bought from howtostudykorean.com. They are copyrighted, so they are not in this repository. For evaluation, use the made-up sample list:

```
.venv/bin/python -m app.loader sample/basic_words.csv
```

The sample has 40 beginner words in lessons 1 to 4, in the same layout as the real lists. The loader prints the first row and the number of words it inserted.

The loader makes the database file `gongbu.db` in the project folder. To use a different file, set the `GONGBU_DB` environment variable, or give `--db` to the loader. Reloading a file is safe. The loader skips duplicate words.

### 3. Add API keys (optional)

```
cp .env.example .env
```

On Windows, use `copy .env.example .env`. Then open `.env` in a text editor and fill in the keys you have. See the next section for what each key does. The `.env` file is ignored by git, so a key in it is not committed. A real environment variable has priority over the same name in `.env`.

### 4. Start the server

```
.venv/bin/uvicorn app.main:app
```

Open http://localhost:8000. Add `--reload` to restart the server when a code file changes. Add `--port 8001` to use a different port.

### 5. Start again from zero

Stop the server, delete `gongbu.db`, then do step 2 again.

## API keys and what works without them

All keys are optional. The app starts and runs without them. Put them in `.env` (see step 3 above).

| Key | Used for | Without it |
|---|---|---|
| `ANTHROPIC_API_KEY` | Grammar lessons, practice sentences, Ask AI, answer grading in other words, "Why is this wrong?" explanations | These features show the message "No Anthropic API key found". All other features work. |
| `JEV_API_KEY` | Fast grading of free answers by TypeSafe Jev | Claude Haiku grades the answers. |
| `KRDICT_API_KEY` | Word types (noun, verb and so on) from the NIKL Korean dictionary, and rebuilding the grammar curriculum | Claude Haiku gives the word types. The committed grammar curriculum still works. |

Get an Anthropic key at https://console.anthropic.com. The app uses two models:

- `claude-haiku-5-5` for quick tasks: grading, sentence generation, word types.
- `claude-sonnet-5-5` for teaching: grammar lessons, Ask AI, grammar practice questions.

To limit cost, the server stops AI calls after 500 calls in one run. Set `GONGBU_LLM_CAP` in `.env` to change this number. Restart the server to reset the count. Each call's token usage is printed in the terminal and added to `llm_usage.log`.

The app saves AI output in the database and uses it again. For example, a grammar lesson is written only the first time you open it, and a grading verdict for the same answer is never asked for twice.

### Features that need no API key

- Home dashboard
- Learn > Hangul basics
- Learn > Words (answers in other words, such as "fridge" for "refrigerator", need the key)
- Practice > Spelling
- Practice > Meanings (exact answers)
- Progress and Word list
- Settings, dark mode and the Debug panel

## Run the tests

```
.venv/bin/pytest -q
```

The test suite has about 650 tests and takes less than 10 seconds. The tests make no network calls and need no API keys. They replace the AI clients with fakes, even when `.env` has real keys. Each test uses its own temporary database, so the tests do not change `gongbu.db`.

To run one file, give its path, for example `.venv/bin/pytest -q tests/test_scheduler.py`.

## Suggested walkthrough

This order shows the main features. Load the sample words first (see [Quick start](#quick-start)).

1. **Settings.** Leave **Allow Debug** on. Then tick **Debug** in the menu bar. Debug shows the AI call count and the confidence math.
2. **Learn > Hangul basics.** Click a letter. The drawn keyboard lights up its key. Try the 10-question letter quiz.
3. **Learn > Words.** Click **Continue** for lesson 1. Learn the first 5 words. Each word goes through these steps:
   1. Type it 3 times.
   2. Pick it from choices, both ways.
   3. Type its English meaning.
   4. Fill in a missing syllable.
4. **Learn > Words** again. Learn 5 more words, so you have at least 10.
5. **Practice > Spelling.** With Debug on, answer one word right and one word wrong. The table shows each word's confidence before and after, and which words the next pick comes from.
6. **Practice > Meanings.** Read Korean words and type their meanings.
7. **Home.** See the streak, daily goal, activity calendar, and strong, fading and weak words.
8. **Learn > Grammar** (needs `ANTHROPIC_API_KEY`). Pick a lesson 1 point. Claude Sonnet writes the lesson the first time, which takes some seconds. Read it step by step and answer the 4 practice items. Try **Confused? Ask AI about this lesson**.
9. **Practice > Sentences** (needs `ANTHROPIC_API_KEY` and at least 5 learned words). Translate the English sentence into Korean. An exact match is marked right with no AI call. A different correct answer is graded by AI. A wrong answer offers **Why is this wrong? Ask AI**.
10. **Practice > Grammar review** and **Practice > Daily review.** Practice the grammar you learned, or do one mixed run up to today's goal.
11. **Learn > Ask AI** (needs `ANTHROPIC_API_KEY`). Ask a question about Korean.

## Project layout

| Path | Contents |
|---|---|
| `app/` | The Python server. `main.py` has the FastAPI routes. Each other module is one feature, for example `scheduler.py` (confidence), `drill.py` (spelling), `sentences.py`, `grammar.py`, `llm.py` (Anthropic calls), `jev.py` (TypeSafe Jev calls), `loader.py` (CSV import). |
| `static/` | One HTML page per screen, plus shared `common.js` and `style.css`. |
| `grammar/` | The grammar curriculum (80 grammar points for lessons 1 to 25) and its dictionary sources. |
| `sample/basic_words.csv` | The made-up sample word list. |
| `tests/` | The pytest suite. |
| `scripts/` | Tools for development and the class demo. They are not needed to run the app. |
| `SPEC.md` | The full description of every page and rule. |
| `DECISIONS.md` | Project-wide design decisions and their reasons. |
| `PROMPTS.md` | A log of the AI prompts used to build the project, and the problems found and fixed. |

## Feature reference

The menu has five sections. **Learn** pages teach new material. **Practice** pages test what you learned.

- **Home** (http://localhost:8000): summary tiles, today's goal (answers per day, change it on the page), links for what to do next, your study streak and a 26-week activity calendar, words and grammar learned over time, how many learned items are strong, fading or weak, progress per lesson, and the words and grammar points you missed recently. Days follow your computer's time zone.
- **Learn > Hangul basics** (for complete beginners): how to turn on Korean typing in Windows and Mac, the alphabet (40 letters with sound, name and an example word), a drawn Korean keyboard that lights up the keys for a clicked letter or as you type, and a 10-question letter quiz. Quiz results are not saved.
- **Learn > Words**: introduces new words 5 at a time, from a course lesson or from a topic. Each word: type it over 3 times, pick it from choices both ways, type its English meaning, then fill in a missing syllable. Finished words become available in Practice. The English check is lenient. It ignores case, "to"/"to be", a/the, bracketed notes and small typos. An answer in other words ("fridge" for "refrigerator") goes to Haiku, and each verdict is saved, so the same answer never costs a second call. Each new word shows its type (noun, verb and so on), from the NIKL dictionary or, when it cannot be reached, from Haiku. If you already know a word, **I already know this word** skips its steps after you confirm, and you can undo it. A reload continues the batch where it stopped.
- **Learn > Grammar**: pick a point from the list, which is grouped by lesson. The lesson shows one step at a time, and **Confused? Ask AI about this lesson** answers a question or rewrites the lesson your way. Four practice items finish the point.
- **Learn > Ask AI**: ask your own questions about Korean, with follow-ups. Chats are saved.
- **Practice > Daily review**: one run that mixes the four practice pages until you reach today's goal.
- **Practice > Spelling**: spelling drill on everything you learned. Words you know poorly show as multiple choice (a checkbox turns this off). Otherwise, type the Korean for the English prompt, and press Enter (Enter again or Next for the next word). Spacing does not count against you, and entries with notes accept each listed form: `아기 / 애기` accepts either, `1월 (일월)` accepts `1월` or `일월`, and `평생 (동안)` accepts `평생` or `평생 동안`. A polite form such as `먹어요` for a dictionary form such as `먹다` gets a hint to type the dictionary form.
- **Practice > Meanings**: read a Korean word you learned and type what it means. It has its own confidence. Other words for the same meaning are checked by AI, as in Learn > Words.
- **Practice > Sentences**: see [Sentence mode](#sentence-mode) below.
- **Practice > Grammar review**: questions on the grammar points you learned, weakest first. You can choose which points or lessons to review. The choice list shows the confidence of each one.
- **Progress**: the words you missed recently, and your grammar confidence. **Word list** searches and sorts your words, and unlearns them.
- **Settings**: dark mode (also a button at the top of every page), show romanization, show or hide the Debug checkbox, and tell the AI how you like things explained.

See [SPEC.md](SPEC.md) for the details.

### Topics

Type a topic in your own words ("food", "days of the week", "getting around town"). **Learn > Words > Topic** shows the matching words and teaches new ones. Practice > Spelling, Practice > Sentences and Progress have an optional topic box that narrows them to learned topic words. Jev scores each word once per topic (Haiku does it when Jev cannot). The word picks are not validated.

### Confidence

Progress shows the words you missed in your last 5 answers about them and the words you have not seen in the longest time. Progress > Word list shows the **confidence** of each word: an estimate of how likely you are to spell it right now.

Confidence = accuracy x time decay x answer decay.

- **Accuracy** is (correct + 1) / (attempts + 2) over your last 10 answers, so old mistakes stop counting.
- Both decays count from your last correct answer. **Time decay** halves every *half-life* days since then. **Answer decay** halves every *half-life* x 10 drill answers since then, so forgetting also shows within one session.
- The half-life starts at 1 (1 day, 10 answers) after a miss. It doubles with each correct answer in a row, up to 64.
- A wrong answer can only lower confidence. A word never answered correctly is 0%.

Spelling-drill answers and Sentence answers count. The spelling drill uses the same score. It picks randomly from the 5 least confident words (never-practiced words first).

### Sentence mode

http://localhost:8000/practice/sentences shows a short English sentence built from your learned words at or below your lesson. It favors your least confident words. Type the Korean translation. It needs at least 5 learned words and an Anthropic API key. A sentence may use up to 2 words you have not learned. Those are underlined in the English (hover or click to see the Korean). After you answer, every word in the Korean reference shows its meaning on hover or click.

- An answer that exactly matches the reference translation (ignoring spaces and punctuation) is marked correct without an AI call.
- Jev grades other answers when `JEV_API_KEY` is set. Otherwise Haiku grades them. This grading is **not validated**. Compare with the reference yourself.
- Generated sentences are saved in the database and used again before new ones are generated. While you answer one sentence, the next is generated in the background, so **New sentence** is usually instant.

### Fixing mistakes by the AI

- **I was right** (Meanings, Sentences, grammar practice) counts a wrong answer as right.
- **Report** (Sentences, grammar practice) hides a bad sentence or question for good. The grades it gave you stop counting.
- The database keeps a copy of each original grade in the `corrections` table.

### Debug panel

Every page has a **Debug** checkbox in its menu, unless you turn off **Allow Debug** in Settings. With it on, every page shows the AI call count for this server run.

On Practice > Spelling or Practice > Sentences, Debug also shows every learned word with its confidence broken down: accuracy, time decay, answers since the last right answer and their decay, streak and half-life. The least confident words are first. After each answer:

- The word just answered is bold, with its confidence before and after.
- The small decay of the other words shows in light red.
- Highlighted rows are where the next pick comes from. On Spelling, these are the 5 least confident words. On Sentences, these are the weak words that the next sentence focuses on.

The browser remembers the setting.

## Command line tools

### Loading other word lists

The "Simple List" CSVs from howtostudykorean.com have no header row. Their columns are Korean, English and a lesson tag such as `Unit1_Lesson25`. Put them in `data/` (ignored by git) and load each one:

```
.venv/bin/python -m app.loader "data/Unit 1 Simple List.csv"
```

For a CSV with a different layout, give the columns by number (no header row) or by name (header row):

```
.venv/bin/python -m app.loader data/other.csv --hangul Hangul --english Meaning --lesson-col Lesson
```

- The lesson is the last number in the lesson column, so `Unit1_Lesson25` is lesson 25.
- If the file has no lesson column, give one lesson number for the whole file with `--lesson 5`.

### Building more grammar

The grammar curriculum is committed in `grammar/`, so a normal setup needs nothing more.

- `grammar/htsk_lessons.json`: the grammar topics of each HowToStudyKorean lesson, from the public lesson list.
- `grammar/curriculum.json`: the grammar points, made from those topics by AI.
- `grammar/sources.json`: the matching NIKL Basic Korean Dictionary entries (CC BY-SA 2.0 KR).

To build grammar for more lessons, add their topics to `htsk_lessons.json`, set `KRDICT_API_KEY` and `ANTHROPIC_API_KEY` in `.env`, and run:

```
.venv/bin/python -m app.curriculum --lessons 26-50
```

The tool skips lessons that are already built. Add `--refresh` to look up sources and rewrite summaries for built lessons without splitting them again.

### Rewriting a grammar lesson

The app writes a grammar lesson once and saves it. To write one again (this makes a paid AI call), use the id from the address of the lesson:

```
.venv/bin/python -m app.rewrite_lesson numbers-two-systems
```

The app replaces the old lesson only when it accepts the new one. The old lesson stays in the database.

## Troubleshooting

- **The word pages are empty, or say to learn words first.** Load the sample words (see [Setup in detail](#2-load-words)). Practice pages show only words you finished in Learn > Words.
- **"No Anthropic API key found."** Put `ANTHROPIC_API_KEY` in `.env`, then restart the server.
- **"LLM call limit reached."** Restart the server, or set a larger `GONGBU_LLM_CAP` in `.env`.
- **A grammar lesson takes a long time to open.** The first open of each point writes the lesson with Claude Sonnet. This takes some seconds. Later opens are instant.
- **Port 8000 is in use.** Start the server with `--port 8001` and open http://localhost:8001.
- **You cannot type Hangul.** Turn on a Korean keyboard in your operating system. Learn > Hangul basics shows how.
