import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import ask, grammar, llm
from app.llm import TEACHING_MODEL, LLMError

FIRST = grammar.points()[0]


class FakeAI:
    def __init__(self):
        self.prompts = []
        self.models = []
        self.reply = {"on_topic": True, "answer": "Use 주세요.",
                      "examples": [{"korean": "물 주세요.", "english": "Water, please."}]}

    def __call__(self, purpose, system, prompt, schema, **kwargs):
        self.prompts.append(prompt)
        self.models.append(kwargs.get("model"))
        return self.reply


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAI()
    monkeypatch.setattr(ask, "call_json", fake)
    return fake


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "db_path", tmp_path / "test.db")
    with TestClient(main.app) as c:
        yield c


def send(client, question, chat=None):
    return client.post("/api/ask", json={"chat": chat, "question": question, "lesson": 3})


def test_a_new_question_starts_a_chat_and_saves_it(client, ai):
    reply = send(client, "How do I order water?").json()
    assert reply["answer"] == "Use 주세요." and reply["examples"][0]["korean"] == "물 주세요."
    saved = client.get(f"/api/ask?chat={reply['chat']}").json()["messages"]
    assert [m["question"] for m in saved] == ["How do I order water?"]
    assert ai.models == [TEACHING_MODEL]


def test_follow_up_sends_the_earlier_turns(client, ai):
    chat = send(client, "How do I order water?").json()["chat"]
    assert send(client, "And coffee?", chat).json()["chat"] == chat
    assert "Q: How do I order water?\nA: Use 주세요." in ai.prompts[1]
    assert ai.prompts[1].endswith("The learner asks: And coffee?")


def test_only_the_last_turns_are_sent(client, ai):
    chat = send(client, "question 0").json()["chat"]
    for i in range(1, ask.HISTORY_TURNS + 2):
        send(client, f"question {i}", chat)
    assert "question 0" not in ai.prompts[-1] and "question 1\n" in ai.prompts[-1]


def test_a_new_chat_does_not_see_other_chats(client, ai):
    first = send(client, "About particles").json()["chat"]
    second = send(client, "About food").json()["chat"]
    assert second != first and "About particles" not in ai.prompts[1]


def test_chats_are_listed_newest_first_by_first_question(client, ai):
    first = send(client, "One").json()["chat"]
    second = send(client, "Two").json()["chat"]
    send(client, "One again", first)
    assert client.get("/api/ask/chats").json() == [
        {"chat": first, "title": "One", "questions": 2}, {"chat": second, "title": "Two", "questions": 1}]


def test_prompt_has_lesson_learned_grammar_and_notes(client, ai):
    client.post("/api/grammar/done", json={"point": FIRST["id"]})
    client.post("/api/grammar/profile", json={"add": "Use food examples"})
    send(client, "Why?")
    prompt = ai.prompts[0]
    assert "up to lesson 3" in prompt and FIRST["title"] in prompt and "Use food examples" in prompt


def test_off_topic_question_gets_the_fixed_refusal(client, ai):
    ai.reply = {"on_topic": False, "answer": "Here is your Python code.", "examples": []}
    reply = send(client, "Write me some Python").json()
    assert reply["answer"] == ask.REFUSAL and reply["examples"] == []


def test_misspelled_examples_are_removed(client, ai):
    ai.reply = {"on_topic": True, "answer": "A", "examples": [
        {"korean": "이게 뭐에요?", "english": "bad"}, {"korean": "이게 뭐예요?", "english": "good"}]}
    assert [e["english"] for e in send(client, "Why?").json()["examples"]] == ["good"]


@pytest.mark.parametrize("question", [" ", "x" * (ask.MAX_QUESTION + 1)])
def test_bad_question_length_makes_no_ai_call(client, ai, question):
    assert send(client, question).status_code == 400
    assert ai.prompts == []


def test_unknown_chat_is_404_and_makes_no_ai_call(client, ai):
    assert send(client, "Why?", 99).status_code == 404
    assert client.get("/api/ask?chat=99").status_code == 404
    assert ai.prompts == []


def test_ai_error_is_a_message_and_saves_nothing(client, monkeypatch):
    def broken(*args, **kwargs):
        raise LLMError("Could not reach the Anthropic API.")
    monkeypatch.setattr(ask, "call_json", broken)
    r = send(client, "Why?")
    assert r.status_code == 503 and r.json()["detail"] == "Could not reach the Anthropic API."
    assert client.get("/api/ask/chats").json() == []


def test_empty_answer_is_an_error(client, ai):
    ai.reply = {"on_topic": True, "answer": " ", "examples": []}
    assert send(client, "Why?").status_code == 503


def test_call_limit_applies(client, monkeypatch):
    monkeypatch.setattr(llm, "get_client", lambda: object())
    monkeypatch.setattr(llm, "CALL_CAP", 0)
    r = send(client, "Why?")
    assert r.status_code == 503 and "limit" in r.json()["detail"]
