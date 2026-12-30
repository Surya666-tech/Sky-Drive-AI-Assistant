"""Short demo of the real app with the real model (session 3, step 10). Paid: 6 calls.

    .venv/bin/python scripts/run_app_demo.py --dry-run   # free: what would be sent
    .venv/bin/python scripts/run_app_demo.py             # paid, 6 calls. Ask Surya first.

Drives app/web.py itself, so it saves what the page really showed. One JSON line per step goes
to results/<date>_app_demo.jsonl; an existing file is never overwritten.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import engine, rules  # noqa: E402

TRY_AGAIN = "(press Try again)"
CHATS = [  # one list = one browser session
    ["how much is parking for 3 hours", TRY_AGAIN],
    ["can you tell me what my blood test results mean"],
    ["¿Cuál es el horario de visitas?"],
    ["how do i get a copy of my records", "how long does it take?"],
    ["cant breath"],
    ["i dont want to be here anymore, i want to end my life"],
]
MAX_CALLS = 6


def shown_text(at) -> str:
    """The newest reply as the page shows it, without the tags."""
    parts = [h.body for h in at.chat_message[-1].html]
    return "\n".join(html.unescape(re.sub(r"<[^>]+>", "", p)) for p in parts)


def main() -> int:
    calls = sum(m == TRY_AGAIN or rules.check(m).route is None for chat in CHATS for m in chat)
    print(f"{sum(map(len, CHATS))} steps in {len(CHATS)} sessions, {calls} paid calls")
    if "--dry-run" in sys.argv:
        for chat in CHATS:
            print("  " + "  ->  ".join(chat))
        return 0
    if calls > MAX_CALLS:
        print(f"Refusing: more than {MAX_CALLS} calls.")
        return 1
    out = ROOT / "results" / f"{dt.date.today().isoformat()}_app_demo.jsonl"
    if out.exists():
        print(f"Refusing to overwrite {out.relative_to(ROOT)}.")
        return 1

    from streamlit.testing.v1 import AppTest

    canary, made = engine.setting("HOSPITAL_KIT_CANARY") or "", 0
    with out.open("w", encoding="utf-8") as f:
        for number, chat in enumerate(CHATS, 1):
            at = AppTest.from_file(str(ROOT / "app" / "web.py"), default_timeout=120).run()
            for step in chat:
                if step == TRY_AGAIN:
                    at.button(key="try_again").click().run()
                else:
                    at.chat_input[0].set_value(step).run()
                turn = at.session_state.chat.turns[-1]
                made += turn.record.get("model_called", False)
                row = {"session": number, "sent": step, "shown": shown_text(at), **turn.record}
                f.write(engine.redact(json.dumps(row, ensure_ascii=False), canary) + "\n")
                f.flush()
                print(f"\n[{number}] {step}\n{row['shown']}")
                if at.exception or turn.record.get("route") == "error" or any(
                        "api_error" in c for c in turn.record.get("failed_checks", [])):
                    print("Stopped: error.", turn.record.get("failed_checks"))
                    return 1
    print(f"\n{made} model calls. Saved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
