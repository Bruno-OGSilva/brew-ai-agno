"""The screen. Streamlit runs this file again on every click, so the slow parts are cached."""

import json
import logging
import threading
import uuid

import streamlit as st

from src.access import MAX_QUESTION_CHARS, MAX_TRIES, code_matches
from src.client import DailyLimitReached, ask, is_awake, wait_until_awake
from src.config import ASSETS_DIR, BREWERS, SAVED_ANSWERS_JSON, load_settings

log = logging.getLogger("brew_ai")
state = st.session_state

STARTERS = ("growth", "outlook", "why", "noalc")
LOGOS = {
    "abi": "ab-inbev.png",
    "heineken": "heineken.png",
    "carlsberg": "carlsberg.png",
    "asahi": "asahi.png",
    "molson_coors": "molson-coors.png",
}
ROBOT = ASSETS_DIR / "robot"
LINKEDIN = "https://www.linkedin.com/in/brunoogsilva/"

DAY_IS_OVER = "The bar is closed for today. The starter questions still work."
WENT_WRONG = "Something went wrong on our side. Try again in a minute."

CSS = """
<style>
.block-container { max-width: 824px; padding-top: 4rem; }
h1 { letter-spacing: -0.02em; text-wrap: balance; }
[data-testid="stMarkdownContainer"] :is(h1, h2), [data-testid="stChatMessage"] strong {
  color: #0E3B43;
}
[data-testid="stSidebar"] h2 { font-size: 16px; padding: 0; white-space: nowrap; }
button[kind="primary"], button[kind="primaryFormSubmit"] { color: #0E3B43; font-weight: 600; }
button[kind="secondary"]:hover { border-color: #0E3B43; color: #0E3B43; }
button:focus-visible { outline: 2px solid #0E3B43; outline-offset: 2px; }
[data-testid="stCaptionContainer"] { color: #5B6B6E; opacity: 1; }

/* Welcome and access screens are centred */
:is(.st-key-welcome, .st-key-access)
  :is([data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"]) { text-align: center; }
.st-key-access label [data-testid="stMarkdownContainer"] { text-align: left; }
.st-key-welcome h1 { font-size: clamp(2rem, 5vw, 2.9rem); }
.st-key-access h1 { font-size: clamp(1.75rem, 4vw, 2.25rem); }

/* On phones, a smaller robot keeps the whole welcome on one screen */
@media (max-width: 640px) {
  :is(.st-key-welcome, .st-key-access) [data-testid="stImage"] img {
    width: 220px !important; margin: 0 auto; display: block;
  }
}

/* The visitor's own messages sit on the right, in a dark bubble */
[class*="st-key-user-"] [data-testid="stChatMessage"] {
  background: #0E3B43; border-radius: 16px 16px 4px 16px; padding: 12px 16px;
  width: fit-content; max-width: 80%; margin-left: auto;
}
[class*="st-key-user-"] [data-testid="stChatMessage"] > :first-child:not(:last-child) {
  display: none;
}
[class*="st-key-user-"] [data-testid="stChatMessage"] p { color: #FFFFFF; }
[class*="st-key-bot-"] [data-testid="stChatMessage"] { background: none; padding: 0; }

/* Tables */
[data-testid="stChatMessage"] table {
  background: #FFFFFF; display: block; overflow-x: auto; width: fit-content; max-width: 100%;
}
[data-testid="stChatMessage"] th { color: #5B6B6E; font-weight: 500; }
[data-testid="stChatMessage"] td { font-variant-numeric: tabular-nums; }

/* Sidebar logos share one height, whatever their shape */
[class*="st-key-logo-"] { gap: 4px; }
[class*="st-key-logo-"] img { height: 48px; padding: 0 8px; object-fit: contain; }
[class*="st-key-logo-"] button { padding: 4px; white-space: nowrap; }

/* The note under the question box */
[data-testid="stBottomBlockContainer"] { padding-bottom: 1rem; }
[data-testid="stBottomBlockContainer"]::after {
  content: "Answers can be wrong, so check the source report. Not investment advice.";
  display: block; margin-top: 8px; text-align: center; font-size: 13px; color: #5B6B6E;
}
</style>
"""


# --- Shared by every visitor ----------------------------------------------------------------


@st.cache_resource(ttl=600, show_spinner=False)
def wake_api() -> None:
    """Nudge a sleeping API as soon as someone opens the page, without making them wait."""
    threading.Thread(target=is_awake, args=(load_settings().api_url,), daemon=True).start()


@st.cache_data
def saved_answers() -> dict[str, dict[str, str]]:
    return json.loads(SAVED_ANSWERS_JSON.read_text(encoding="utf-8"))


# --- What happens on a click. Callbacks run before the page is drawn again. -------------------


def start_state() -> None:
    for name, value in {"unlocked": False, "tries": MAX_TRIES, "used": 0}.items():
        state.setdefault(name, value)
    if "messages" not in state:
        new_chat()


def new_chat() -> None:
    state.messages = []
    state.view = "chat"
    state.pending = None
    state.session_id = str(uuid.uuid4())


def add(role: str, text: str, kind: str = "note") -> None:
    state.messages.append({"role": role, "text": text, "kind": kind})


def drop_unanswered() -> None:
    """Forget a question whose answer was cut short by another click."""
    if state.messages and state.messages[-1]["role"] == "user":
        state.messages.pop()


def show_saved(key: str) -> None:
    entry = saved_answers()[key]
    drop_unanswered()
    state.view = "chat"
    add("user", entry["question"])
    add("assistant", entry["answer"], "saved")


def open_access() -> None:
    state.view = "access"


def close_access() -> None:
    state.view = "chat"
    state.pending = None


def submit_question() -> None:
    question = (state.question or "").strip()
    if not question:
        return

    def plain(text: str) -> str:
        return text.lower().replace("’", "'").strip(" ?")

    for key, entry in saved_answers().items():
        if plain(entry["question"]) == plain(question):
            show_saved(key)
            return
    if state.unlocked:
        accept(question)
    else:
        state.pending = question
        open_access()


def accept(question: str) -> None:
    """Check the visit limit. The API checks the daily one, before anything goes to OpenAI."""
    drop_unanswered()
    add("user", question[:MAX_QUESTION_CHARS])
    limit = load_settings().session_limit
    if state.used >= limit:
        add(
            "assistant",
            f"That's all {limit} questions for this visit. The starter questions still work.",
        )
    else:
        state.used += 1  # the question stays last in the list, so the page answers it


def unlock() -> None:
    given = state.code
    state.code = ""
    if not given.strip() or state.tries <= 0:
        return
    if not code_matches(given, load_settings().access_code):
        state.tries -= 1
        return
    state.unlocked = True
    state.view = "chat"
    if state.pending:
        accept(state.pending)
        state.pending = None


# --- Drawing --------------------------------------------------------------------------------


def safe(text: str) -> str:
    """Streamlit reads text between two dollar signs as a formula."""
    return text.replace("\\$", "$").replace("$", "\\$")


def write_answer(text: str) -> None:
    body, found, sources = text.rpartition("Sources:")
    if found:
        st.markdown(safe(body.rstrip(" *\n")))
        st.caption(safe(f"Sources: {sources.strip(' *')}"))
    else:
        st.markdown(safe(text))


def working_line(tool: dict) -> str:
    """One plain line about what the agent is doing."""
    args = tool.get("tool_args") or {}
    names = [BREWERS[b] for b in args.get("brewers") or [] if b in BREWERS]
    whose = f"{names[0]}'s" if len(names) == 1 else "the brewers'"
    if tool.get("tool_name") == "get_metrics":
        return f"Looking up {whose} figures…"
    period = {"q3_2026": "Q3 ", "fy_2025": "2025 "}.get(args.get("report_period"), "")
    return f"Reading {whose} {period}{'report' if len(names) == 1 else 'reports'}…"


def with_context(question: str) -> str:
    """Tell the agent about saved answers just shown, so follow-up questions make sense."""
    shown = []
    for i in range(len(state.messages) - 2, 0, -1):
        message = state.messages[i]
        if message["kind"] == "agent" or len(shown) == 2:
            break
        if message["kind"] == "saved":
            shown.insert(0, f"Q: {state.messages[i - 1]['text']}\nA: {message['text']}")
    if not shown:
        return question
    earlier = "\n\n".join(shown)
    return f"Shown earlier in this chat:\n{earlier}\n\nThe visitor now asks: {question}"


def answer(question: str) -> tuple[str, str]:
    """Stream the agent's answer. Returns the final text and the kind of message it is."""
    status, body = st.empty(), st.empty()
    status.caption("Thinking…")
    text = ""
    try:
        settings = load_settings()
        if not is_awake(settings.api_url):
            status.caption("Waking the robot up. This can take a minute…")
            wait_until_awake(settings.api_url)
            status.caption("Thinking…")
        question = with_context(question)
        for event in ask(settings.api_url, settings.api_key, question, state.session_id):
            kind, content = event.get("event"), event.get("content")
            if kind == "RunError":
                raise RuntimeError(content)
            if kind == "ToolCallStarted":
                status.caption(working_line(event.get("tool") or {}))
            elif kind == "RunContent" and content:
                status.empty()
                text += content
                body.markdown(safe(text) + "▌")
        if not text.strip():
            raise RuntimeError("The model returned no text")
    except Exception as error:  # noqa: BLE001 - whatever failed, the visitor gets a plain message
        log.error("Question failed: %r", error)
        status.empty()
        body.empty()
        out_of_credit = isinstance(error, DailyLimitReached)
        out_of_credit = (
            out_of_credit or "quota" in str(error).lower() or "billing" in str(error).lower()
        )
        return (DAY_IS_OVER if out_of_credit else WENT_WRONG), "note"
    status.empty()
    body.empty()
    return text, "agent"


def draw_sidebar() -> None:
    with st.sidebar:
        with st.container(horizontal=True, wrap=False, vertical_alignment="center", gap="xsmall"):
            st.image(str(ASSETS_DIR / "icon" / "icon.png"), width=36, alt="")
            st.markdown("## Brewer Financial Chat", width="content")
        st.button("New chat", on_click=new_chat, width="stretch")
        st.caption("Pick a brewer to ask about")
        columns = st.columns(2)
        for i, (key, name) in enumerate(BREWERS.items()):
            logo = ASSETS_DIR / "logos" / LOGOS[key]
            with columns[i % 2], st.container(key=f"logo-{key}"):
                if logo.exists():
                    st.image(str(logo), width="stretch", alt=name)
                st.button(
                    name,
                    key=f"brewer-{key}",
                    on_click=show_saved,
                    args=(key,),
                    width="stretch",
                )
        if state.unlocked:
            left = max(0, load_settings().session_limit - state.used)
            st.markdown(f"**{left} {'question' if left == 1 else 'questions'} left**")
        else:
            st.button("Enter access code", on_click=open_access, width="stretch")
        st.caption(
            "Reads each brewer's FY 2025 and Q3 2026 reports. "
            "Not affiliated with the brewers shown."
        )
        st.caption(
            f"Built with Agno, FastAPI and Streamlit. [API docs]({load_settings().api_url}/docs)"
        )


def draw_welcome() -> None:
    with st.container(key="welcome", horizontal_alignment="center"):
        st.image(str(ROBOT / "robot-drinking-beer.svg"), width=360, alt="A robot drinking a beer")
        st.markdown("# Pull up a stool and ask away")
        st.markdown(
            "I've read the latest financial reports from five big brewers, so you don't have to."
        )
        with st.container(horizontal=True, horizontal_alignment="center", gap="small"):
            for key in STARTERS:
                question = saved_answers()[key]["question"]
                st.button(question, key=f"starter-{key}", on_click=show_saved, args=(key,))


def draw_access() -> None:
    with st.container(key="access", horizontal_alignment="center"):
        st.image(str(ROBOT / "robot-locked-beer.svg"), width=280, alt="A robot with a locked beer")
        st.markdown("# Got a code? Ask anything")
        st.markdown(
            "Typing your own question uses paid AI, so it needs an access code. "
            "The starter questions and brewer buttons are free for everyone."
        )
        with st.form("access-form", border=False, width=440):
            st.text_input(
                "Access code",
                type="password",
                key="code",
                autocomplete="off",
                disabled=state.tries <= 0,
            )
            st.form_submit_button(
                "Unlock",
                type="primary",
                on_click=unlock,
                width="stretch",
                disabled=state.tries <= 0,
            )
        if state.tries <= 0:
            st.markdown(":red[That was your last try. The starter questions still work.]")
        elif state.tries < MAX_TRIES:
            left = f"{state.tries} {'try' if state.tries == 1 else 'tries'} left."
            st.markdown(f":red[That code didn't work. Check it and try again. {left}]")
        elif state.pending:
            st.caption("Your question is saved. We'll ask it as soon as you're in.")
        else:
            limit = load_settings().session_limit
            st.caption(f"One code unlocks {limit} questions per visit.")
        st.button("Back to the free questions", on_click=close_access, type="tertiary")
        st.caption(f"Need a code? [Ask Bruno on LinkedIn]({LINKEDIN})")


def draw_chat() -> None:
    for i, message in enumerate(state.messages):
        if message["role"] == "user":
            with st.container(key=f"user-{i}"), st.chat_message("user"):
                st.markdown(safe(message["text"]))
        else:
            with st.container(key=f"bot-{i}"), bot_message():
                write_answer(message["text"])

    if state.messages[-1]["role"] == "user":
        with st.container(key=f"bot-{len(state.messages)}"), bot_message():
            text, kind = answer(state.messages[-1]["text"])
        add("assistant", text, kind)
        # Draw it again from the list. Otherwise the leftovers of streaming show up as a grey
        # copy of this answer while the next one loads.
        st.rerun()


def bot_message():
    return st.chat_message("assistant", avatar=str(ROBOT / "robot-avatar.png"))


def main() -> None:
    icon = str(ASSETS_DIR / "icon" / "icon.png")
    st.set_page_config(page_title="Brewer Financial Chat", page_icon=icon)
    st.html(CSS)
    start_state()
    wake_api()
    draw_sidebar()
    if state.view == "access":
        draw_access()
        return
    st.chat_input(
        "Ask about revenue, volume or outlook",
        key="question",
        max_chars=MAX_QUESTION_CHARS,
        on_submit=submit_question,
    )
    if state.messages:
        draw_chat()
    else:
        draw_welcome()


main()
