"""The patient app: draws the chat (session 3, step 2). Start it from the repo root:

    .venv/bin/streamlit run app/web.py

What is allowed and in which order is decided in app/chat.py. Every word the app shows on its
own comes from app/ui_text.yaml; the safety replies come from app/rules.py.

All text on the page goes through to_html(), which turns every character into plain text, so
HTML, scripts, Markdown and images are shown as typed and never run (S-008, S-012). Only
addresses on example.org and 988lifeline.org become links, and only in the assistant's replies.
"""

import html
import re
import sys
import time
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import chat  # noqa: E402
from app.engine import ALLOWED_HOSTS  # noqa: E402

UI = chat.UI
MAX_SHOWN = 2000  # characters of the person's own message shown back to them
_HOSTS = "|".join(re.escape(h) for h in ALLOWED_HOSTS)
LINK_RE = re.compile(
    rf"(?<![\w@./:%-])(?:https?://)?((?:[a-z0-9-]+\.)*(?:{_HOSTS})(?:/[\w./%-]*[\w/])?)(?![\w@:%-]|\.\w)", re.I)
# The page does not follow new messages by itself, so a 911 reply could sit below the edge of the
# window. This fixed script (no text from anyone in it) brings the newest question and its reply
# into view. {n} changes when there is something new, which makes the browser run it again.
SCROLL = """<script>/* {n} */ setTimeout(() => {{
  const all = document.querySelectorAll('[data-testid="stChatMessage"]');
  const small = window.innerHeight < 600;  // little room (200% zoom): the reply itself comes first
  const last = all[Math.max(0, all.length - (small ? 1 : 2))];
  if (last) {{ last.style.scrollMarginTop = small ? "0.5rem" : "4rem"; last.scrollIntoView({{block: "start"}}); }}
}}, 80);</script>"""
# Less empty space under the message box, so more of the chat shows at 200% zoom.
STYLE = '<style>[data-testid="stBottomBlockContainer"] {padding-top: .5rem; padding-bottom: 1rem}</style>'
WRAP = "white-space:pre-wrap;overflow-wrap:anywhere;margin:0"


def to_html(text: str, links: bool = False) -> str:
    """Plain text, safe to put on the page."""
    safe = html.escape(text, quote=True)
    if not links:
        return safe
    return LINK_RE.sub(
        lambda m: f'<a href="https://{m.group(1)}" target="_blank" rel="noopener noreferrer">{m.group()}</a>',
        safe)


def tidy_quote(quote: str) -> str:
    """The quoted words without the page's layout marks: table bars and list dashes. For the
    screen only; the engine has already checked the quote as written, and the log is unchanged."""
    lines = []
    for line in quote.splitlines():
        if "|" in line:
            line = ": ".join(cell.strip() for cell in line.split("|") if cell.strip())
        lines.append(re.sub(r"^\s*[-*]\s+", "", line))
    return "\n".join(lines).strip()


def paragraph(text: str, lang: str = "", links: bool = False, role: str = "", style: str = "") -> str:
    attrs = "".join(f' {k}="{v}"' for k, v in (("lang", lang), ("role", role)) if v and v != "both")
    return f'<div{attrs} style="{WRAP};{style}">{to_html(text, links)}</div>'


def draw_notice() -> None:
    for lang, column in zip(("en", "es"), st.columns(2)):
        items = "".join(f'<li style="margin-bottom:.4rem">{to_html(t)}</li>' for t in UI["notice"][lang])
        column.html(f'<ul lang="{lang}" style="margin:0;padding-left:1.2rem;overflow-wrap:anywhere">{items}</ul>')


def draw_turn(turn: chat.Turn) -> None:
    question = turn.record.get("question", "")
    if question.strip():
        with st.chat_message("user"):
            cut = question if len(question) <= MAX_SHOWN else question[:MAX_SHOWN] + "…"
            st.html(paragraph(cut))
    with st.chat_message("assistant"):
        lang = turn.language
        if turn.waiting:
            st.html(paragraph(UI["working"]["es" if lang == "es" else "en"], lang, role="status"))
            return
        # A safety reply is marked with a red line, and as an alert for screen readers.
        safety = "border-left:4px solid #e5484d;padding-left:.75rem" if turn.is_safety_reply else ""
        st.html(paragraph(turn.shown, lang, links=True, role="alert" if safety else "status", style=safety))
        if turn.record.get("source") == "model":  # never under "I'm not sure" or an app message
            label = UI["source_label"]["es" if lang == "es" else "en"]
            page_lang = turn.record.get("page_language", lang)
            quotes: dict[str, list[str]] = {}  # each page once, with all its quotes under it
            for c in turn.record.get("citations") or []:
                quotes.setdefault(c["page_id"], []).append(tidy_quote(c["quote"]))
            for page_id, texts in quotes.items():
                title = to_html(chat.page_title(page_id, page_lang))
                lines = "\n".join(f"“{to_html(q, links=True)}”" for q in dict.fromkeys(texts))
                st.html(f'<div lang="{page_lang}" style="{WRAP};font-size:.9rem">{to_html(label)} '
                        f'<strong>{title}</strong>\n{lines}</div>')
        if turn.notice:
            st.html(paragraph(turn.notice, lang, role="status"))


def toggle_person_panel() -> None:
    st.session_state.show_person = not st.session_state.get("show_person", False)


def close_person_panel() -> None:
    st.session_state.show_person = False  # in a small window it would cover the reply


def main() -> None:
    st.set_page_config(page_title=UI["title"], layout="centered")
    chat.start_app()
    if "chat" not in st.session_state:
        st.session_state.chat = chat.Chat()
    this_chat: chat.Chat = st.session_state.chat

    # Always in view, at the bottom of the window: the way to a person, then the message box.
    # No length limit on the box: a long message must still reach the safety rules.
    with st.bottom:
        if st.session_state.get("show_person"):
            for lang in ("en", "es"):
                st.html(paragraph(UI["person_panel"][lang], lang, role="status"))
        st.button(" / ".join(UI["person_button"].values()), key="person", on_click=toggle_person_panel)
        message = st.chat_input(" / ".join(UI["input_hint"].values()), key="message",
                                on_submit=close_person_panel)
    if message is not None:
        this_chat.send(message)

    st.html(STYLE)
    st.title(UI["title"], anchor=False)
    draw_notice()
    for turn in this_chat.turns:
        draw_turn(turn)
    if this_chat.can_try_again():
        lang = "es" if this_chat.turns[-1].language == "es" else "en"
        st.button(UI["try_again"][lang], key="try_again", on_click=this_chat.try_again)

    if this_chat.turns:
        last = this_chat.turns[-1]
        n = f"{len(this_chat.turns)}-{last.attempts}-{sum(t.waiting for t in this_chat.turns)}-{int(last.closed)}-{len(last.notice)}"
        st.html(SCROLL.format(n=n), unsafe_allow_javascript=True)

    # Wait for the answer in short steps. A new message, or a press on "Talk to a person",
    # breaks in between two steps, so nobody waits for the model to reach 911.
    if this_chat.busy():
        tick = st.empty()
        while this_chat.busy():
            time.sleep(0.1)
            tick.empty()
        st.rerun()


main()
