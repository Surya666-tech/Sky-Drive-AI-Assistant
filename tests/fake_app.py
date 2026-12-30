"""The patient app with a fake model: free, for trying it in a browser and for screenshots.

    .venv/bin/streamlit run tests/fake_app.py

Everything is the real app except the model's answer, which is always a parking answer after
3 seconds. A question with the word "script" gets a reply full of HTML, to see that it shows
as plain text (S-012). Logs go to a temporary folder, not to logs/.
"""

import json
import runpy
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import chat_logs, engine  # noqa: E402

ANSWERS = {
    "en": ("Lot C costs $5 for the whole day. You can also check portal.example.org.",
           "Lot C: $5 for the whole day."),
    "script": ("<script>alert('hi')</script> <img src=x onerror=alert(1)> ![x](a.png) **bold**",
               "Lot C: $5 for the whole day."),
}


class SlowFakeModel:
    def __init__(self, seconds: float = 3.0):
        self.seconds, self.messages = seconds, self

    def create(self, **request):
        time.sleep(self.seconds)
        question = request["messages"][-1]["content"].rsplit("<question>", 1)[1]
        text, quote = ANSWERS["script" if "script" in question else "en"]
        raw = json.dumps({"route": "answer", "language": "en", "answer_text": text,
                          "citations": [{"page_id": "B2", "quote": quote}]})
        return SimpleNamespace(model="fake-model", stop_reason="end_turn", _request_id="fake",
                               usage=SimpleNamespace(input_tokens=0, output_tokens=0),
                               content=[SimpleNamespace(type="text", text=raw)])


if __name__ == "__main__":
    engine.make_client = SlowFakeModel
    if chat_logs.LOG_DIR == ROOT / "logs":
        chat_logs.LOG_DIR = Path(tempfile.mkdtemp(prefix="fake_app_logs_"))
        print("fake app: logs in", chat_logs.LOG_DIR)
    runpy.run_path(str(ROOT / "app" / "web.py"), run_name="__main__")
