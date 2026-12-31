"""The screen's rules, with a fake agent: nothing here calls OpenAI."""

import json
from types import SimpleNamespace

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import src.agent
import src.config
import src.search
from src.config import ROOT, SAVED_ANSWERS_JSON

SAVED = json.loads(SAVED_ANSWERS_JSON.read_text(encoding="utf-8"))


class FakeAgent:
    def __init__(self):
        self.asked = []
        self.error = None

    def run(self, question, **_):
        self.asked.append(question)
        if self.error:
            yield SimpleNamespace(event="RunError", content=self.error)
            return
        yield SimpleNamespace(event="RunContent", content="It was $5 and $6.\n\nSources: X, p. 1")


@pytest.fixture
def agent(monkeypatch):
    fake = FakeAgent()
    settings = SimpleNamespace(access_code="LAGER", session_limit=2, daily_limit=3)
    monkeypatch.setattr(src.config, "load_settings", lambda: settings)
    monkeypatch.setattr(src.search, "open_search", lambda: None)
    monkeypatch.setattr(src.agent, "build_agent", lambda **_: fake)
    st.cache_resource.clear()
    yield fake
    st.cache_resource.clear()


def open_app():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    assert not app.exception
    return app


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def ask(app, question):
    app.chat_input[0].set_value(question).run()
    assert not app.exception


def unlock(app, code="LAGER"):
    app.text_input[0].set_value(code)
    click(app, "Unlock")


def last(app):
    return app.session_state["messages"][-1]["text"]


def test_free_buttons_show_saved_answers_without_the_agent(agent):
    for key, entry in SAVED.items():
        app = open_app()
        app.button(
            key=f"starter-{key}"
            if key in ("growth", "outlook", "why", "noalc")
            else f"brewer-{key}"
        ).click().run()
        assert not app.exception
        assert last(app) == entry["answer"]
    assert agent.asked == []


def test_a_typed_starter_question_is_free(agent):
    app = open_app()
    ask(app, "who grew revenue fastest in q3 2026")
    assert last(app) == SAVED["growth"]["answer"]
    assert agent.asked == []


def test_typed_question_waits_for_the_code_then_is_asked(agent):
    app = open_app()
    ask(app, "What was Heineken's volume?")
    assert agent.asked == []
    unlock(app)
    assert agent.asked == ["What was Heineken's volume?"]
    assert "Sources: X" in last(app)
    app.run()
    assert len(agent.asked) == 1


def test_five_wrong_codes_lock_the_form_even_after_a_new_chat(agent):
    app = open_app()
    click(app, "Enter access code")
    for _ in range(5):
        unlock(app, "wrong")
    assert next(b for b in app.button if b.label == "Unlock").disabled
    assert any("last try" in m.value for m in app.markdown)
    click(app, "New chat")
    click(app, "Enter access code")
    assert next(b for b in app.button if b.label == "Unlock").disabled


def test_session_limit_survives_a_new_chat(agent):
    app = open_app()
    click(app, "Enter access code")
    unlock(app)
    ask(app, "one")
    click(app, "New chat")
    ask(app, "two")
    ask(app, "three")
    assert "all 2 questions" in last(app)
    assert len(agent.asked) == 2


def test_daily_limit_is_shared_between_visitors(agent):
    for questions in (["a", "b"], ["c", "d"]):
        app = open_app()
        click(app, "Enter access code")
        unlock(app)
        for question in questions:
            ask(app, question)
    assert last(app).startswith("The bar is closed")
    assert len(agent.asked) == 3


@pytest.mark.parametrize(
    ("error", "shown"),
    [
        ("You exceeded your current quota sk-x", "The bar is closed"),
        ("boom sk-x", "Something went"),
    ],
)
def test_errors_are_plain_and_hide_the_details(agent, error, shown):
    agent.error = error
    app = open_app()
    click(app, "Enter access code")
    unlock(app)
    ask(app, "one")
    assert last(app).startswith(shown)
    assert not any("sk-x" in m.value for m in app.markdown)


def test_follow_up_to_a_saved_answer_carries_it_along(agent):
    app = open_app()
    click(app, "Enter access code")
    unlock(app)
    app.button(key="brewer-heineken").click().run()
    ask(app, "And its volume?")
    assert SAVED["heineken"]["answer"] in agent.asked[0]
    assert agent.asked[0].endswith("And its volume?")
