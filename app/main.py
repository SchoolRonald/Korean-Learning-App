import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.db import DB_PATH, connect, init_db
from app.drill import CHOICE_BELOW, choices_for, grade_word, record_pick, record_word_attempt
from app import ask, corrections, daily, dashboard, grammar, jev, practice, profile, recall, synonyms
from app.checker import answer_variants
from app.learn import HANGUL, batch, cloze_check, course_map, english_ok, get_word, mark_learned, topic_words, unmark_learned, word_meanings
from app.llm import LLMError, usage_summary
from app.memory import ANSWERS_PER_DAY, in_scope, word_stats
from app.scheduler import TOP_K, next_word, pick_pool
from app.sentences import FOCUS_COUNT, NotReady, explain_sentence, focus_pool, get_sentence, grade_sentence, prefetch
from app.stats import summary
from app.topics import TopicError, past_topics, ranked_ids, resolve, topic_word_ids
from app.word_types import add_types

STATIC = Path(__file__).resolve().parent.parent / "static"

db_path = DB_PATH  # tests point this at a temporary file
_local = threading.local()


def db():
    """This thread's database connection.

    FastAPI runs requests and background tasks on a pool of threads, and one sqlite3
    connection must never be used by two threads at once, so each thread gets its own.
    """
    conns = _local.__dict__.setdefault("conns", {})
    if db_path not in conns:
        conns[db_path] = connect(db_path)
    return conns[db_path]


def prefetch_in_background(topic_ids):
    prefetch(db(), topic_ids)


def prefetch_grammar(point_id):
    grammar.prefetch_after(db(), point_id)


def prefetch_items(point_id):
    practice.prefetch_items(db(), point_id)


def scope_ids(topic):
    """The word ids of a topic (None for no topic). 404 for an unknown topic."""
    if topic is None:
        return None
    ids = topic_word_ids(db(), topic)
    if ids is None:
        raise HTTPException(404, "Unknown topic. Apply it again.")
    return ids


@asynccontextmanager
async def lifespan(app):
    init_db(db())
    yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def revalidate(request, call_next):
    # Without this, browsers reuse old pages and scripts after an update (a new page
    # calling a function an old cached common.js does not have). no-cache still lets
    # the browser keep a copy; it only checks with the server before using it.
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


class WordAnswer(BaseModel):
    word_id: int
    answer: str


class WordPick(BaseModel):
    word_id: int
    choice: str = Field(max_length=100)


class LearnCheck(BaseModel):
    word_id: int
    step: Literal["english", "cloze"]
    answer: str
    index: int | None = None


class LearnDone(BaseModel):
    word_id: int


class Attempt(BaseModel):
    attempt_id: int


class SentenceReport(BaseModel):
    sentence_id: int


class ItemReport(BaseModel):
    item_id: int


class TopicRequest(BaseModel):
    name: str


class SentenceAnswer(BaseModel):
    sentence_id: int
    answer: str


class GrammarPoint(BaseModel):
    point: str


class GrammarRequest(BaseModel):
    point: str
    request: str = ""


class GrammarAnswer(BaseModel):
    item_id: int
    answer: str
    source: Literal["practice", "review"] = "practice"
    shown: str | None = None


class AskQuestion(BaseModel):
    chat: int | None = None
    question: str


class ProfileChange(BaseModel):
    add: str | None = None
    remove: int | None = None


class SentenceWhy(BaseModel):
    sentence_id: int
    answer: str


class GrammarWhy(BaseModel):
    item_id: int
    answer: str


class GoalChange(BaseModel):
    target: int = Field(ge=1, le=dashboard.MAX_GOAL)


class GrammarQuestion(BaseModel):
    point: str
    question: str
    explanation_id: int | None = None


PAGES = {
    "/": "dashboard.html",
    "/learn": "learn.html",
    "/learn/basics": "basics.html",
    "/learn/words": "learn-words.html",
    "/learn/grammar": "learn-grammar.html",
    "/learn/ask": "learn-ask.html",
    "/practice": "practice.html",
    "/practice/words": "practice-words.html",
    "/practice/sentences": "practice-sentences.html",
    "/practice/grammar": "practice-grammar.html",
    "/practice/meanings": "practice-meanings.html",
    "/practice/daily": "practice-daily.html",
    "/progress": "progress.html",
    "/progress/words": "word-list.html",
    "/settings": "settings.html",
}

MOVED = {
    "/basics": "/learn/basics",
    "/grammar": "/learn/grammar",
    "/words": "/practice/words",
    "/sentences": "/practice/sentences",
    "/dashboard": "/",
    "/stats": "/progress",
}


def serve_page(file):
    return lambda: FileResponse(STATIC / file)


def redirect_to(target):
    def redirect(request: Request):
        query = request.url.query
        return RedirectResponse(f"{target}?{query}" if query else target)
    return redirect


for path, file in PAGES.items():
    app.add_api_route(path, serve_page(file), include_in_schema=False)

for path, target in MOVED.items():
    app.add_api_route(path, redirect_to(target), include_in_schema=False)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/next")
def api_next(exclude: int | None = None, topic: int | None = None, choices: bool = False):
    word = next_word(db(), exclude=exclude, topic_ids=scope_ids(topic))
    if word is None:
        where = " in this topic" if topic is not None else ""
        raise HTTPException(404, f"No learned words{where} yet. Learn some first in Learn > Words.")
    options = choices_for(db(), word["id"]) if choices and word["confidence"] < CHOICE_BELOW else None
    return {"id": word["id"], "english": word["english"], "lesson": word["lesson"], "choices": options}


def word_confidence(word_id):
    return next(w["confidence"] for w in word_stats(db()) if w["id"] == word_id)


@app.post("/api/pick")
def api_pick(body: WordPick):
    result = grade_word(db(), body.word_id, body.choice)
    if result is None:
        raise HTTPException(404, "Unknown word")
    before = word_confidence(body.word_id)
    record_pick(db(), body.word_id, body.choice, result["correct"])
    return {**result, "confidence_before": before, "confidence": word_confidence(body.word_id)}


@app.post("/api/answer")
def api_answer(body: WordAnswer):
    result = grade_word(db(), body.word_id, body.answer)
    if result is None:
        raise HTTPException(404, "Unknown word")
    before = word_confidence(body.word_id)
    record_word_attempt(db(), body.word_id, body.answer, result["correct"])
    return {**result, "confidence_before": before, "confidence": word_confidence(body.word_id)}


@app.get("/api/learn/map")
def api_learn_map():
    return {"course": course_map(db())}


@app.get("/api/learn/topic")
def api_learn_topic(topic: int):
    scope_ids(topic)
    return topic_words(db(), ranked_ids(db(), topic))


@app.get("/api/learn/batch")
def api_learn_batch(lesson: int | None = None, topic: int | None = None):
    if (lesson is None) == (topic is None):
        raise HTTPException(400, "Choose a lesson or a topic.")
    if topic is None:
        return add_types(db(), batch(db(), lesson=lesson))
    scope_ids(topic)
    return add_types(db(), batch(db(), ids=ranked_ids(db(), topic)))


@app.post("/api/learn/check")
def api_learn_check(body: LearnCheck):
    word = get_word(db(), body.word_id)
    if word is None:
        raise HTTPException(404, "Unknown word")
    if body.step == "english":
        verdict = synonyms.check(db(), word[0], word[1], body.answer, english_ok, word_meanings(db()))
        return {**verdict, "expected": word[1]}
    form = answer_variants(word[0])[0]
    if body.index is None or not 0 <= body.index < len(form) or not HANGUL.match(form[body.index]):
        raise HTTPException(400, "Bad cloze index")
    return cloze_check(form, body.index, body.answer)


@app.post("/api/learn/done")
def api_learn_done(body: LearnDone):
    if get_word(db(), body.word_id) is None:
        raise HTTPException(404, "Unknown word")
    mark_learned(db(), body.word_id)
    return {"ok": True}


@app.post("/api/learn/undo")
def api_learn_undo(body: LearnDone):
    if get_word(db(), body.word_id) is None:
        raise HTTPException(404, "Unknown word")
    unmark_learned(db(), body.word_id)
    return {"ok": True}


@app.get("/api/words")
def api_words():
    meanings = recall.meaning_stats(db())
    fields = ("id", "hangul", "english", "lesson", "learned", "attempts", "confidence")
    return [{**{k: w[k] for k in fields},
             "meaning_confidence": meanings.get(w["id"], {}).get("confidence", 0.0)}
            for w in word_stats(db())]


@app.get("/api/recall/next")
def api_recall_next(exclude: int | None = None, topic: int | None = None):
    word = recall.next_word(db(), exclude=exclude, topic_ids=scope_ids(topic))
    if word is None:
        where = " in this topic" if topic is not None else ""
        raise HTTPException(404, f"No learned words{where} yet. Learn some first in Learn > Words.")
    return {"id": word["id"], "hangul": word["hangul"], "lesson": word["lesson"]}


@app.post("/api/recall/answer")
def api_recall_answer(body: WordAnswer):
    result = recall.grade(db(), body.word_id, body.answer)
    if result is None:
        raise HTTPException(404, "Unknown word")
    return result


def correction_call(fn, *args):
    try:
        return fn(*args)
    except corrections.CorrectionError as e:
        raise HTTPException(e.status, str(e))


@app.post("/api/recall/accept")
def api_recall_accept(body: Attempt):
    word_id = correction_call(corrections.accept_meaning, db(), body.attempt_id)
    return {"confidence": recall.meaning_confidence(db(), word_id)}


@app.post("/api/sentence/accept")
def api_sentence_accept(body: Attempt):
    correction_call(corrections.accept_sentence, db(), body.attempt_id)
    return {"ok": True}


@app.post("/api/sentence/report")
def api_sentence_report(body: SentenceReport):
    correction_call(corrections.report_sentence, db(), body.sentence_id)
    return {"ok": True}


@app.post("/api/grammar/accept")
def api_grammar_accept(body: Attempt):
    point_id = correction_call(corrections.accept_grammar, db(), body.attempt_id)
    return {"confidence": practice.point_confidence(db(), point_id)}


@app.post("/api/grammar/report")
def api_grammar_report(body: ItemReport):
    correction_call(corrections.report_item, db(), body.item_id)
    return {"ok": True}


@app.post("/api/grammar/unlearn")
def api_grammar_unlearn(body: GrammarPoint):
    grammar_call(grammar.unmark_learned, db(), body.point)
    return {"ok": True}


@app.get("/api/daily")
def api_daily(tz: int = Query(0, ge=-14 * 60, le=14 * 60)):
    return daily.daily(db(), tz)


@app.get("/api/header")
def api_header(tz: int = Query(0, ge=-14 * 60, le=14 * 60)):
    return dashboard.header(db(), tz)


@app.get("/api/sentence")
def api_sentence(background: BackgroundTasks, exclude: int | None = None, topic: int | None = None):
    topic_ids = scope_ids(topic)
    try:
        sentence = get_sentence(db(), exclude, topic_ids)
    except NotReady as e:
        raise HTTPException(404, str(e))
    except LLMError as e:
        raise HTTPException(503, str(e))
    # Runs after the response is sent.
    background.add_task(prefetch_in_background, topic_ids)
    return {**sentence, "llm": usage_summary()}


@app.post("/api/sentence/answer")
def api_sentence_answer(body: SentenceAnswer):
    result = grade_sentence(db(), body.sentence_id, body.answer)
    if result is None:
        raise HTTPException(404, "Unknown sentence")
    return {**result, "llm": usage_summary()}


@app.post("/api/sentence/why")
def api_sentence_why(body: SentenceWhy):
    try:
        result = explain_sentence(db(), body.sentence_id, body.answer)
    except LLMError as e:
        raise HTTPException(503, str(e))
    if result is None:
        raise HTTPException(404, "Unknown sentence")
    return {**result, "llm": usage_summary()}


@app.get("/api/stats")
def api_stats(topic: int | None = None):
    return {**summary(db(), topic_ids=scope_ids(topic)), "grammar": practice.grammar_summary(db())}


@app.get("/api/dashboard")
def api_dashboard(tz: int = Query(0, ge=-14 * 60, le=14 * 60)):
    return dashboard.dashboard(db(), tz)


@app.post("/api/dashboard/goal")
def api_dashboard_goal(body: GoalChange):
    dashboard.set_goal(db(), body.target)
    return {"target": body.target}


@app.get("/api/topics")
def api_past_topics():
    return past_topics(db())


@app.post("/api/topics")
def api_topics(body: TopicRequest):
    try:
        return {**resolve(db(), body.name), "llm": usage_summary()}
    except TopicError as e:
        raise HTTPException(404, str(e))
    except LLMError as e:
        raise HTTPException(503, str(e))


def ask_call(fn, *args):
    try:
        return fn(*args)
    except ask.AskError as e:
        raise HTTPException(e.status, str(e))
    except LLMError as e:
        raise HTTPException(503, str(e))


@app.get("/api/ask/chats")
def api_ask_chats():
    return ask.chats(db())


@app.get("/api/ask")
def api_ask_chat(chat: int):
    return {"messages": ask_call(ask.messages, db(), chat)}


@app.post("/api/ask")
def api_ask(body: AskQuestion):
    return {**ask_call(ask.ask, db(), body.question, body.chat), "llm": usage_summary()}


@app.get("/api/usage")
def api_usage():
    return {**usage_summary(), "jev_calls": jev.usage_summary()["calls"]}


def grammar_call(fn, *args):
    """Runs a grammar function, turning its errors into HTTP errors with safe messages."""
    try:
        return fn(*args)
    except grammar.GrammarError as e:
        raise HTTPException(404, str(e))
    except LLMError as e:
        raise HTTPException(503, str(e))


@app.get("/api/grammar/outline")
def api_grammar_outline():
    return grammar.outline(db())


@app.get("/api/grammar/point")
def api_grammar_point(id: str, background: BackgroundTasks):
    point = grammar_call(grammar.get_point, id)
    # Writes the following point's lesson while the learner studies this one.
    background.add_task(prefetch_grammar, id)
    return {"point": {**grammar.present_point(db(), point), "practice_plan": practice.practice_plan(point)},
            "custom": grammar.custom_explanations(db(), id)}


@app.get("/api/grammar/explain")
def api_grammar_explain(point: str, background: BackgroundTasks):
    result = grammar_call(grammar.lesson, db(), point)
    # The practice items are written while the learner reads the lesson.
    background.add_task(prefetch_items, point)
    return {**result, "llm": usage_summary()}


@app.post("/api/grammar/explain")
def api_grammar_explain_custom(body: GrammarRequest, background: BackgroundTasks):
    result = grammar_call(grammar.custom_explanation, db(), body.point, body.request)
    kind = "like" if result["request"] else "differently"
    note_behavior(background, kind, body.point, result["request"] or "")
    return {**result, "llm": usage_summary()}


def update_profile():
    profile.update_in_background(db())


def note_behavior(background, kind, point_id, detail="", correct=None):
    """Saves what the learner did, and refreshes the profile notes in the background when enough has built up."""
    if profile.record(db(), kind, point_id, detail, correct):
        background.add_task(update_profile)


@app.post("/api/grammar/ask")
def api_grammar_ask(body: GrammarQuestion):
    result = grammar_call(grammar.ask, db(), body.point, body.question, body.explanation_id)
    return {**result, "llm": usage_summary()}


@app.get("/api/grammar/item")
def api_grammar_item(point: str, type: str):
    return {**grammar_call(practice.get_item, db(), point, type), "llm": usage_summary()}


def chosen_points(points):
    return set(points.split(",")) if points else None


@app.get("/api/grammar/learned")
def api_grammar_learned():
    return [{k: p[k] for k in ("id", "title", "lesson", "confidence")} for p in practice.point_stats(db())]


@app.get("/api/grammar/review")
def api_grammar_review(exclude: str | None = None, points: str | None = None):
    item = grammar_call(practice.review_item, db(), exclude, chosen_points(points))
    if item is None:
        raise HTTPException(404, "No learned grammar points to review yet.")
    return {**item, "llm": usage_summary()}


@app.post("/api/grammar/answer")
def api_grammar_answer(body: GrammarAnswer, background: BackgroundTasks):
    result = grammar_call(practice.grade, db(), body.item_id, body.answer, body.source)
    if result is None:
        raise HTTPException(404, "Unknown practice item")
    if body.shown is not None and result["verdict"] != "ungraded":
        # The first practice item of a new point: did the explanation on screen work?
        point_id = db().execute("SELECT point_id FROM grammar_items WHERE id = ?", (body.item_id,)).fetchone()[0]
        note_behavior(background, "practice", point_id, body.shown, result["correct"])
    return {**result, "llm": usage_summary()}


@app.get("/api/grammar/profile")
def api_profile():
    return profile.summary(db())


@app.post("/api/grammar/profile")
def api_profile_change(body: ProfileChange):
    try:
        if body.add is not None:
            profile.add_note(db(), body.add)
        if body.remove is not None:
            profile.remove_note(db(), body.remove)
    except profile.ProfileError as e:
        raise HTTPException(400, str(e))
    return profile.summary(db())


@app.post("/api/grammar/why")
def api_grammar_why(body: GrammarWhy):
    result = grammar_call(practice.explain_answer, db(), body.item_id, body.answer)
    if result is None:
        raise HTTPException(404, "Unknown practice item")
    return {**result, "llm": usage_summary()}


@app.get("/api/grammar/debug")
def api_grammar_debug(exclude: str | None = None, points: str | None = None):
    return {**practice.debug(db(), exclude, chosen_points(points)), "profile": profile.summary(db())}


@app.post("/api/grammar/done")
def api_grammar_done(body: GrammarPoint):
    grammar_call(grammar.mark_learned, db(), body.point)
    return {"ok": True}


@app.get("/api/debug")
def api_debug(topic: int | None = None, exclude: int | None = None):
    """For the demo's debug panel: every learned word in scope with its confidence broken down,
    least confident first, and which words the next pick (or sentence focus) can come from."""
    conn = db()
    topic_ids = scope_ids(topic)
    words = sorted(in_scope(word_stats(conn), topic_ids, learned_only=True),
                   key=lambda w: (w["confidence"], w["lesson"], w["id"]))
    return {
        "words": words,
        "next_pool": pick_pool(words, exclude),
        "focus_pool": [w[0] for w in focus_pool(conn, topic_ids)],
        "top_k": TOP_K,
        "focus_count": FOCUS_COUNT,
        "answers_per_day": ANSWERS_PER_DAY,
    }
