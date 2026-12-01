import re

import pytest
from fastapi.testclient import TestClient

import app.main as main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "db_path", tmp_path / "test.db")
    with TestClient(main.app) as c:
        yield c


@pytest.mark.parametrize("url", main.PAGES)
def test_each_page_draws_the_shared_menu(client, url):
    html = client.get(url).text
    assert f'<nav id="nav" data-page="{url}"></nav>' in html
    assert '<script src="/static/common.js"></script>' in html


def test_menu_links_only_to_real_pages(client):
    script = client.get("/static/common.js").text
    menu = script[script.index("const MENU"):script.index("function menuRow")]
    links = re.findall(r'href: "([^"]+)"', menu)
    assert links and set(links) <= set(main.PAGES)


@pytest.mark.parametrize("old, new", main.MOVED.items())
def test_old_urls_redirect(client, old, new):
    r = client.get(old, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == new


def test_redirect_keeps_the_query(client):
    r = client.get("/grammar?point=topic", follow_redirects=False)
    assert r.headers["location"] == "/learn/grammar?point=topic"


def test_header_gives_the_goal_and_streak(client):
    assert client.get("/api/header?tz=0").json() == {
        "goal": {"target": 20, "today": 0}, "streak": {"current": 0, "best": 0}}
