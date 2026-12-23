"""Read-only search and reading of the curated part of the vault, for desktop chats.

Only folders with curated or synthesized notes are open. Raw capture (``events/``,
``entities/``, ``commits/``), linked client folders and wiki pages marked
``origin: knowit`` never leave this module.
"""

import re
from pathlib import Path
from typing import Dict, Iterator, List

READABLE = (
    "personal/memory/**/*.md",
    "projects/*/memory/**/*.md",
    "plans/**/*.md",
    "deep_dives/**/*.md",
    "daily_notes/*.md",
    "sessions/claudedesktop/*.md",
    "wiki/concepts/*.md",
    "wiki/entities/*.md",
    "wiki/answers/*.md",
)
WIKI_ORIGINS = {"dev", "personal"}
MAX_READ = 40_000
MAX_RESULTS = 25
SNIPPET = 220


def _readable_files(root: Path) -> Iterator[Path]:
    """Every open note, as its real path: a link out of the vault is left out."""
    seen = set()
    for pattern in READABLE:
        for path in root.glob(pattern):
            real = path.resolve()
            if real in seen or not real.is_file() or root not in real.parents:
                continue
            seen.add(real)
            yield path


def _is_open(path: Path, root: Path, text: str) -> bool:
    if path.relative_to(root).parts[0] != "wiki":
        return True
    frontmatter = re.match(r"\A---\n(.*?)\n---", text, re.DOTALL)
    origin = re.search(r"^origin:\s*[\"']?(\w+)", frontmatter.group(1) if frontmatter else "", re.MULTILINE)
    return bool(origin) and origin.group(1) in WIKI_ORIGINS


def _title(path: Path, text: str) -> str:
    heading = re.search(r"^# +(.+)$", text, re.MULTILINE) or re.search(
        r"^title:\s*[\"']?(.+?)[\"']?$", text, re.MULTILINE
    )
    return heading.group(1).strip() if heading else path.stem


def search_vault(root: Path, query: str, limit: int = 10) -> List[Dict[str, str]]:
    """Notes that hold every word of the query, title and path hits first, then newest."""
    root = Path(root).resolve()
    words = query.lower().split()
    if not words:
        raise ValueError("query is required")
    hits = []
    for path in _readable_files(root):
        text = path.read_text(encoding="utf-8", errors="replace")
        relative = path.relative_to(root).as_posix()
        title = _title(path, text)
        body, head = text.lower(), f"{title} {relative}".lower()
        if not all(word in body or word in head for word in words) or not _is_open(path, root, text):
            continue
        at = min((body.find(word) for word in words if word in body), default=0)
        snippet = " ".join(text[max(0, at - 60) : at + SNIPPET].split())
        score = sum(word in head for word in words)
        hits.append((score, path.stat().st_mtime, {"path": relative, "title": title, "snippet": snippet}))
    hits.sort(key=lambda hit: hit[:2], reverse=True)
    return [hit[2] for hit in hits[: max(1, min(limit, MAX_RESULTS))]]


def read_note(root: Path, relative: str, offset: int = 0) -> str:
    """One note's text from ``offset``. Refuses anything the search would not show."""
    root = Path(root).resolve()
    wanted = (root / relative).resolve()
    if not any(path.resolve() == wanted for path in _readable_files(root)):
        raise ValueError(f"no readable note at {relative}")
    text = wanted.read_text(encoding="utf-8", errors="replace")
    if not _is_open(wanted, root, text):
        raise ValueError(f"no readable note at {relative}")
    start = max(0, offset)
    part = text[start : start + MAX_READ]
    if start + MAX_READ < len(text):
        part += f"\n\n[The note goes on. Read again with offset {start + MAX_READ}.]"
    return part
