import json
from types import SimpleNamespace

import anthropic
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import grammar, jev, llm, sentences, topics
from app.db import connect, init_db
from app.learn import batch, mark_learned, topic_words
from app.sentences import NotReady, get_sentence
from app.stats import summary
from app.topics import TopicError, ranked_ids, resolve, topic_word_ids


class FakeClient:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=reply)],
            usage=SimpleNamespace(input_tokens=100, output_tokens=20),
            stop_reason="end_turn",
        )


@pytest.fixture
def db_file(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def conn(db_file):
    c = connect(db_file)
    init_db(c)
    c.executemany(
        "INSERT INTO words (hangul, english, lesson) VALUES (?, ?, ?)",
        [("밥", "rice, meal", 1), ("물", "water", 1), ("학교", "school", 1), ("사과", "apple", 2), ("비빔밥", "bibimbap", 9)],
    )
    c.commit()
    return c


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(llm, "usage", {"calls": 0, "input_tokens": 0, "output_tokens": 0})
    monkeypatch.setattr(llm, "log", llm.logging.getLogger("gongbu_test_llm"))

    def install(*replies):
        client = FakeClient(*replies)
        monkeypatch.setattr(llm, "_client", client)
        return client

    return install


def wid(conn, hangul):
    return conn.execute("SELECT id FROM words WHERE hangul = ?", (hangul,)).fetchone()[0]


LINES = {"밥": "밥 = rice, meal", "물": "물 = water", "학교": "학교 = school", "사과": "사과 = apple", "비빔밥": "비빔밥 = bibimbap"}


def topic_json(*words):
    return json.dumps({"words": [LINES.get(w, w) for w in words]})


class FakeJev:
    """Scores a word by its spelling. fail_on: the request number that raises."""

    def __init__(self, scores, fail_on=None):
        self.scores, self.fail_on, self.requests = scores, fail_on, []

    def __call__(self, state, questions, timeout=None):
        self.requests.append((state, questions))
        if self.fail_on and len(self.requests) >= self.fail_on:
            raise jev.JevError("down")
        return {name: next((p for hangul, p in self.scores.items() if f'"{hangul}"' in q["instructions"]), 0.0)
                for name, q in questions.items()}


@pytest.fixture
def use_jev(monkeypatch):
    monkeypatch.setenv("JEV_API_KEY", "test")
    monkeypatch.setattr(topics, "jev_runs", {"topics": 0})
    monkeypatch.setattr(topics.time, "sleep", lambda seconds: None)

    def install(scores, fail_on=None):
        fake_jev = FakeJev(scores, fail_on)
        monkeypatch.setattr(jev, "ask", fake_jev)
        return fake_jev

    return install


def scored(conn):
    return conn.execute("SELECT count(*) FROM topic_scores").fetchone()[0]


def test_jev_scores_every_word_and_the_cutoff_picks(conn, use_jev):
    fake_jev = use_jev({"밥": 0.99, "물": 0.7, "사과": 0.69})
    topic = resolve(conn, "  Food ")
    assert (topic["name"], topic["count"]) == ("food", 2)
    assert topic_word_ids(conn, topic["id"]) == {wid(conn, "밥"), wid(conn, "물")}
    assert ranked_ids(conn, topic["id"]) == [wid(conn, "밥"), wid(conn, "물")]
    state, questions = fake_jev.requests[0]
    assert state["topic"] == "food" and len(questions) == 5 and scored(conn) == 5


def test_a_topic_is_scored_once_and_new_words_later(conn, use_jev):
    fake_jev = use_jev({"밥": 0.9, "라면": 0.9})
    first = resolve(conn, "food")
    assert resolve(conn, "FOOD") == first and len(fake_jev.requests) == 1
    conn.execute("INSERT INTO words (hangul, english, lesson) VALUES ('라면', 'ramen', 3)")
    assert resolve(conn, "food")["count"] == 2
    assert len(fake_jev.requests[1][1]) == 1


def test_words_are_split_into_requests(conn, use_jev, monkeypatch):
    monkeypatch.setattr(topics, "CHUNK", 2)
    fake_jev = use_jev({"밥": 0.9})
    resolve(conn, "food")
    assert [len(q) for _, q in fake_jev.requests] == [2, 2, 1]


def test_haiku_takes_over_when_jev_fails_part_way(conn, use_jev, fake, monkeypatch):
    monkeypatch.setattr(topics, "CHUNK", 2)
    use_jev({"학교": 0.9}, fail_on=2)
    fake(topic_json("밥"))
    topic = resolve(conn, "food")
    assert topic_word_ids(conn, topic["id"]) == {wid(conn, "밥")} and scored(conn) == 5


def test_nothing_is_saved_when_both_graders_fail(conn, use_jev, fake):
    use_jev({}, fail_on=1)
    fake(anthropic.AnthropicError("down"))
    with pytest.raises(llm.LLMError):
        resolve(conn, "food")
    assert scored(conn) == 0 and conn.execute("SELECT count(*) FROM topics").fetchone()[0] == 0


def test_new_topic_limit(conn, use_jev, monkeypatch):
    use_jev({"밥": 0.9})
    monkeypatch.setattr(topics, "JEV_TOPIC_CAP", 1)
    resolve(conn, "food")
    resolve(conn, "food")
    with pytest.raises(TopicError, match="limit"):
        resolve(conn, "drinks")
    assert conn.execute("SELECT count(*) FROM topics").fetchone()[0] == 1


def test_without_jev_haiku_gets_every_word(conn, fake):
    # The model also returns a made-up line and an altered meaning.
    client = fake(topic_json("밥", "물", "라면 = ramen", "물 = drinking water"))
    topic = resolve(conn, "food")
    assert topic_word_ids(conn, topic["id"]) == {wid(conn, "밥"), wid(conn, "물")}
    prompt = client.requests[0]["messages"][0]["content"]
    assert "Topic: food" in prompt and "비빔밥" in prompt


def test_resolve_no_matches_is_saved(conn, fake):
    client = fake(topic_json())
    for _ in range(2):
        with pytest.raises(TopicError, match='No "space" words'):
            resolve(conn, "space")
    assert len(client.requests) == 1


@pytest.mark.parametrize("reply", ["not json", '{"words": "밥 = rice, meal"}'])
def test_resolve_bad_output(conn, fake, reply):
    fake(reply)
    with pytest.raises(llm.LLMError):
        resolve(conn, "food")
    assert conn.execute("SELECT count(*) FROM topics").fetchone()[0] == 0


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_resolve_bad_name(conn, name):
    with pytest.raises(TopicError):
        resolve(conn, name)


def test_past_topics_are_listed_newest_first_without_empty_ones(conn, use_jev):
    use_jev({"밥": 0.9, "학교": 0.9})
    resolve(conn, "food")
    resolve(conn, "places")
    use_jev({})
    with pytest.raises(TopicError):
        resolve(conn, "planets")
    assert [(t["name"], t["count"]) for t in topics.past_topics(conn)] == [("places", 2), ("food", 2)]


def test_old_topics_table_is_replaced(db_file):
    c = connect(db_file)
    c.execute("CREATE TABLE topics (id INTEGER PRIMARY KEY, name TEXT, max_lesson INTEGER, interpretation TEXT, "
              "word_ids TEXT, created_at TEXT)")
    init_db(c)
    assert [r[1] for r in c.execute("PRAGMA table_info(topics)")] == ["id", "name", "created_at"]
    init_db(c)


def test_scope_in_learn_and_stats(conn, fake):
    fake(topic_json("밥", "물"))
    topic = resolve(conn, "food")
    assert [w["hangul"] for w in batch(conn, ids=ranked_ids(conn, topic["id"]))] == ["밥", "물"]
    mark_learned(conn, wid(conn, "밥"))
    mark_learned(conn, wid(conn, "학교"))
    s = summary(conn, topic_ids=topic_word_ids(conn, topic["id"]))
    assert (s["total"], s["learned"]) == (2, 1)
    assert [(w["hangul"], w["learned"]) for w in topic_words(conn, ranked_ids(conn, topic["id"]))] == [
        ("밥", True), ("물", False)]


def test_sentences_need_a_learned_topic_word(conn, fake, monkeypatch):
    monkeypatch.setattr(sentences, "MIN_LEARNED", 1)
    mark_learned(conn, wid(conn, "학교"))
    fake(topic_json("밥"))
    ids = topic_word_ids(conn, resolve(conn, "food")["id"])
    with pytest.raises(NotReady, match="from this topic"):
        get_sentence(conn, topic_ids=ids)


LESSON_ONE = [p["id"] for p in grammar.points() if p["lesson"] == 1]


def sentence_json(english, korean, tokens):
    return json.dumps({"english": english, "korean": korean, "grammar": LESSON_ONE, "tokens": [
        {"korean": k, "base": b, "english": b, "english_text": "", "is_name": False} for k, b in tokens
    ]})


def test_topic_sentences(conn, fake, monkeypatch):
    monkeypatch.setattr(sentences, "MIN_LEARNED", 1)
    for point_id in LESSON_ONE:
        grammar.mark_learned(conn, point_id)
    for w in ("밥", "물", "학교"):
        mark_learned(conn, wid(conn, w))
    client = fake(
        topic_json("밥", "물"),
        sentence_json("I go to school.", "학교에 가요.", [("학교에", "학교"), ("가요", "가다")]),  # no topic word
        sentence_json("I eat rice.", "밥을 먹어요.", [("밥을", "밥"), ("먹어요", "먹다")]),
    )
    ids = topic_word_ids(conn, resolve(conn, "food")["id"])
    with pytest.raises(llm.LLMError, match="word from the topic"):
        get_sentence(conn, topic_ids=ids)
    s = get_sentence(conn, topic_ids=ids)
    assert s["english"] == "I eat rice."
    # The focus words offered to the model were topic words.
    focus = client.requests[2]["messages"][0]["content"].split("Focus words: ")[1].split("\n")[0]
    assert set(focus.split(", ")) <= {"밥", "물"}
    # A saved sentence without a topic word is not served for the topic.
    conn.execute(
        "INSERT INTO sentences (english, korean_ref, word_ids, created_at, grammar) "
        "VALUES ('School.', '학교요.', ?, '2026-10-01', '[]')",
        (json.dumps([wid(conn, "학교")]),),
    )
    assert get_sentence(conn, topic_ids=ids)["english"] == "I eat rice."


@pytest.fixture
def client(conn, db_file, monkeypatch):
    monkeypatch.setattr(main, "db_path", db_file)
    with TestClient(main.app) as c:
        yield c


def test_api_topics(client, conn, fake):
    fake(topic_json("밥", "물"), anthropic.AnthropicError("down"))
    topic = client.post("/api/topics", json={"name": "food"}).json()
    assert topic["count"] == 2 and topic["llm"]["calls"] == 1
    listed = client.get("/api/learn/topic", params={"topic": topic["id"]}).json()
    assert [w["hangul"] for w in listed] == ["밥", "물"]
    assert client.get("/api/learn/batch").status_code == 400
    words = client.get("/api/learn/batch", params={"topic": topic["id"]}).json()
    assert [w["hangul"] for w in words] == ["밥", "물"]
    mark_learned(conn, wid(conn, "학교"))
    res = client.get("/api/next", params={"topic": topic["id"]})
    assert res.status_code == 404 and "in this topic" in res.json()["detail"]
    assert client.get("/api/stats", params={"topic": 999}).status_code == 404
    assert client.post("/api/topics", json={"name": "music"}).status_code == 503
    assert client.post("/api/topics", json={"name": ""}).status_code == 404


def test_other_answers_can_be_saved_while_a_topic_is_scored(conn, db_file, monkeypatch):
    other = connect(db_file)
    other.execute("PRAGMA busy_timeout = 0")
    saved = []

    def score_while_saving(name, words):
        mark_learned(other, wid(conn, "물"))
        saved.append(True)
        return {word_id: 1.0 for word_id, _, _ in words}

    monkeypatch.setattr(topics, "score", score_while_saving)
    assert resolve(conn, "food")["count"] == 5 and saved


def test_other_answers_can_be_saved_while_a_topic_is_scored(conn, db_file, monkeypatch):
    other = connect(db_file)
    other.execute("PRAGMA busy_timeout = 0")
    saved = []

    def score_while_saving(name, words):
        mark_learned(other, wid(conn, "물"))
        saved.append(True)
        return {word_id: 1.0 for word_id, _, _ in words}

    monkeypatch.setattr(topics, "score", score_while_saving)
    assert resolve(conn, "food")["count"] == 5 and saved
