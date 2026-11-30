# Decisions

This file records decisions that affect the whole project or limit future features and changes. Read it before you change something that crosses tabs. [SPEC.md](SPEC.md) describes what the app does. This file explains why some global choices are the way they are.

## How to add a decision

1. Give the decision the next number.
2. Copy the template below.
3. Fill in each field in short, plain sentences.
4. Do not delete an old decision. If a new decision replaces it, set the old status to "Replaced by D-00N".

```
## D-00N: Short title

- **Date:** YYYY-MM-DD
- **Status:** Accepted

**Context:** The problem, and the facts that matter.

**Decision:** What we do.

**Consequences:** What this changes, and what future work must keep in mind.
```

D-001 to D-010 were written on 2026-11-16 from the project history. Their dates are the dates of the original choice.

## D-001: Small stack with no build step

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** This is a class prototype for a two-person team. The code must stay small and easy to read.

**Decision:**

1. The server uses Python, FastAPI and SQLite through the standard `sqlite3` module. There is no ORM.
2. Each tab is one static HTML page with plain JavaScript. There is no framework and no build step.
3. Tests use pytest.

**Consequences:**

- Shared page code goes in `static/common.js`, and shared styles go in `static/style.css`.
- All page scripts share one global scope. A name in a page script must not repeat a name in `common.js`. (A duplicate `pct` once broke the Stats page.)
- A schema change needs a migration step in `init_db` for databases that already exist.

## D-002: The word lists stay out of the repository

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** The vocabulary comes from purchased howtostudykorean.com CSV files. They are copyrighted.

**Decision:**

1. Each user downloads the lists and puts them in `data/`, which git ignores.
2. `python -m app.loader` loads a list into the database. Its column mapping is configurable, so other CSV layouts also work.
3. The lesson number is the last number in the lesson tag (`Unit1_Lesson25` is lesson 25), because lessons are numbered across units.

**Consequences:**

- A new or deleted database has no words until the loader runs.
- Tests use small made-up word lists, never the real files.
- Database files contain the word list, so they must not be committed. Git ignores `*.db`, but it does not ignore backups with other names (for example `.bak`).
- If a later unit restarts its lesson numbers at 1, the loader must combine the unit and lesson numbers.

## D-003: Code checks answers first, and AI output is labeled as not checked

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** The developers are not fluent in Korean. They cannot check what an AI model writes or how it grades.

**Decision:**

1. Code checks every Korean answer that rules can decide: Unicode normalization, syllable-by-syllable comparison, the listed forms of an entry, spacing, and known equivalents (그 and 저 for "that").
2. An AI model grades only what the rules cannot decide.
3. The page labels all AI output (sentences, grades, topic word lists, grammar lessons and items) as not checked by a person.

**Consequences:**

- A new answer type needs a code check first. AI grading is the fallback, not the default.
- An AI grade must never be shown as if code made it.
- If a grading call fails, the answer is not recorded. A broken call must not count as a wrong answer.

## D-004: The app never trusts ids or claims in AI output

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** AI models wrote wrong numeric ids (a truck in a "food" topic), left grammar endings on dictionary forms (뭐예요 for 뭐), and called real words names.

**Decision:**

1. When the AI picks words, it copies their text (`커피 = coffee`), and the server matches the text to the word list.
2. The server drops anything that is not in the list or not in the current scope.
3. When a word is in the list, the list's meaning replaces the AI's meaning.
4. A word from the list can never be a name.

**Consequences:**

- New AI features must return text that the server can match to its own data. They must not return ids from the prompt.
- Every AI result goes through a server-side filter before it is saved or shown.

## D-005: Confidence decides what to practice

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** The first spec used a simple score: fail rate plus days since seen. It treated all words the same and did not use the order of answers. Real use showed two more problems: decay was not visible in one session, and a wrong answer could raise a score.

**Decision:**

1. Confidence = accuracy × time decay × answer decay.
2. Accuracy = (correct + 1) / (attempts + 2).
3. Both decays count from the last correct answer. The half-life is 1 (1 day, 10 answers) after a miss and doubles with each correct answer in a row, up to 64.
4. A word never answered correctly is 0%.
5. The Words drill picks at random from the 5 least confident learned words.
6. Grammar points use the same formula.

History:

- 2026-10-15: confidence replaced the spec's score.
- 2026-11-03: answer decay was added, and both decays changed to count from the last correct answer.
- 2026-11-09: Sentence answers started to count, with one verdict for each word.
- 2026-11-29: accuracy changed to cover only the last 10 answers (D-017).

**Consequences:**

- A wrong answer must never raise confidence, and a right answer must never lower it. A property test checks this over random histories. Keep it passing when the formula changes.
- The constants are in `app/memory.py`. The Stats page and SPEC.md explain the formula, so update them with any change.

## D-006: Practice uses only learned words

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** Drilling a word that the learner never saw is not useful.

**Decision:**

1. A word becomes learned in the Learn Words tab, or with "I already know this word".
2. Words, Sentences and Stats use learned words only.
3. A Sentence may use at most 2 unlearned words. Each one has a hint. Names do not count.

**Consequences:**

- A new practice feature must filter by learned words or learned grammar points.
- A newly learned word starts at 0% confidence, so the drill shows it first.

## D-007: The lesson number sets the difficulty

- **Date:** 2026-10-15
- **Status:** Replaced by D-014

**Context:** The learner wants to study by topic without seeing advanced words too early.

**Decision:**

1. Every tab with a scope selector uses "Up to lesson N" as its difficulty limit.
2. A topic narrows the words further. It never adds words above lesson N.
3. The topic word list is saved for each (topic, lesson) pair, so a second use makes no AI call.

**Consequences:**

- New content must have a lesson number, or it cannot follow the difficulty limit.
- A topic does not filter grammar points.

## D-008: One database connection for each thread

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** FastAPI runs requests and background tasks on a pool of threads. One shared SQLite connection caused errors when the Learn page sent several requests at the same time.

**Decision:** `db()` in `app/main.py` gives each thread its own connection.

**Consequences:**

- Never pass a connection to another thread. A background task gets its connection inside its own thread.
- Tests that go through the API use a temporary database file, not `:memory:`, because an in-memory database is private to one connection.

## D-009: Limits and rules for AI calls

- **Date:** 2026-10-15
- **Status:** Accepted

**Context:** AI calls cost money and time, and the model output can be malformed.

**Decision:**

1. Every call asks for JSON with a fixed schema. Malformed output, refusals and API errors become a short message for the learner, never a crash.
2. Each server run has a call limit (`GONGBU_LLM_CAP`, now 500). Each call's time and tokens go to `llm_usage.log`.
3. Results that can be used again are saved and reused: sentences, topics, grammar lessons and items.
4. Slow work runs ahead in the background when possible (for example the next sentence).
5. Tests never call a real API. They use fake clients.
6. Model roles (since 2026-11-09): `claude-sonnet-5-5` does the work that teaches or decides what is correct. `claude-haiku-5-5` does the rest. Jev grades free answers first, and Haiku grades when Jev fails.

**Consequences:**

- A new AI feature must use `call_json` in `app/llm.py`, so it gets the limit, the log and the error handling.
- Ask before you run live API calls for tests or measurement.

## D-010: Responses tell the browser not to reuse old files

- **Date:** 2026-11-09
- **Status:** Accepted

**Context:** After an update, a browser kept an old `common.js`, and the new Learn Grammar page broke.

**Decision:** Every response sends `Cache-Control: no-cache`, so the browser checks with the server before it uses a saved page or script.

**Consequences:** Changes to pages and scripts show after a normal reload. Do not remove this header without a different way to load new files.

## D-011: Design for a desktop window that is half of a 16:9 monitor

- **Date:** 2026-11-16
- **Status:** Accepted

**Context:** The page was 32rem (512 px) wide, so it looked like a mobile layout. The main use is on a desktop. The expected window is half of a 16:9 monitor: on a 1920 × 1080 screen, this is 960 × 1080 px, an 8:9 ratio. After the scrollbar, about 945 px of width is available.

**Decision:**

1. The side margins equal the top margin of the page, 2rem (32 px). The text then has the same space from the left, right and top edges of the window.
2. The content is at most 55rem (880 px) wide. On the target window: 945 px − 2 × 32 px = 881 px, rounded down to whole rem units.
3. On a wider window, the content stays 55rem wide and centered, so text lines stay short enough to read.
4. On a narrower window (for example a scaled laptop display), the content shrinks, and the 2rem margins stay.

**Consequences:**

- New pages and features must fit a 55rem column. Do not add rules that make content wider than the page.
- Elements that scale with the page width can grow too large. Give them their own maximum width. For example, the Basics keyboard is capped at 40rem, so its keys keep a key-like shape.
- The debug panel does not need to be wider than the page.
- The values are in one place: `max-width` and `padding` on `body` in `static/style.css`.

## D-012: Dashboard charts are inline SVG, and days are the learner's local days

- **Date:** 2026-11-28
- **Status:** Accepted

**Context:** The Dashboard shows charts and counts by day: a calendar, a streak, a daily goal and a learned-over-time line. D-001 rules out a build step. Timestamps are stored in UTC, so a day boundary in UTC splits a learner's evening across two days.

**Decision:**

1. Charts are drawn as inline SVG and plain HTML in the page's own JavaScript, with no chart library and no CDN. The app keeps working offline.
2. Chart colors come from a palette checked for color blindness: blue and orange for two series, and one blue from light to dark for ordered levels. The colors are CSS variables on `.dash` in `static/style.css`. Every chart also shows its numbers as text or in a hover tooltip, because orange is below 3:1 contrast on white.
3. The browser sends `getTimezoneOffset()` as `tz`, and the server turns each UTC timestamp into the learner's local date. Stored times stay in UTC.

**Consequences:**

- A new chart should reuse the Dashboard's colors and its tooltip, not add a library.
- Anything new that counts "per day" should take `tz` and use `dashboard.local_date`, so the days agree with the Dashboard.
- Daylight saving time uses today's offset for past days too, so an answer near midnight on the day the clocks change can land on the next day. This is accepted for a prototype.

## D-013: Learn pages teach, Practice pages test, and all pages share one menu

- **Date:** 2026-11-29
- **Status:** Accepted

**Context:** Seven tabs sat side by side, and learning and practice were mixed. The Learn Grammar page held lessons, a review mode, surprise review items between lessons, three text boxes and the point list. It was confusing.

**Decision:**

1. The menu has four sections: Home, Learn, Practice and Progress.
2. A Learn page teaches new material. A Practice page tests learned material. A lesson can end with a short practice of its own point, but it never shows review of other points.
3. A grammar lesson shows one step at a time.
4. The menu is one list (`MENU` in `static/common.js`). Each page has an empty `<nav id="nav" data-page="...">`, and the server lists the page files in `PAGES` in `app/main.py`.
5. Old URLs redirect (`MOVED` in `app/main.py`).

**Consequences:**

- A new page goes under Learn or Practice by what it does. Add it to `MENU` and to `PAGES`. A test checks that the menu links only to real pages.
- Code that two pages share goes in its own script: `grammar-lesson.js` draws lessons and answers, and `grammar-item.js` runs practice items. These scripts share one global scope with the page script (see D-001).

## D-014: What you learned sets the difficulty, not a lesson setting

- **Date:** 2026-11-29
- **Status:** Accepted

**Context:** "Up to lesson N" did two jobs. It picked new words, and it hid material from practice, topics and progress. It was saved per browser, started at 1, and confused the learner.

**Decision:**

1. There is no lesson setting. The course and topics are two ways to pick new words.
2. Practice, Home and Progress use everything that was learned.
3. Code that must limit unlearned material uses `course_position` in `app/learn.py`.

**Consequences:**

- New content does not need a lesson number.
- A new practice feature filters by what was learned (D-006) and adds no lesson limit.

## D-015: Jev picks topic words

- **Date:** 2026-11-29
- **Status:** Accepted

**Context:** One Haiku call picked a topic's words. It took 3.5 to 9.6 seconds, missed clear words, and its result depended on the lesson. A test over 5 topics showed Jev as good or better, in about 1.3 seconds (SPEC.md, Topics).

**Decision:**

1. Jev scores each word with one yes/no question. The cutoff is 0.7, chosen by the learner from the test.
2. Haiku is the backup.
3. Jev calls are not in the AI call cap (D-009), so new Jev topics have their own cap of 20 per server run.

**Consequences:**

- The page no longer shows how the AI read the topic, because Jev returns only scores.
- A change to the question wording or the cutoff needs a new run of `scripts/compare_topics.py`. Ask before you run it.

## D-016: Multiple choice earns less confidence than typing

- **Date:** 2026-11-29
- **Status:** Accepted

**Context:** Weak words now show as multiple choice in the spelling drill. Confidence (D-005) estimates whether the learner can spell a word. Picking a word shows only that the learner knows it when seeing it. The learner chose that a right pick still raises confidence, by much less than typing.

**Decision:**

1. Picks are saved in their own table, `word_picks`, not in `attempts`.
2. They add pick credit toward a ceiling of 70% (see SPEC.md, Confidence). The constants are in `app/memory.py`.
3. Words below 50% show as multiple choice.

**Consequences:**

- The rule of D-005 still holds: a right answer never lowers confidence, and a miss never raises it. The property test mixes picks and typed answers. Keep it passing.
- Accuracy, fail rate and the mistake lists use typed answers only.
- Something that counts all activity must include `word_picks`.


## D-017: Old mistakes stop counting

- **Date:** 2026-11-29
- **Status:** Accepted

**Context:** Accuracy and the weak lists used every answer ever given. One old miss kept a word on the weak lists and made it a Sentence focus word, even after many right answers.

**Decision:**

1. Accuracy covers the last 10 answers.
2. The weak lists show only items missed in their last 5 answers.
3. Sentence focus words are the least confident words, like every other pick (D-005).

**Consequences:**

- The rule of D-005 still holds. When an old answer leaves the window, a right answer cannot lower accuracy, and a wrong one cannot raise it.
- Lifetime counts stay in `stats`. Do not use them to rank weakness.

## D-018: Meanings have their own confidence

- **Date:** 2026-11-29
- **Status:** Accepted

**Context:** Meanings practice asks for the English of a Korean word. Word confidence (D-005) estimates spelling, which this does not show.

**Decision:** Meaning answers go to `meaning_attempts` and give a separate confidence. They count toward the daily goal and activity.

**Consequences:** Something that counts all activity must include `meaning_attempts`. `dashboard.answer_days` is the one list of every answer.

## D-019: The learner can overrule the AI

- **Date:** 2026-11-29
- **Status:** Accepted

**Context:** AI grades and content are not validated, but they changed confidence with no way back.

**Decision:** The learner can mark a wrong answer as right, and can report a sentence or practice item. Each change first saves the original rows in `corrections`.

**Consequences:**

- A new AI-graded or AI-written feature needs the same two controls.
- Every list of servable content must leave out rows with `reported` set.
