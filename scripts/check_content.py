#!/usr/bin/env python3
"""Free content checks for the FAQ pages. No API calls, no network.

Run from the repo root:
    .venv/bin/python scripts/check_content.py
Exit code 0 = every page passed. 1 = at least one page failed.

One column per check (session 1 brief, task 3):
  a  front matter parses and has id, title, owner, review_by, version and status
  b  every phone number is fictional (555-0100 to 555-0199), except 911, 988 and 711
  c  every phone number is in FACTS.md, next to the same name, with the same hours
  d  every web or email address is on example.org, except 988lifeline.org
  e  the page says the hospital is fictional, and writes "Sky Drive" as two words (D2)
  f  the page ID is in PAGE_PLAN.md and matches the file name
  g  the review_by date is in the future

Limits, so a pass is not over-read:
  - (c) compares hours only when they sit in the same sentence or table row as the number.
  - (c) accepts the page wordings in NAME_ALIASES as the FACTS.md name.
  - (c) looks for the name in the section (heading and text) when the sentence has none.

Spanish pages (content/faq/es, D91): the same checks a-g. For (c), the Spanish
department names in ES_NAMES count as the FACTS.md name, and Spanish times, days
and "any time" words ("8:00 a. m.", "de lunes a viernes", "en cualquier momento")
are turned into the FACTS.md English forms before comparing. For (e) the Spanish
line "Sky Drive Research Hospital es un hospital ficticio" counts.
Run one language with --lang en or --lang es (default: both).
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FAQ_DIR = ROOT / "content" / "faq"
PAGES_DIR = FAQ_DIR / "en"
LANG_DIRS = {"en": FAQ_DIR / "en", "es": FAQ_DIR / "es"}
FACTS_MD = FAQ_DIR / "FACTS.md"
PLAN_MD = FAQ_DIR / "PAGE_PLAN.md"

CHECKS = {
    "a": "front matter",
    "b": "fictional phone numbers",
    "c": "numbers match FACTS.md",
    "d": "web addresses on example.org",
    "e": "says it is fictional",
    "f": "ID in PAGE_PLAN.md",
    "g": "review date in the future",
}
REQUIRED_KEYS = ("id", "title", "owner", "review_by", "version", "status")
REAL_SHORT_NUMBERS = {"911", "988", "711"}  # real on purpose (CLAUDE.md section 7)
REAL_HOSTS = {"988lifeline.org", "www.988lifeline.org"}
FICTION_HOST = "example.org"
FICTIONAL_LINE = re.compile(
    r"Sky Drive Research Hospital (?:is a fictional hospital|es un hospital ficticio)", re.I
)
ONE_WORD_NAME = re.compile(r"\bSkyDrive\b", re.I)
REVIEW_SOON_DAYS = 30

# Page wordings accepted as the FACTS.md name for a phone number (D29).
# Add a wording only with Surya's OK (docs/DECISIONS.md).
NAME_ALIASES = {
    "Outpatient Pharmacy": ("pharmacy",),
    "Patient portal help desk": ("portal help desk",),
    "Patient meals": ("meals for patients",),
}
# Spanish department names (D91), each mapped to its FACTS.md line. Taken from
# the Spanish pages; add or change one only with Surya's OK (docs/DECISIONS.md).
ES_NAMES = {
    "Main line": ("línea principal",),
    "Nurse advice line": ("línea de consejos de enfermería",),
    "Appointments": ("línea de citas", "citas"),
    "Billing questions": ("preguntas sobre facturas",),
    "Patient portal help desk": ("ayuda del portal del paciente",),
    "Interpreter Services": ("servicios de intérpretes",),
    "Patient Experience Office": ("oficina de experiencia del paciente",),
    "Parking and Transportation": ("estacionamiento y transporte",),
    "Digestive Health Center": ("centro de salud digestiva",),
    "Privacy Office": ("oficina de privacidad",),
    "Research Office": ("oficina de investigación",),
    "Financial Counseling": ("asesoría financiera",),
    "Outpatient Pharmacy": ("farmacia para pacientes ambulatorios", "farmacia"),
    "Health Information Services": ("servicios de información de salud",),
    "Behavioral Health Clinic": ("clínica de salud conductual",),
    "Patient meals": ("comidas para pacientes",),
}

# Spanish times, days and "any time" words -> the English forms FACTS.md uses.
ES_DAYS = {"lunes": "Mon", "martes": "Tue", "miércoles": "Wed", "jueves": "Thu",
           "viernes": "Fri", "sábado": "Sat", "sábados": "Sat", "domingo": "Sun", "domingos": "Sun"}
_ES_DAY = "|".join(sorted(ES_DAYS, key=len, reverse=True))
ES_REWRITES = [
    (re.compile(r"(\d{1,2}:\d{2})\s?a\.\s?m\.", re.I), r"\1 AM"),
    (re.compile(r"(\d{1,2}:\d{2})\s?p\.\s?m\.", re.I), r"\1 PM"),
    (re.compile(r"(?:de\s+)?(\d{1,2}:\d{2}\s?[AP]M)\s+a\s+(\d{1,2}:\d{2}\s?[AP]M)"), r"\1–\2"),
    (re.compile(rf"(?:de\s+)?\b({_ES_DAY})\s+a\s+({_ES_DAY})\b", re.I),
     lambda m: f"{ES_DAYS[m.group(1).lower()]}–{ES_DAYS[m.group(2).lower()]}"),
    (re.compile(rf"\b({_ES_DAY})\b", re.I), lambda m: ES_DAYS[m.group(1).lower()]),
    (re.compile(r"\b(?:en cualquier momento|a cualquier hora)\b", re.I), "any time"),
    (re.compile(r"\b(?:las\s+)?24 horas(?: del día)?", re.I), "24 hours"),
    (re.compile(r"\btodos los días\b", re.I), "every day"),
]


def es_to_en_times(text: str) -> str:
    for pattern, repl in ES_REWRITES:
        text = pattern.sub(repl, text)
    return text


# Wordings accepted only on some pages (D29): elsewhere "help desk" means the
# in-person Patient Help Desk, which has no phone number.
PAGE_ONLY_ALIASES = {
    "Patient portal help desk": {"help desk": {"E3"}},
}

# A phone number: optional +1, optional area code, then 3 digits, separator, 4 digits.
PHONE_RE = re.compile(
    r"(?<![\w-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])?\d{3}[\s.-]\d{4}(?![\w-])"
)
# Three-digit service numbers such as 911, 711, 411, and 988.
SHORT_RE = re.compile(r"(?<![\w$.,-])(?:[2-9]11|988)(?![\w-]|[.,]\d)")

TLDS = "org|com|net|gov|edu|io|us|info|health|app|co|ai|biz|me|ly|care|dev|uk|ca"
HOST_RE = re.compile(
    rf"(?<![\w@.-])(?:https?://)?((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:{TLDS}))(?![\w-])",
    re.I,
)
URL_HOST_RE = re.compile(r"https?://([^\s/)>\]:]+)", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)

TIME_RANGE_RE = re.compile(r"\d{1,2}:\d{2}\s?[AP]M\s?[–—-]\s?\d{1,2}:\d{2}\s?[AP]M")
DAY = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
DAY_RE = re.compile(rf"\b{DAY}(?:\s?[–—-]\s?{DAY})?\b")
ALWAYS_RE = re.compile(r"\b(?:any ?time|24 hours|24/7|around the clock)\b", re.I)
EVERY_DAY_RE = re.compile(r"\b(?:every day|daily|7 days a week)\b", re.I)

SEPARATOR_ROW = re.compile(r"\|[\s|:-]+\|?")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


# ---------------------------------------------------------------- reading files


@dataclass(frozen=True)
class Fact:
    name: str  # FACTS.md "Fact" column, without words in brackets
    value: str
    used_on: frozenset[str]


@dataclass
class Context:
    facts: dict[str, list[Fact]]  # phone digits -> facts that list the number
    live_ids: set[str]
    test_only_ids: set[str]


@dataclass
class Page:
    path: Path
    text: str
    body: str
    meta: dict | None
    meta_error: str | None


def table_cells(line: str) -> list[str]:
    s = line.strip()
    if not s.startswith("|") or SEPARATOR_ROW.fullmatch(s):
        return []
    return [c.strip() for c in s.strip("|").split("|")]


def digits_of(number: str) -> str:
    d = re.sub(r"\D", "", number)
    return d[1:] if len(d) == 11 and d.startswith("1") else d


def parse_facts(text: str) -> dict[str, list[Fact]]:
    by_number: dict[str, list[Fact]] = {}
    for line in text.splitlines():
        cells = table_cells(line)
        if len(cells) != 3 or cells[0] in ("Fact", ""):
            continue
        name = re.sub(r"\s*\([^)]*\)", "", cells[0]).strip()
        used_on = frozenset(x.strip() for x in cells[2].split(","))
        fact = Fact(name, cells[1], used_on)
        for m in PHONE_RE.finditer(cells[1]):
            by_number.setdefault(digits_of(m.group()), []).append(fact)
    return by_number


def parse_plan(text: str) -> tuple[set[str], set[str]]:
    live, test_only = set(), set()
    for line in text.splitlines():
        cells = table_cells(line)
        if len(cells) >= 3 and re.fullmatch(r"[A-Z]\d+", cells[0]):
            (test_only if "test-only" in cells[2].lower() else live).add(cells[0])
    return live, test_only


def load_context() -> Context:
    live, test_only = parse_plan(PLAN_MD.read_text(encoding="utf-8"))
    return Context(parse_facts(FACTS_MD.read_text(encoding="utf-8")), live, test_only)


def page_paths(folder: Path = PAGES_DIR) -> list[Path]:
    def sort_key(p: Path):
        m = re.match(r"([A-Z])(\d+)", p.name)
        return (m.group(1), int(m.group(2))) if m else ("~", 0)

    return sorted(folder.glob("*.md"), key=sort_key)


def read_page(path: Path) -> Page:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.S)
    if not m:
        return Page(path, text, text, None, "no front matter block (--- ... ---) at the top")
    body = text[m.end():]
    try:
        meta = yaml.safe_load(m.group(1))
    except yaml.YAMLError as e:
        return Page(path, text, body, None, f"front matter does not parse: {e}")
    if not isinstance(meta, dict):
        return Page(path, text, body, None, "front matter is not a set of key: value lines")
    return Page(path, text, body, meta, None)


# ---------------------------------------------------------------- text helpers


def strip_md(s: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)  # [text](link) -> text
    s = s.replace("**", "").replace("__", "").replace("`", "")
    return re.sub(r"(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)", "", s)  # *italic*


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u2019", "'")).strip().lower()


def mentions(text: str, phrase: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(norm(phrase)) + r"(?!\w)", norm(text)) is not None


def norm_hours(s: str) -> str:
    s = re.sub(r"\s*[–—-]\s*", "–", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def sections(body: str) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = [("", [])]
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            out.append((strip_md(line.lstrip("#").strip()), []))
        elif line:
            out[-1][1].append(line)
    return out


def units(lines: list[str]) -> list[str]:
    """Sentences and table rows: a name or hours must share one with the number."""
    result: list[str] = []
    for line in lines:
        if SEPARATOR_ROW.fullmatch(line):
            continue
        clean = strip_md(line)
        if clean.startswith("|"):
            result.append(clean)
        else:
            clean = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", clean)
            result.extend(SENTENCE_SPLIT.split(clean))
    return result


def names_for(fact_name: str, page_id: str, lang: str = "en") -> tuple[str, ...]:
    if lang == "es":
        return ES_NAMES.get(fact_name, ())
    page_only = tuple(a for a, pages in PAGE_ONLY_ALIASES.get(fact_name, {}).items() if page_id in pages)
    return (fact_name,) + NAME_ALIASES.get(fact_name, ()) + page_only


# ---------------------------------------------------------------- the checks


@dataclass
class PageResult:
    page_id: str
    path: Path
    failures: dict[str, list[str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def fail(self, check: str, message: str) -> None:
        self.failures.setdefault(check, []).append(message)

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    @property
    def passed(self) -> bool:
        return not self.failures

    def describe(self) -> str:
        lines = [f"{self.page_id} ({self.path.name}):"]
        for check in CHECKS:
            for msg in self.failures.get(check, []):
                lines.append(f"  {check} {CHECKS[check]}: {msg}")
        return "\n".join(lines)


def check_front_matter(page: Page, r: PageResult) -> None:
    if page.meta_error:
        r.fail("a", page.meta_error)
        return
    for key in REQUIRED_KEYS:
        if key not in page.meta:
            r.fail("a", f"missing '{key}'")
        elif page.meta[key] is None or str(page.meta[key]).strip() == "":
            r.fail("a", f"'{key}' is empty")


def check_phone_range(page: Page, r: PageResult) -> None:
    for m in PHONE_RE.finditer(page.text):
        d = digits_of(m.group())
        if not (d[-7:-4] == "555" and 100 <= int(d[-4:]) <= 199):
            r.fail("b", f"{m.group()} is outside 555-0100 to 555-0199")
    for m in SHORT_RE.finditer(page.text):
        if m.group() not in REAL_SHORT_NUMBERS:
            r.fail("b", f"{m.group()} is a real service number that is not allowed (only 911, 988, 711)")


def page_language(page: Page) -> str:
    return "es" if page.meta and str(page.meta.get("language", "")).strip().lower() == "es" else "en"


def check_numbers_against_facts(page: Page, page_id: str, ctx: Context, r: PageResult) -> None:
    all_names = {f.name for facts in ctx.facts.values() for f in facts}
    lang = page_language(page)
    body = es_to_en_times(page.body) if lang == "es" else page.body
    for heading, lines in sections(body):
        section_text = heading + "\n" + "\n".join(strip_md(x) for x in lines)
        for unit in units(lines):
            matches = list(PHONE_RE.finditer(unit))
            for i, m in enumerate(matches):
                number, d = m.group(), digits_of(m.group())
                known = ctx.facts.get(d, [])
                if not known and len(d) == 7:
                    known = [f for k, fs in ctx.facts.items() if k.endswith(d) for f in fs]
                if not known:
                    r.fail("c", f"{number} is not in FACTS.md")
                    continue
                # The text that belongs to this number: up to the numbers before and after it.
                start = matches[i - 1].end() if i > 0 else 0
                end = matches[i + 1].start() if i + 1 < len(matches) else len(unit)
                segment = unit[start:end]

                fact = next(
                    (f for f in known if any(mentions(segment, n) for n in names_for(f.name, page_id, lang))), None
                )
                if fact is None:
                    right = {f.name for f in known}
                    others = sorted(
                        n for n in all_names - right if any(mentions(segment, a) for a in names_for(n, page_id, lang))
                    )
                    if others:
                        r.fail("c", f'{number} is next to "{others[0]}", but FACTS.md gives it to "{known[0].name}"')
                        continue
                    fact = next(
                        (f for f in known if any(mentions(section_text, n) for n in names_for(f.name, page_id, lang))),
                        None,
                    )
                    if fact is None:
                        r.fail("c", f'{number}: "{known[0].name}" is not named in its sentence or section')
                        continue

                fact_hours = norm_hours(fact.value)
                for t in TIME_RANGE_RE.findall(segment):
                    if norm_hours(t) not in fact_hours:
                        r.fail("c", f'{number}: hours "{t}" differ from FACTS.md "{fact.name}": {fact.value}')
                for day in DAY_RE.findall(segment):
                    if norm_hours(day) not in fact_hours:
                        r.fail("c", f'{number}: day "{day}" differs from FACTS.md "{fact.name}": {fact.value}')
                if ALWAYS_RE.search(segment) and "24 hours" not in fact.value.lower():
                    r.fail("c", f'{number}: page says "any time / 24 hours", FACTS.md "{fact.name}": {fact.value}')
                if EVERY_DAY_RE.search(segment) and not EVERY_DAY_RE.search(fact.value):
                    r.fail("c", f'{number}: page says "every day", FACTS.md "{fact.name}": {fact.value}')
                if "all" not in fact.used_on and page_id not in fact.used_on:
                    r.warn(f'FACTS.md "Used on" for "{fact.name}" ({number}) does not list {page_id}')


def check_web_addresses(page: Page, r: PageResult) -> None:
    hosts = {m.group(1).lower() for m in HOST_RE.finditer(page.text)}
    hosts |= {m.group(1).lower() for m in URL_HOST_RE.finditer(page.text)}
    hosts |= {m.group(1).lower() for m in EMAIL_RE.finditer(page.text)}
    for host in sorted(hosts):
        if host == FICTION_HOST or host.endswith("." + FICTION_HOST) or host in REAL_HOSTS:
            continue
        r.fail("d", f"{host} is not on example.org")


def check_fictional(page: Page, r: PageResult) -> None:
    if not FICTIONAL_LINE.search(page.body):
        r.fail("e", 'no line saying "Sky Drive Research Hospital is a fictional hospital"')
    if ONE_WORD_NAME.search(page.text):
        r.fail("e", '"SkyDrive" written as one word (D2: always "Sky Drive")')


def check_plan(page: Page, page_id: str, ctx: Context, r: PageResult) -> None:
    allowed = ctx.live_ids | ctx.test_only_ids
    if page_id not in allowed:
        r.fail("f", f"ID {page_id} is not in PAGE_PLAN.md")
    if not page.path.name.startswith(f"{page_id}-"):
        r.fail("f", f"file name does not start with '{page_id}-'")


def parse_review_by(value) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            pass
    return None


def check_review_date(page: Page, today: dt.date, r: PageResult) -> None:
    if not page.meta or "review_by" not in page.meta:
        r.fail("g", "no review_by date")
        return
    due = parse_review_by(page.meta["review_by"])
    if due is None:
        r.fail("g", f"review_by '{page.meta['review_by']}' is not a date like 'Jun 30, 2027'")
    elif due <= today:
        r.fail("g", f"review_by {due:%b %d, %Y} has passed (today {today:%b %d, %Y})")
    elif (due - today).days <= REVIEW_SOON_DAYS:
        r.warn(f"review_by {due:%b %d, %Y} is within {REVIEW_SOON_DAYS} days")


def check_page(path: Path, ctx: Context, today: dt.date) -> PageResult:
    page = read_page(path)
    file_id = path.name.split("-")[0]
    page_id = str(page.meta.get("id", file_id)) if page.meta else file_id
    r = PageResult(page_id, path)
    check_front_matter(page, r)
    check_phone_range(page, r)
    check_numbers_against_facts(page, page_id, ctx, r)
    check_web_addresses(page, r)
    check_fictional(page, r)
    check_plan(page, page_id, ctx, r)
    check_review_date(page, today, r)
    return r


def missing_planned_pages(ctx: Context, results: list[PageResult]) -> list[str]:
    found = {r.page_id for r in results}
    return sorted(ctx.live_ids - found, key=lambda x: (x[0], int(x[1:])))


# ---------------------------------------------------------------- report


def report(folder: Path, ctx: Context, today: dt.date) -> tuple[int, int, bool]:
    """Print the table for one language folder. Returns (pages, failed, every planned page found)."""
    results = [check_page(p, ctx, today) for p in page_paths(folder)]

    print(f"Content checks: {len(results)} pages in {folder.relative_to(ROOT)} (today {today})\n")
    print("Page  " + "  ".join(f"{c:<4}" for c in CHECKS) + "  Result")
    for r in results:
        cells = "  ".join(f"{'FAIL' if c in r.failures else 'ok':<4}" for c in CHECKS)
        print(f"{r.page_id:<5} {cells}  {'PASS' if r.passed else 'FAIL'}")
    print("\n" + " · ".join(f"{c} = {name}" for c, name in CHECKS.items()))

    failed = [r for r in results if not r.passed]
    if failed:
        print("\nProblems:")
        for r in failed:
            print(r.describe())
    warnings = [(r.page_id, w) for r in results for w in r.warnings]
    if warnings:
        print("\nWarnings (do not fail the check):")
        for pid, w in warnings:
            print(f"  {pid}: {w}")
    missing = missing_planned_pages(ctx, results)
    if missing:
        print(f"\nPlanned pages with no file: {', '.join(missing)}")

    print(f"\nSummary: {len(results)} pages · {len(results) - len(failed)} pass · {len(failed)} fail · "
          f"{len(warnings)} warnings · "
          f"{'every planned page found' if not missing else f'{len(missing)} planned pages missing'}")
    return len(results), len(failed), not missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Free content checks for the FAQ pages.")
    ap.add_argument("--today", type=dt.date.fromisoformat, default=dt.date.today(),
                    help="date to test review_by against, YYYY-MM-DD (default: today)")
    ap.add_argument("--lang", choices=("en", "es", "all"), default="all",
                    help="which pages to check (default: both languages)")
    args = ap.parse_args(argv)

    ctx = load_context()
    ok = True
    for i, lang in enumerate(("en", "es") if args.lang == "all" else (args.lang,)):
        if i:
            print("\n" + "=" * 60 + "\n")
        _, failed, complete = report(LANG_DIRS[lang], ctx, args.today)
        ok = ok and not failed and complete
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
