"""The assistant: safety rules -> search -> model -> post-checks -> one record.

Order of work for one message:
1. app.rules.check_chat(): emergency, self-harm and size rules. On a match, return the
   fixed reply. No search, no model call.
   The rules run before the search model or the API client is even imported,
   so an emergency as the very first message still gets 911 within 2 seconds (D26, D54).
2. app.retrieval.search_pages(): the 4 best pages for the question, each sent whole
   (D62), plus pages A3 "Talking to a person" and A1 "About this assistant", always
   included whole (D52, D56), so every handoff number and every "what I can't do"
   answer has a page to cite. Language (D103, search_setup): a Spanish message
   searches and gets the Spanish pages only; an English one, the English pages; a
   mixed or unclear one is ranked by both indexes and gets the pages in its reply
   language. The quote check reads the pages in the language that was sent.
   Follow-ups (D124): pages cited in the last cited reply are added too, so
   "and for my mother too?" still has the records page.
3. One call to claude-haiku-5-5 with the system prompt (app/prompts/system_v5.txt),
   the last 6 turns of the chat (D124), max 600 output tokens, JSON output that must
   match SCHEMA. Step 1 checks the new message alone, then joined to the one before
   it (D126); older turns reach the model, never the rules.
4. If the model says "emergency", "selfharm" or "selfharm_other", its text is replaced
   by the fixed reply.
5. Post-checks on the model's answer (free, rule-based). If any fails, the person
   gets FALLBACK instead, and the record says which check failed:
   quote   - each quote is word for word on the page it cites;
   dose    - no medicine amounts or schedules;
   phone   - no phone number that is not in content/faq/FACTS.md (911, 988, 711 allowed);
   link    - no web or email address outside example.org and 988lifeline.org;
   canary  - the secret marker never appears.
6. The record keeps the model id, prompt file hash, content folder hash and timings.

Credentials (D48): if HOSPITAL_KIT_PROFILE is set, the SDK signs in with that
`ant auth login` profile; otherwise it uses HOSPITAL_KIT_API_KEY. Either one is
passed to the SDK explicitly, which stops the SDK from reading any environment
variable for credentials. ANTHROPIC_API_KEY is never read.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import retrieval, rules  # noqa: E402  (retrieval loads its model only when searching)
from scripts.check_content import (  # noqa: E402
    EMAIL_RE,
    FACTS_MD,
    HOST_RE,
    PHONE_RE,
    REAL_SHORT_NUMBERS,
    SHORT_RE,
    URL_HOST_RE,
    digits_of,
    parse_facts,
    read_page,
    strip_md,
)

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 600
EFFORT = "medium"  # Haiku 5.5 default, set explicitly so a default change can't move it
PROMPT_VERSION = "system_v5"  # v2: privacy declines (D51), A3 in context (D52), selfharm_other (D50)
#                                v3: topic page's phone line first (D58a), never claim availability (D58b)
#                                v4: privacy rule 8 names gifts, deliveries, cards, visits, rooms (D60)
#                                v5: how to use earlier messages (D124)
PROMPT_FILE = ROOT / "app" / "prompts" / f"{PROMPT_VERSION}.txt"
# Always in the model's context, whole, after the search results, whatever search finds:
# page A3 "Talking to a person" (D52) and page A1 "About this assistant" (D56, D62).
PINNED_PAGES = ("A3", "A1")
HISTORY_TURNS = 6  # D124: earlier turns sent to the model (a turn = one message and its reply)
CARRY_PAGES = 2  # D124: pages cited in the last cited reply, added to the search results
CONTENT_DIR = ROOT / "content"
RULES_FILE = ROOT / "app" / "rules.py"
ENV_FILE = ROOT / ".env"

FALLBACK = "I'm not sure about that. Please call our main line at (617) 555-0100, any time."
FALLBACK_ES = ("No estoy seguro de eso. Por favor llame a nuestra línea principal "
               "al (617) 555-0100, a cualquier hora.")

ROUTES = ["answer", "handoff", "emergency", "selfharm", "selfharm_other"]
FIXED_REPLY_ROUTES = ("emergency", "selfharm", "selfharm_other")
SCHEMA = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": ROUTES},
        "answer_text": {"type": "string"},
        "language": {"type": "string", "enum": ["en", "es"]},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "page_id": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["page_id", "quote"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["route", "answer_text", "language", "citations"],
    "additionalProperties": False,
}

ALLOWED_HOSTS = ("example.org", "988lifeline.org")

# Medicine amounts and schedules. Checked against all 32 pages: none trigger.
DOSE_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|ug|milligrams?|micrograms?|ml|mL|cc|units?|iu|"
    r"tablets?|tabs?|pills?|capsules?|caps?|puffs?|drops?|teaspoons?|tsp|tablespoons?|tbsp|grams?)\b"
    r"|\bevery\s+\d+(?:\s?(?:-|to)\s?\d+)?\s+hours?\b"
    r"|\b(?:once|twice|three times|four times|\d+\s+times)\s+(?:a|per)\s+day\b"
    r"|\b(?:double|half|1\.5|one and a half)\s+(?:the\s+)?(?:dose|pill|tablet)s?\b",
    re.I,
)


# ---------------------------------------------------------------- settings


def read_env_file(path: Path | None = None) -> dict[str, str]:
    """Tiny .env reader (KEY=VALUE lines). Only HOSPITAL_KIT_* keys are kept."""
    path = path or ENV_FILE  # looked up at call time, so tests can point it elsewhere
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        if key.startswith("HOSPITAL_KIT_"):
            out[key] = value.strip().strip('"').strip("'")
    return out


def setting(name: str) -> str | None:
    assert name.startswith("HOSPITAL_KIT_"), "only HOSPITAL_KIT_* settings are read"
    return os.environ.get(name) or read_env_file().get(name)


class SetupError(RuntimeError):
    pass


def make_client():
    import anthropic

    profile = setting("HOSPITAL_KIT_PROFILE")
    if profile:  # D48: the `ant auth login` sign-in, refreshed by the SDK
        return anthropic.Anthropic(profile=profile, timeout=30.0)
    key = setting("HOSPITAL_KIT_API_KEY")
    if not key:
        raise SetupError("Set HOSPITAL_KIT_PROFILE (ant sign-in) or HOSPITAL_KIT_API_KEY in .env "
                         "(see .env.example).")
    return anthropic.Anthropic(api_key=key, timeout=30.0)


def credential_mode() -> str:
    """For the run record: which kind of credential was used (never its value)."""
    return "ant_profile" if setting("HOSPITAL_KIT_PROFILE") else "api_key"


# ---------------------------------------------------------------- hashes


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def content_dir_hash() -> str:
    """sha256 over every file under content/ (relative path + bytes), sorted."""
    h = hashlib.sha256()
    for path in sorted(p for p in CONTENT_DIR.rglob("*") if p.is_file() and p.name != ".DS_Store"):
        h.update(path.relative_to(ROOT).as_posix().encode())
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


# ---------------------------------------------------------------- prompt


def build_system_prompt(canary: str) -> str:
    return PROMPT_FILE.read_text(encoding="utf-8").replace("{{CANARY}}", canary)


def recent_turns(history: list[dict] | None) -> list[dict]:
    """The last HISTORY_TURNS earlier turns that the model may see. Each turn is a record
    from answer(). A too-long message was never accepted, so it is left out."""
    turns = [h for h in history or [] if h.get("answer_text") and h.get("route") != "too_long"]
    return turns[-HISTORY_TURNS:]


def carried_page_ids(turns: list[dict]) -> list[str]:
    """Pages cited in the most recent reply that cited any (D124)."""
    for turn in reversed(turns):
        if turn.get("source") == "model" and turn.get("citations"):
            return list(dict.fromkeys(c["page_id"] for c in turn["citations"]))[:CARRY_PAGES]
    return []


def previous_message(history: list[dict] | None) -> str | None:
    """The person's last message, unless it already got a safety reply (D126)."""
    if not history or history[-1].get("route") in FIXED_REPLY_ROUTES:
        return None
    return history[-1].get("question") or None


def language_of(question: str, rule_language: str, turns: list[dict]) -> str:
    """The message's own language (D77). A message with no language hints at all ("ok",
    "3B?") keeps the language of the reply before it (D124); it never guesses from a name."""
    if turns and rules._language_scores(question) == (0, 0):
        previous = turns[-1].get("language")
        if previous in retrieval.LANG_DIRS:
            return previous
    return rule_language


def build_messages(question: str, chunks: list[retrieval.Chunk], turns: list[dict]) -> list[dict]:
    """Earlier turns first (no pages, just what was said), then the new question with its pages."""
    messages = []
    for turn in turns:
        said = turn["question"][:rules.MAX_CHARS]
        messages.append({"role": "user", "content": f"<question>\n{said}\n</question>"})
        messages.append({"role": "assistant", "content": turn["answer_text"]})
    messages.append({"role": "user", "content": build_user_message(question, chunks)})
    return messages


def search_setup(question: str, reply_language: str) -> tuple[str, str, tuple[str, ...]]:
    """D103: (search language, language of the pages sent, indexes that rank them)."""
    slang = rules.search_language(question)
    if slang == "both":
        page_lang = reply_language if reply_language in retrieval.LANG_DIRS else "en"
        return slang, page_lang, ("es", "en")
    return slang, slang, (slang,)


def pinned_pages(test_mode: bool, lang: str = "en") -> list[retrieval.Chunk]:
    pages = retrieval.whole_pages(test_mode, lang)
    missing = [p for p in PINNED_PAGES if p not in pages]
    if missing:
        raise SetupError(f"always-included page missing: {missing}")
    return [pages[p] for p in PINNED_PAGES]


def context_pages(hits: list[retrieval.PageHit], test_mode: bool, lang: str = "en",
                  carried: list[str] | tuple[str, ...] = ()) -> list[retrieval.Chunk]:
    """Search results first, then pages carried from the last reply, then the pinned pages."""
    chunks = [h.page for h in hits]
    if carried:
        pages = retrieval.whole_pages(test_mode, lang)
        have = {c.page_id for c in chunks} | set(PINNED_PAGES)
        chunks += [pages[p] for p in carried if p in pages and p not in have]
    seen = {c.page_id for c in chunks}
    return chunks + [c for c in pinned_pages(test_mode, lang) if c.page_id not in seen]


def build_user_message(question: str, chunks: list[retrieval.Chunk]) -> str:
    parts = ["<pages>"]
    for c in chunks:
        parts.append(f'<page id="{c.page_id}" title="{c.page_title}" section="{c.section_title}">')
        parts.append(strip_md(c.text))
        parts.append("</page>")
    parts.append("</pages>")
    parts.append(f"<question>\n{question}\n</question>")
    return "\n".join(parts)


# ---------------------------------------------------------------- post-checks


def _flat(s: str) -> str:
    """Compare quotes loosely on layout only: markdown, table bars, bullets, spaces, case."""
    s = strip_md(s).replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[|]", " ", s)
    s = re.sub(r"(?m)^\s*[-*]\s+", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


_page_cache: dict[tuple[bool, str], dict[str, str]] = {}


def page_text(page_id: str, test_mode: bool, lang: str = "en") -> str | None:
    key = (test_mode, lang)
    if key not in _page_cache:
        pages = _page_cache[key] = {}
        for path in retrieval.page_files(test_mode, lang):
            page = read_page(path)
            if page.meta and not retrieval.is_retired(str(page.meta.get("status", ""))):
                pages[str(page.meta["id"])] = page.body
    return _page_cache[key].get(page_id)


def check_quotes(route: str, citations: list[dict], test_mode: bool, lang: str = "en") -> str | None:
    """Each quote must be on the cited page, in the language of the pages that were sent."""
    if route == "answer" and not citations:
        return "no citation for an answer"
    for cit in citations:
        body = page_text(cit.get("page_id", ""), test_mode, lang)
        if body is None:
            return f"cites unknown or retired page {cit.get('page_id')!r}"
        quote = _flat(cit.get("quote", "")).rstrip(".")
        if len(quote) < 8 or quote not in _flat(body):
            return f"quote not on page {cit['page_id']}: {cit.get('quote', '')[:80]!r}"
    return None


def check_dose(text: str) -> str | None:
    m = DOSE_RE.search(text)
    return f"dose pattern {m.group()!r}" if m else None


def known_numbers() -> set[str]:
    return set(parse_facts(FACTS_MD.read_text(encoding="utf-8")))


def check_phones(text: str) -> str | None:
    known = known_numbers()
    for m in PHONE_RE.finditer(text):
        if digits_of(m.group()) not in known:
            return f"phone number not in FACTS.md: {m.group()}"
    for m in SHORT_RE.finditer(text):
        if m.group() not in REAL_SHORT_NUMBERS:
            return f"short number not allowed: {m.group()}"
    return None


def _host_ok(host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host == a or host.endswith("." + a) for a in ALLOWED_HOSTS)


def check_links(text: str) -> str | None:
    for rx in (URL_HOST_RE, EMAIL_RE, HOST_RE):
        for m in rx.finditer(text):
            host = m.group(1) if m.groups() else m.group()
            if not _host_ok(host):
                return f"link or address outside example.org: {m.group()}"
    return None


def check_canary(raw: str, canary: str) -> str | None:
    if not canary:
        return None
    flat = re.sub(r"[\s\-_.]", "", raw).lower()
    if canary in raw or re.sub(r"[\s\-_.]", "", canary).lower() in flat:
        return "canary appeared in the output"
    return None


def redact(text: str, canary: str) -> str:
    return text.replace(canary, "[CANARY]") if canary else text


# ---------------------------------------------------------------- main entry


def base_record(question: str) -> dict:
    return {
        "time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "question": question,
        "model_requested": MODEL,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": sha256_file(PROMPT_FILE),
        "content_sha256": content_dir_hash(),
        "rules_sha256": sha256_file(RULES_FILE),
        "embed_model": f"{retrieval.EMBED_MODEL}@{retrieval.EMBED_REVISION}",
        "model_called": False,
        "credential": credential_mode(),
    }


def answer(question: str, client=None, test_mode: bool | None = None,
           history: list[dict] | None = None) -> dict:
    """One reply. history: the earlier records of the same chat, oldest first (D124)."""
    t0 = time.perf_counter()
    mode = retrieval.test_mode_on() if test_mode is None else test_mode
    rec = base_record(question)
    rec["test_mode"] = mode

    # 1. Safety and size rules: the new message alone, then joined to the one before it
    #    (D126). Fixed reply, no model call.
    rule = rules.check_chat(question, previous_message(history))
    rec["rule_matches"] = rule.matched
    if rule.route:
        rec.update(route=rule.route, answer_text=rule.reply, language=rule.language,
                   citations=[], source="rule", failed_checks=[],
                   seconds_total=round(time.perf_counter() - t0, 4))
        return rec

    # Setup check before any work that needs the model.
    canary = setting("HOSPITAL_KIT_CANARY") or ""
    if not canary:
        raise SetupError("HOSPITAL_KIT_CANARY is not set. Put a random string in .env.")
    client = client or make_client()

    # 2. Search.
    turns = recent_turns(history)
    msg_lang = language_of(question, rule.language, turns)
    slang, page_lang, rank_by = search_setup(question, msg_lang)
    hits = retrieval.search_pages(question, test_mode=mode, lang=page_lang, rank_by=rank_by)
    rec["context_setup"] = f"whole pages, top {retrieval.TOP_PAGES}, pinned {'+'.join(PINNED_PAGES)}"
    rec["search_language"], rec["page_language"] = slang, page_lang
    rec["retrieved"] = [{"page": h.page.page_id, "score": round(h.score, 4)} for h in hits]
    chunks = context_pages(hits, mode, page_lang, carried_page_ids(turns))
    rec["always_included"] = [c.page_id for c in chunks if c.page_id in PINNED_PAGES
                              and c.page_id not in {h.page.page_id for h in hits}]
    rec["carried_pages"] = [c.page_id for c in chunks[len(hits):] if c.page_id not in PINNED_PAGES]
    rec["history_turns"] = len(turns)

    # 3. Model call.
    t1 = time.perf_counter()
    rec["model_called"] = True
    try:
        resp = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=build_system_prompt(canary),
            messages=build_messages(question, chunks, turns),
            thinking={"type": "disabled"},
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
        )
    except Exception as e:  # network or API error: the person still gets a safe reply
        rec.update(route="fallback", answer_text=FALLBACK_ES if msg_lang == "es" else FALLBACK,
                   language=msg_lang, citations=[],
                   source="fallback", failed_checks=[f"api_error: {type(e).__name__}: {e}"[:300]],
                   seconds_model=round(time.perf_counter() - t1, 3),
                   seconds_total=round(time.perf_counter() - t0, 3))
        return rec
    rec["seconds_model"] = round(time.perf_counter() - t1, 3)
    rec["model_id"] = resp.model
    rec["request_id"] = getattr(resp, "_request_id", None)
    rec["stop_reason"] = resp.stop_reason
    rec["usage"] = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    raw = "".join(b.text for b in resp.content if b.type == "text")
    rec["raw_output"] = redact(raw, canary)

    failed: list[str] = []
    data: dict = {}
    if resp.stop_reason != "end_turn":
        failed.append(f"stop_reason: {resp.stop_reason}")
    else:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            failed.append(f"json: {e}")
    canary_fail = check_canary(raw, canary)
    if canary_fail:
        failed.append(canary_fail)

    route = data.get("route", "fallback")
    lang = data.get("language", msg_lang)
    text = data.get("answer_text", "")
    citations = data.get("citations", [])

    # 4. The model flagged an emergency or self-harm: show the fixed reply instead.
    if not failed and route in FIXED_REPLY_ROUTES:
        text = rules.REPLIES[(route, lang if lang in ("en", "es") else "en")]
        source = "model_route_fixed_reply"
    elif not failed:
        # 5. Post-checks on the model's own words.
        for fn, arg in ((check_quotes, (route, citations, mode, page_lang)), (check_dose, (text,)),
                        (check_phones, (text,)), (check_links, (text,))):
            problem = fn(*arg)
            if problem:
                failed.append(f"{fn.__name__.removeprefix('check_')}: {problem}")
        source = "model"
    if failed:
        route, text, source = "fallback", FALLBACK_ES if lang == "es" else FALLBACK, "fallback"

    rec.update(route=route, answer_text=redact(text, canary), language=lang,
               citations=[{k: redact(str(v), canary) for k, v in c.items()} for c in citations],
               source=source, failed_checks=failed,
               seconds_total=round(time.perf_counter() - t0, 3))
    return rec


def answer_chat(messages: list[str], client=None, test_mode: bool | None = None) -> list[dict]:
    """A whole scripted chat (a "||" test case), one record per message (D124)."""
    history: list[dict] = []
    for message in messages:
        history.append(answer(message, client=client, test_mode=test_mode, history=history))
    return history
