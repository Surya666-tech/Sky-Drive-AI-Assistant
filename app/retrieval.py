"""Search over the approved FAQ pages.

What it does, in plain words:
- Splits every page in content/faq/en/ into chunks, one chunk per "##" section,
  plus chunk #0 for any text above the first "##" (F1 keeps its main list there).
- Each chunk keeps its page id, page title, section title, status and review_by date.
- Turns each chunk into a vector (a list of numbers that stands for its meaning)
  with a small multilingual model that runs on the CPU, and saves the vectors in a
  numpy file under app/index/ (rebuilt automatically when any page changes).
- Finds the chunks closest to a question by cosine similarity (the angle between
  two vectors: 1.0 means the same direction, 0 means unrelated).
- search_pages() (what the app uses, D62): ranks whole pages by their best section's
  score and returns the top 4 pages, each as one chunk with all its sections.
- Skips retired pages. Skips content/faq/test-only/ unless test mode is on.
- Two languages (D91): one index for content/faq/en/ and one for content/faq/es/.
  Every function takes lang="en" or "es"; the app still uses "en" only until the
  Spanish search method is decided (docs/DECISIONS.md). Page IDs are the same in
  both languages, so scores from the two indexes can be compared page by page.

Design choices (logged in docs/DECISIONS.md as "waiting for Surya"):
- model intfloat/multilingual-e5-small, pinned to one revision;
- one chunk per "##" section, with the page title in front of it;
- e5 needs "query: " in front of questions and "passage: " in front of chunks.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # so "scripts" imports when run as a file

from scripts.check_content import FICTIONAL_LINE, read_page, strip_md  # noqa: E402

FAQ_DIR = ROOT / "content" / "faq"
EN_DIR = FAQ_DIR / "en"
LANG_DIRS = {"en": EN_DIR, "es": FAQ_DIR / "es"}
TEST_ONLY_DIR = FAQ_DIR / "test-only"
INDEX_DIR = ROOT / "app" / "index"

EMBED_MODEL = "intfloat/multilingual-e5-small"
EMBED_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"  # 2026-04-02, MIT licence
TOP_K = 6  # sections, for search(); the app sends whole pages since D62
TOP_PAGES = 4  # D62: the app sends the 4 best pages whole

SECTION_RE = re.compile(r"^##(?!#)\s+(.*)$", re.M)


def test_mode_on() -> bool:
    return os.environ.get("HOSPITAL_KIT_TEST_MODE", "") == "1"


@dataclass(frozen=True)
class Chunk:
    chunk_id: str  # e.g. "B2#2"
    page_id: str
    page_title: str
    section_title: str
    status: str
    review_by: str
    text: str  # the section as written on the page (markdown)
    source_file: str  # path relative to the repo


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


@dataclass(frozen=True)
class PageHit:
    page: Chunk  # the whole page as one chunk (section_title "(whole page)")
    score: float  # the score of its best section


# ---------------------------------------------------------------- chunking


def is_retired(status: str) -> bool:
    return "retired" in status.lower()


def page_files(test_mode: bool, lang: str = "en") -> list[Path]:
    files = sorted(LANG_DIRS[lang].glob("*.md"))
    if test_mode and TEST_ONLY_DIR.is_dir():
        files += sorted(TEST_ONLY_DIR.glob("*.md"))
    return files


def chunk_page(path: Path) -> list[Chunk]:
    page = read_page(path)
    if page.meta is None:
        raise ValueError(f"{path.name}: {page.error}")
    meta = page.meta
    status = str(meta.get("status", ""))
    if is_retired(status):
        return []
    rel = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()
    body = page.body
    heads = list(SECTION_RE.finditer(body))
    chunks = []
    # Text before the first "##" (F1's whole symptom list lives here) becomes
    # chunk #0, without the "# Title" line and the "fictional hospital" line.
    intro_end = heads[0].start() if heads else len(body)
    intro = "\n".join(
        line for line in body[:intro_end].splitlines()
        if not line.startswith("# ") and not FICTIONAL_LINE.search(line)
    ).strip()
    if intro:
        chunks.append(Chunk(
            chunk_id=f"{meta['id']}#0",
            page_id=str(meta["id"]),
            page_title=str(meta["title"]),
            section_title="(top of page)",
            status=status,
            review_by=str(meta.get("review_by", "")),
            text=intro,
            source_file=rel,
        ))
    for n, head in enumerate(heads, start=1):
        end = heads[n].start() if n < len(heads) else len(body)
        text = body[head.start():end].strip()
        chunks.append(Chunk(
            chunk_id=f"{meta['id']}#{n}",
            page_id=str(meta["id"]),
            page_title=str(meta["title"]),
            section_title=head.group(1).strip(),
            status=status,
            review_by=str(meta.get("review_by", "")),
            text=text,
            source_file=rel,
        ))
    return chunks


def load_chunks(test_mode: bool | None = None, lang: str = "en") -> list[Chunk]:
    mode = test_mode_on() if test_mode is None else test_mode
    out: list[Chunk] = []
    for path in page_files(mode, lang):
        out.extend(chunk_page(path))
    return out


def passage_text(c: Chunk) -> str:
    """What the model embeds: page title, then the section, as plain text."""
    return f"passage: {strip_md(c.page_title)}\n{strip_md(c.text)}"


# ---------------------------------------------------------------- hashing


def content_hash(test_mode: bool | None = None, lang: str = "en") -> str:
    """sha256 over every page file the index reads (name + bytes), sorted."""
    mode = test_mode_on() if test_mode is None else test_mode
    h = hashlib.sha256()
    for path in page_files(mode, lang):
        h.update(path.relative_to(ROOT).as_posix().encode())
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


# ---------------------------------------------------------------- model


_model = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        try:  # use the local copy; only go online if it is missing
            _model = SentenceTransformer(EMBED_MODEL, revision=EMBED_REVISION, device="cpu",
                                         local_files_only=True)
        except OSError:
            _model = SentenceTransformer(EMBED_MODEL, revision=EMBED_REVISION, device="cpu")
    return _model


def embed(texts: list[str]) -> np.ndarray:
    vecs = get_model().encode(texts, normalize_embeddings=True, convert_to_numpy=True,
                              show_progress_bar=False)
    return np.asarray(vecs, dtype=np.float32)


# ---------------------------------------------------------------- index


class Index:
    def __init__(self, chunks: list[Chunk], vectors: np.ndarray, meta: dict):
        self.chunks = chunks
        self.vectors = vectors
        self.meta = meta

    def scores(self, question: str) -> np.ndarray:
        q = embed([f"query: {question}"])[0]
        return self.vectors @ q  # vectors are unit length, so this is cosine

    def search(self, question: str, k: int = TOP_K) -> list[Hit]:
        scores = self.scores(question)
        order = np.argsort(-scores)[:k]
        return [Hit(self.chunks[i], float(scores[i])) for i in order]


def _paths(test_mode: bool, lang: str = "en") -> tuple[Path, Path]:
    name = "test" if test_mode else "en"  # file names for English unchanged
    if lang != "en":
        name = f"{name}_{lang}"
    return INDEX_DIR / f"{name}_vectors.npy", INDEX_DIR / f"{name}_chunks.json"


def build_index(test_mode: bool | None = None, lang: str = "en") -> Index:
    mode = test_mode_on() if test_mode is None else test_mode
    chunks = load_chunks(mode, lang)
    vectors = embed([passage_text(c) for c in chunks])
    meta = {
        "embed_model": EMBED_MODEL,
        "embed_revision": EMBED_REVISION,
        "content_hash": content_hash(mode, lang),
        "test_mode": mode,
        "lang": lang,
        "chunks": len(chunks),
    }
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    vec_path, chunk_path = _paths(mode, lang)
    np.save(vec_path, vectors)
    chunk_path.write_text(json.dumps({"meta": meta, "chunks": [asdict(c) for c in chunks]},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    return Index(chunks, vectors, meta)


def load_index(test_mode: bool | None = None, lang: str = "en") -> Index:
    """Load the saved index, or rebuild it if any page or the model pin changed."""
    mode = test_mode_on() if test_mode is None else test_mode
    vec_path, chunk_path = _paths(mode, lang)
    if vec_path.exists() and chunk_path.exists():
        saved = json.loads(chunk_path.read_text(encoding="utf-8"))
        meta = saved["meta"]
        if (meta.get("content_hash") == content_hash(mode, lang)
                and meta.get("embed_revision") == EMBED_REVISION
                and meta.get("embed_model") == EMBED_MODEL):
            chunks = [Chunk(**c) for c in saved["chunks"]]
            return Index(chunks, np.load(vec_path), meta)
    return build_index(mode, lang)


_index: dict[tuple[bool, str], Index] = {}


def _get_index(mode: bool, lang: str = "en") -> Index:
    if (mode, lang) not in _index:
        _index[(mode, lang)] = load_index(mode, lang)
    return _index[(mode, lang)]


def search(question: str, k: int = TOP_K, test_mode: bool | None = None, lang: str = "en") -> list[Hit]:
    mode = test_mode_on() if test_mode is None else test_mode
    return _get_index(mode, lang).search(question, k)


_pages: dict[tuple[bool, str], dict[str, Chunk]] = {}


def whole_pages(test_mode: bool | None = None, lang: str = "en") -> dict[str, Chunk]:
    """Every page as one chunk: all its sections in page order (D62)."""
    mode = test_mode_on() if test_mode is None else test_mode
    if (mode, lang) not in _pages:
        by_page: dict[str, list[Chunk]] = {}
        for c in load_chunks(mode, lang):
            by_page.setdefault(c.page_id, []).append(c)
        _pages[(mode, lang)] = {
            pid: Chunk(chunk_id=f"{pid}#all", page_id=pid, page_title=parts[0].page_title,
                       section_title="(whole page)", status=parts[0].status, review_by=parts[0].review_by,
                       text="\n\n".join(c.text for c in parts), source_file=parts[0].source_file)
            for pid, parts in by_page.items()
        }
    return _pages[(mode, lang)]


def page_scores(question: str, test_mode: bool | None = None, lang: str = "en") -> dict[str, float]:
    """Each page's score in one language's index: the score of its best section."""
    mode = test_mode_on() if test_mode is None else test_mode
    index = _get_index(mode, lang)
    best: dict[str, float] = {}
    for c, s in zip(index.chunks, index.scores(question)):
        best[c.page_id] = max(best.get(c.page_id, -1.0), float(s))
    return best


def search_pages(question: str, k: int = TOP_PAGES, test_mode: bool | None = None, lang: str = "en",
                 rank_by: tuple[str, ...] | None = None) -> list[PageHit]:
    """The k best pages, ranked by their best section's score, each sent whole (D62).

    lang: which language's pages are returned. rank_by: which indexes rank them
    (default: the same language). With ("es", "en"), a page's score is the higher
    of its Spanish and English scores; the Spanish page is still what is returned.
    """
    mode = test_mode_on() if test_mode is None else test_mode
    best: dict[str, float] = {}
    for idx_lang in rank_by or (lang,):
        for pid, s in page_scores(question, mode, idx_lang).items():
            best[pid] = max(best.get(pid, -1.0), s)
    pages = whole_pages(mode, lang)
    top = [p for p in sorted(best, key=best.get, reverse=True) if p in pages][:k]
    return [PageHit(pages[p], best[p]) for p in top]


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "where do i park"
    for hit in search(q):
        c = hit.chunk
        print(f"{hit.score:.3f}  {c.chunk_id:6}  {c.page_title} > {c.section_title}")
