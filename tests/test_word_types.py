import pytest

from app import krdict, word_types
from app.db import connect, init_db
from app.word_types import add_types, choose_type

SEARCH = """<channel><item><target_code>1</target_code><word>크다</word><pos>동사</pos>
<sense><translation><trans_word>grow</trans_word></translation></sense></item>
<item><target_code>2</target_code><word>크다</word><pos>형용사</pos>
<sense><translation><trans_word>big; large</trans_word></translation></sense></item></channel>"""


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(word_types, "_paused_until", 0.0)
    monkeypatch.setenv("KRDICT_API_KEY", "test")
    c = connect(str(tmp_path / "t.db"))
    init_db(c)
    return c


def word():
    return {"hangul": "크다", "english": "to be big", "form": "크다"}


def test_the_meaning_picks_between_homonyms(conn):
    assert add_types(conn, [word()], lambda *a: SEARCH)[0]["type"] == "adjective"


def test_a_saved_type_needs_no_lookup(conn):
    add_types(conn, [word()], lambda *a: SEARCH)
    assert add_types(conn, [word()], None)[0]["type"] == "adjective"


def test_an_unreachable_dictionary_is_asked_once_and_saves_nothing(conn):
    calls = []

    def fail(*args):
        calls.append(args)
        raise krdict.KrdictError("down")

    assert [w["type"] for w in add_types(conn, [word(), word()], fail, lambda words: {})] == [None, None]
    assert len(calls) == 1
    assert conn.execute("SELECT count(*) FROM word_types").fetchone()[0] == 0


def test_ai_names_the_type_when_the_dictionary_is_down(conn):
    def fail(*args):
        raise krdict.KrdictError("down")

    assert add_types(conn, [word()], fail, lambda words: {0: "adjective"})[0]["type"] == "adjective"
    assert add_types(conn, [word()], None, None)[0]["type"] == "adjective"


def entry(pos, *english):
    return {"pos": pos, "english": list(english)}


def test_tied_entries_are_all_named():
    matches = [entry("명사", "all; everything"), entry("부사", "all; everything")]
    assert choose_type(matches, "all") == "noun / adverb"


def test_an_unmatched_meaning_needs_a_single_type():
    assert choose_type([entry("명사", "x"), entry("명사", "y")], "school") == "noun"
    assert choose_type([entry("명사", "x"), entry("부사", "y")], "school") is None
    assert choose_type([], "school") is None
