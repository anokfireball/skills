#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "markdown-it-py>=3.0",
#   "mdit-py-plugins>=0.4",
#   "pyyaml>=6.0",
#   "jinja2>=3.1",
# ]
# ///
"""State, asset sync, Markdown compiler, and hub engine for the `learn` skill.

Owns the deterministic filesystem state of a learning library:

  <library>/_assets/learn.css|learn.js   version-stamped sync from the skill
  <library>/<slug>/topic.json            canonical topic state
  <library>/<slug>/topic-data.js         window.LEARN_TOPIC for file:// hydration
  <library>/<slug>/SOURCES.md            primary sources + reliability notes
  <library>/<slug>/lessons/*.md|*.html   Markdown sources and compiled lessons
  <library>/<slug>/reference/index.md|html  Living manual source and HTML
  <library>/index.html                   Study Command Center hub

Only the `render` subcommand imports third-party packages (markdown-it-py,
mdit-py-plugins, pyyaml, jinja2); every other subcommand stays stdlib-only so
plain `python3 library.py ...` works without a virtualenv.

Never launches a browser. Prints clickable absolute paths instead.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import html
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None

SKILL_DIR = Path(__file__).resolve().parent.parent

HORIZONS = ("sprint", "intensive", "course")
STATUSES = ("in_progress", "completed")
CHAPTER_STATUSES = ("planned", "ready", "in_progress", "completed")
DONE_CHAPTER_STATUSES = ("completed", "read")
DEFAULT_TARGET = {"sprint": 2, "intensive": 4, "course": 4}
UPGRADE_TARGET = 4
ASSET_FILES = ("learn.css", "learn.js")
ASSET_VERSION_MARKER = "learn-assets-version:"
TOPIC_SUBDIRS = ("lessons", "reference")
MAX_SLUG = 64

HUB_FILTER_GROUPS = (
    (
        "Status",
        (
            ("all", "All"),
            ("in_progress", "In progress"),
            ("rusty", "Rusty"),
            ("completed", "Completed"),
        ),
    ),
    (
        "Track",
        (
            ("course", "Course"),
            ("intensive", "Intensive"),
            ("sprint", "Sprint"),
        ),
    ),
)
HUB_FILTERS = tuple(pair for _, pairs in HUB_FILTER_GROUPS for pair in pairs)


class LibraryError(RuntimeError):
    """A user-facing, non-traceback error."""


# --------------------------------------------------------------------------
# Generic helpers
# --------------------------------------------------------------------------
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextlib.contextmanager
def library_lock(library: Path):
    """Serialize state mutations against a library-wide advisory lock."""
    library.mkdir(parents=True, exist_ok=True)
    if fcntl is None:  # pragma: no cover - non-POSIX fallback
        yield
        return
    lock_path = library / ".learn.lock"
    with open(lock_path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def slugify(text: object) -> str:
    """Normalize arbitrary text into a filesystem-safe slug.

    Language sigils are spelled out first (C++ -> cpp, C# -> csharp) so that
    "C++20 / Coroutines" becomes "cpp20-coroutines"; everything else collapses
    to single hyphens, which also neutralizes path separators and dot escapes.
    """
    value = str(text).strip().lower()
    value = (
        value.replace("c++", "cpp")
        .replace("c#", "csharp")
        .replace("f#", "fsharp")
        .replace("+", "p")
    )
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    value = re.sub(r"-{2,}", "-", value)
    if not value:
        return "topic"
    return value[:MAX_SLUG].strip("-") or "topic"


def safe_slug(text: object, library: Path) -> str:
    """Slugify and prove the result stays strictly inside the library root."""
    slug = slugify(text)
    root = library.resolve()
    target = (library / slug).resolve()
    if target == root or root not in target.parents:
        raise LibraryError(f"refusing to use slug outside the library root: {text!r}")
    return slug


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=path.suffix)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def escape(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def as_text(value: object, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise LibraryError(f"{field} must be a string")
    return value


def as_int(value: object, field: str, low: int, high: int) -> int:
    if isinstance(value, bool):
        raise LibraryError(f"{field} must be an integer between {low} and {high}")
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, str) and value.strip().lstrip("-").isdigit():
        parsed = int(value.strip())
    elif isinstance(value, float) and value.is_integer():
        parsed = int(value)
    else:
        raise LibraryError(f"{field} must be an integer between {low} and {high}")
    if parsed < low or parsed > high:
        raise LibraryError(f"{field} must be between {low} and {high} (got {parsed})")
    return parsed


def as_bool(value: object, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no", ""):
            return False
    raise LibraryError(f"{field} must be a boolean")


def as_tags(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, list):
        items = value
    else:
        raise LibraryError("tags must be a list of strings or a comma-separated string")
    tags: list[str] = []
    for item in items:
        text = as_text(item, "tag").strip()
        if text and text not in tags:
            tags.append(text)
    return tags


# --------------------------------------------------------------------------
# Asset sync
# --------------------------------------------------------------------------
def asset_version(text: str) -> str | None:
    lines = text.splitlines()
    if not lines:
        return None
    first = lines[0]
    if ASSET_VERSION_MARKER not in first:
        return None
    version = first.split(ASSET_VERSION_MARKER, 1)[1]
    return version.strip().strip("*/# ").strip() or None


def sync_assets(library: Path, assets_src: Path) -> list[str]:
    """Copy bundled assets whose content hash differs from the library copy."""
    dest_dir = library / "_assets"
    dest_dir.mkdir(parents=True, exist_ok=True)
    changed: list[str] = []
    for name in ASSET_FILES:
        source = assets_src / name
        dest = dest_dir / name
        if source.is_file():
            try:
                source_text = source.read_text(encoding="utf-8")
            except OSError as exc:
                raise LibraryError(f"cannot read bundled asset {source}: {exc}") from exc
            dest_text = dest.read_text(encoding="utf-8") if dest.is_file() else None
            source_hash = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
            dest_hash = (
                hashlib.sha256(dest_text.encode("utf-8")).hexdigest()
                if dest_text is not None
                else None
            )
            if dest_hash != source_hash:
                atomic_write(dest, source_text)
                changed.append(name)
            continue
        if not dest.is_file():
            stub = (
                f"/* {ASSET_VERSION_MARKER} 0.0.0 */\n"
                f"/* Fallback stub: bundled {name} was unavailable at sync time. */\n"
            )
            atomic_write(dest, stub)
            changed.append(name)
    return changed


# --------------------------------------------------------------------------
# Topic schema
# --------------------------------------------------------------------------
def topic_base(library: Path, slug: str) -> Path:
    return library / slug


def load_topic(library: Path, slug: str) -> dict:
    base = topic_base(library, slug)
    path = base / "topic.json"
    if not path.is_file():
        raise LibraryError(f"unknown topic: {slug} (missing {path})")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LibraryError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise LibraryError(f"{path} does not contain a JSON object")
    data.setdefault("slug", slug)
    return data


def discover_topics(library: Path) -> list[dict]:
    if not library.is_dir():
        return []
    topics: list[dict] = []
    for child in sorted(library.iterdir(), key=lambda item: item.name):
        if not child.is_dir() or child.name.startswith((".", "_")):
            continue
        if not (child / "topic.json").is_file():
            continue
        try:
            topics.append(load_topic(library, child.name))
        except LibraryError:
            continue
    return topics


def order_topics(topics: list[dict]) -> list[dict]:
    """Active work first; inside it, rusty topics lead; newest breaks ties."""
    ranked = sorted(
        topics,
        key=lambda topic: (str(topic.get("updated_at") or ""), str(topic.get("slug") or "")),
        reverse=True,
    )
    active = [
        topic for topic in ranked if str(topic.get("status") or "") != "completed"
    ]
    done = [topic for topic in ranked if str(topic.get("status") or "") == "completed"]
    active.sort(key=lambda topic: 0 if rusty_count(topic) else 1)
    return active + done


def mastery_summary(topic: dict) -> dict:
    subs = topic.get("subskills") or []
    levels = [int(sub.get("level") or 0) for sub in subs]
    targets = [int(sub.get("target_level") or 0) for sub in subs]
    count = len(subs)
    return {
        "average": round(sum(levels) / count, 2) if count else 0.0,
        "target_average": round(sum(targets) / count, 2) if count else 0.0,
        "subskills": count,
        "at_or_above_target": sum(
            1 for sub in subs if int(sub.get("level") or 0) >= int(sub.get("target_level") or 0)
        ),
    }


def rusty_count(topic: dict) -> int:
    return sum(1 for sub in (topic.get("subskills") or []) if sub.get("rusty"))


def normalize_subskill(raw: dict, horizon: str, existing: dict | None = None) -> dict:
    prior = existing or {}
    sub_id = str(raw.get("id") or prior.get("id") or "").strip()
    if not sub_id:
        raise LibraryError("subskill patches require an id")
    name = raw.get("name")
    if name is None:
        name = prior.get("name") or sub_id
    level = raw.get("level", prior.get("level", 0))
    target = raw.get("target_level")
    if target is None:
        target = prior.get("target_level", DEFAULT_TARGET.get(horizon, 2))
    return {
        "id": sub_id,
        "name": as_text(name, f"subskill {sub_id} name"),
        "level": as_int(level, f"subskill {sub_id} level", 0, 5),
        "target_level": as_int(target, f"subskill {sub_id} target_level", 1, 5),
        "rusty": as_bool(raw.get("rusty", prior.get("rusty", False)), f"subskill {sub_id} rusty"),
        "deferred": as_bool(
            raw.get("deferred", prior.get("deferred", False)), f"subskill {sub_id} deferred"
        ),
        "notes": as_text(raw.get("notes", prior.get("notes", "")), f"subskill {sub_id} notes"),
    }


def merge_subskills(existing: list[dict], incoming: object, horizon: str) -> list[dict]:
    if not isinstance(incoming, list):
        raise LibraryError("subskills must be a list of objects")
    by_id = {str(sub.get("id")): sub for sub in existing}
    order = [str(sub.get("id")) for sub in existing]
    for raw in incoming:
        if not isinstance(raw, dict):
            raise LibraryError("subskills must be a list of objects")
        sub_id = str(raw.get("id") or "").strip()
        if not sub_id:
            raise LibraryError("subskill patches require an id")
        by_id[sub_id] = normalize_subskill(raw, horizon, by_id.get(sub_id))
        if sub_id not in order:
            order.append(sub_id)
    return [by_id[sub_id] for sub_id in order if sub_id in by_id]


def _glossary_norm_key(value: object) -> str:
    return re.sub(r"[-_\s]+", " ", str(value or "").strip().casefold()).strip()


def sanitize_glossary_term(raw_term: object, *, is_code: bool = False) -> tuple[str, bool]:
    text = re.sub(r"\s+", " ", str(raw_term or "").strip()).rstrip(":.")
    if not text:
        return "", False
    if len(text) >= 2 and text[0] == "`" and text[-1] == "`":
        inner = re.sub(r"\s+", " ", text[1:-1].strip())
        return inner, True
    if is_code:
        return text, True
    if any(ch in text for ch in ("_", "/", "::")):
        return text, True
    if " " not in text and "-" in text:
        return text, True
    first_word = text.split(" ", 1)[0]
    if any(ch.isupper() for ch in first_word[1:]):
        return text, False
    if text[0].islower():
        return text[0].upper() + text[1:], False
    return text, False


def normalize_glossary_entry(raw: dict, existing: dict | None = None) -> dict:
    prior = existing or {}
    raw_term = prior.get("term") or raw.get("term")
    if raw_term is None or not str(raw_term).strip():
        raise LibraryError("glossary entries require a term")
    code_flag = bool(raw.get("code", prior.get("code", False)))
    term, detected_code = sanitize_glossary_term(raw_term, is_code=code_flag)
    if not term:
        raise LibraryError("glossary entries require a term")
    definition = raw.get("definition", prior.get("definition", ""))
    chapter = raw.get("chapter", prior.get("chapter", 0))
    entry = {
        "term": term,
        "definition": as_text(definition, f"glossary {term} definition"),
        "chapter": as_int(0 if chapter is None else chapter, f"glossary {term} chapter", 0, 9999),
    }
    if detected_code:
        entry["code"] = True
    return entry


def _glossary_sort_key(entry: dict) -> tuple[str, str, str]:
    term = str(entry.get("term") or "").strip()
    folded = term.casefold()
    words = re.sub(r"[-_\s]+", " ", folded).strip()
    return (words, folded, term)


def merge_glossary(existing: list[dict], incoming: object) -> list[dict]:
    if not isinstance(incoming, list):
        raise LibraryError("glossary must be a list of objects")
    by_key = {_glossary_norm_key(entry.get("term", "")): entry for entry in existing}
    for raw in incoming:
        if not isinstance(raw, dict):
            raise LibraryError("glossary must be a list of objects")
        term = raw.get("term")
        if term is None or not str(term).strip():
            raise LibraryError("glossary entries require a term")
        key = _glossary_norm_key(term)
        by_key[key] = normalize_glossary_entry(raw, by_key.get(key))
    return sorted(by_key.values(), key=_glossary_sort_key)


def confine_chapter_file(file_name: object, num: int) -> str:
    """Return a chapter file path confined to ``lessons/`` or raise.

    Only explicit ``./`` prefixes are stripped. Everything else is checked
    before flattening: absolute paths, parent traversal, the empty name, and
    directory names with no file part all raise instead of silently
    collapsing to a path outside the topic.
    """
    clean = as_text(file_name, f"chapter {num} file").strip()
    while clean.startswith("./"):
        clean = clean[2:]
    base_name = Path(clean).name
    if (
        not clean
        or clean.startswith("/")
        or ".." in Path(clean).parts
        or base_name in ("", ".", "lessons")
    ):
        raise LibraryError(f"chapter {num} file must stay inside lessons/: {file_name!r}")
    if clean.startswith("lessons/"):
        return clean
    return f"lessons/{base_name}"


def normalize_chapter(raw: dict, existing: dict | None = None) -> dict:
    prior = existing or {}
    num = as_int(raw.get("num", prior.get("num")), "chapter num", 1, 999)
    chapter_slug = raw.get("slug")
    if chapter_slug is None:
        chapter_slug = prior.get("slug") or f"chapter-{num:02d}"
    chapter_slug = slugify(chapter_slug)
    title = raw.get("title")
    if title is None:
        title = prior.get("title") or f"Chapter {num:02d}"
    file_name = raw.get("file")
    if file_name is None:
        file_name = prior.get("file") or f"lessons/{num:02d}-{chapter_slug}.html"
    clean_file = confine_chapter_file(file_name, num)
    return {
        "num": num,
        "slug": chapter_slug,
        "title": as_text(title, f"chapter {num} title"),
        "file": clean_file,
        "status": as_text(raw.get("status", prior.get("status", "planned")), f"chapter {num} status"),
        "summary": as_text(raw.get("summary", prior.get("summary", "")), f"chapter {num} summary"),
        "read_minutes": as_int(
            raw.get("read_minutes", prior.get("read_minutes", 0)), f"chapter {num} read_minutes", 0, 600
        ),
    }


def merge_chapters(existing: list[dict], incoming: object) -> list[dict]:
    if not isinstance(incoming, list):
        raise LibraryError("chapters must be a list of objects")
    by_num = {int(chapter.get("num")): chapter for chapter in existing}
    order = [int(chapter.get("num")) for chapter in existing]
    for raw in incoming:
        if not isinstance(raw, dict):
            raise LibraryError("chapters must be a list of objects")
        if raw.get("num") is None and "num" not in raw:
            raise LibraryError("chapter patches require a num")
        num = as_int(raw.get("num"), "chapter num", 1, 999)
        by_num[num] = normalize_chapter(raw, by_num.get(num))
        if num not in order:
            order.append(num)
    return [by_num[num] for num in sorted(order)]


def write_topic(library: Path, topic: dict) -> None:
    base = topic_base(library, topic["slug"])
    base.mkdir(parents=True, exist_ok=True)
    atomic_write(base / "topic.json", json.dumps(topic, indent=2, ensure_ascii=False) + "\n")
    payload = json.dumps(topic, indent=2, ensure_ascii=False).replace("</", "<\\/")
    atomic_write(
        base / "topic-data.js",
        "// Generated by library.py from topic.json. Do not edit by hand.\n"
        "// window.LEARN_TOPIC hydrates sidebars and glossary popovers over file://.\n"
        f"window.LEARN_TOPIC = {payload};\n",
    )


def write_sources_md(library: Path, topic: dict) -> None:
    path = topic_base(library, topic["slug"]) / "SOURCES.md"
    if path.is_file():
        return
    atomic_write(
        path,
        f"# Sources — {topic.get('title') or topic['slug']}\n\n"
        "Record every primary source you actually read, with a reliability note.\n"
        "Never cite a source you did not read.\n\n"
        "| Source | Kind | Read on | Reliability / notes |\n"
        "| --- | --- | --- | --- |\n"
        "| _none yet_ | | | |\n",
    )


# --------------------------------------------------------------------------
# Hub rendering
# --------------------------------------------------------------------------
def icon(paths: str, size: int = 16) -> str:
    return (
        f'<svg viewBox="0 0 16 16" width="{size}" height="{size}" fill="none" '
        'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true" focusable="false">'
        f"{paths}</svg>"
    )


ICON_ARROW = icon('<path d="M2.5 8h10"/><path d="M9 4.5 12.5 8 9 11.5"/>')
ICON_BOOK = icon('<path d="M3 3.8A1.8 1.8 0 0 1 4.8 2H13v12H4.8A1.8 1.8 0 0 1 3 12.2z"/><path d="M5.5 2v12"/>')
ICON_CHEVRON = icon('<path d="M4 6l4 4 4-4"/>')
ICON_SEARCH = icon('<circle cx="7" cy="7" r="4.2"/><path d="M10.2 10.2 13.5 13.5"/>')
ICON_MOON_16 = (
    '<svg class="icon" viewBox="0 0 16 16" width="16" height="16" fill="none" '
    'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
    'stroke-linejoin="round">'
    '<path d="M13 9.6A5.4 5.4 0 0 1 6.4 3a5.4 5.4 0 1 0 6.6 6.6z"/></svg>'
)


def horizon_label(value: str) -> str:
    return {"sprint": "Sprint", "intensive": "Intensive", "course": "Course"}.get(
        value, str(value).replace("_", " ").title()
    )


def status_label(value: str) -> str:
    return {
        "in_progress": "In progress",
        "ready": "Ready",
        "completed": "Completed",
        "planned": "Planned",
        "read": "Completed",
    }.get(value, str(value).replace("_", " ").title())


def active_chapter(chapters: list[dict]) -> dict | None:
    """Pick the chapter a learner should open next.

    Precedence mirrors ``activeChapter`` in assets/learn.js and
    ``_active_chapter`` in render_md.py: first ``in_progress``, else first
    unfinished non-``planned`` chapter, else last non-``planned`` chapter.
    """
    if not chapters:
        return None
    for chapter in chapters:
        if str(chapter.get("status") or "") == "in_progress":
            return chapter
    for chapter in chapters:
        status = str(chapter.get("status") or "")
        if status not in ("completed", "read", "planned"):
            return chapter
    fallback = None
    for chapter in chapters:
        if str(chapter.get("status") or "") != "planned":
            fallback = chapter
    return fallback


def chapter_rel_file(slug: str, chapter: dict) -> str:
    num = int(chapter.get("num") or 0)
    raw_file = str(chapter.get("file") or "").strip()
    if raw_file:
        return confine_chapter_file(raw_file, num)
    return f"lessons/{num:02d}-{slugify(chapter.get('slug') or 'chapter')}.html"


def chapter_href(slug: str, chapter: dict) -> str:
    return f"./{slug}/{chapter_rel_file(slug, chapter)}"


def reference_href(slug: str) -> str:
    return f"./{slug}/reference/index.html"


def search_text(topic: dict) -> str:
    slug = str(topic.get("slug") or "")
    parts = [
        str(topic.get("title") or ""),
        str(topic.get("mission") or ""),
        str(topic.get("horizon") or ""),
        str(topic.get("status") or ""),
        slug,
    ]
    parts += [str(tag) for tag in (topic.get("tags") or [])]
    parts += [str(sub.get("name") or sub.get("id") or "") for sub in (topic.get("subskills") or [])]
    parts += [str(entry.get("term") or "") for entry in (topic.get("glossary") or [])]
    parts += [str(chapter.get("title") or "") for chapter in (topic.get("chapters") or [])]
    return " ".join(part for part in parts if part).lower()


def render_subskill_item(sub: dict) -> str:
    level = int(sub.get("level") or 0)
    percent = max(0, min(100, round(level * 100 / 5)))
    name = str(sub.get("name") or sub.get("id") or "Subskill")
    fill_class = "meter-fill is-rusty" if sub.get("rusty") else "meter-fill"
    flags = "".join(
        [
            '<span class="subskill-flag">rusty</span>' if sub.get("rusty") else "",
            '<span class="subskill-flag subskill-flag-deferred">deferred</span>'
            if sub.get("deferred")
            else "",
        ]
    )
    return (
        '<li class="subskill-mini">'
        f'<span class="subskill-name" title="{escape(name)}">{escape(name)}</span>'
        '<span class="meter-bar" role="meter" aria-valuemin="0" aria-valuemax="5" '
        f'aria-valuenow="{level}" aria-label="{escape(f"{name} mastery")}">'
        f'<span class="{fill_class}" style="width:{percent}%"></span></span>'
        f'<span class="subskill-score">{level}/5</span>'
        f'<span class="subskill-flags">{flags}</span>'
        "</li>"
    )


def subskill_priority(pair: tuple[int, dict]) -> tuple[int, int, int]:
    idx, sub = pair
    level = int(sub.get("level") or 0)
    if sub.get("rusty"):
        band = 0
    elif sub.get("deferred"):
        band = 2
    elif level < (int(sub.get("target_level") or 0) or 5):
        band = 1
    else:
        band = 3
    return (band, level, idx)


def render_topic_row(topic: dict, library: Path | None = None) -> str:
    slug = str(topic.get("slug") or "")
    title = str(topic.get("title") or slug or "Untitled topic")
    horizon = str(topic.get("horizon") or "sprint")
    status = str(topic.get("status") or "in_progress")
    subs = topic.get("subskills") or []
    chapters = topic.get("chapters") or []
    tags = topic.get("tags") or []
    rusty = [sub for sub in subs if sub.get("rusty")]
    mastery = mastery_summary(topic)

    pending = [
        chapter
        for chapter in chapters
        if str(chapter.get("status") or "") not in DONE_CHAPTER_STATUSES
    ]
    current = active_chapter(chapters)
    primary_href = chapter_href(slug, current) if current else reference_href(slug)
    is_done = status == "completed" or (bool(chapters) and not pending)
    if current:
        verb = "Review" if is_done else "Continue"
        action_label = f"{verb}: Ch {int(current.get('num') or 0):02d}"
    else:
        action_label = "Reference manual"

    badges = [
        f'<span class="badge badge-horizon">{escape(horizon_label(horizon))}</span>',
        f'<span class="badge badge-status">{escape(status_label(status))}</span>',
    ]
    if rusty:
        badges.append(f'<span class="badge badge-rusty">{len(rusty)} rusty</span>')
    badges += [
        f'<button type="button" class="badge badge-tag" data-hub-tag="{escape(tag)}">'
        f"{escape(tag)}</button>"
        for tag in tags
    ]

    updated = str(topic.get("updated_at") or "")
    updated_short = updated.split("T")[0] if "T" in updated else updated

    parts: list[str] = [
        f'<article class="topic-row" data-topic-row data-horizon="{escape(horizon)}" '
        f'data-status="{escape(status)}" data-rusty="{"true" if rusty else "false"}" '
        f'data-search-text="{escape(search_text(topic))}">',
        '<div class="topic-main">',
        f'<h2 class="topic-title"><a href="{escape(primary_href)}">{escape(title)}</a></h2>',
        '<div class="topic-badges">' + "".join(badges) + "</div>",
    ]

    mission = str(topic.get("mission") or "").strip()
    if mission:
        parts.append(f'<p class="topic-mission">{escape(mission)}</p>')

    parts.append('<div class="topic-telemetry">')
    parts.append(f'<span class="telemetry-item">Mastery {mastery["average"]:.1f} / 5</span>')
    parts.append(f'<span class="telemetry-item">Target {mastery["target_average"]:.1f} / 5</span>')
    if updated_short:
        parts.append(f'<span class="telemetry-item">Updated {escape(updated_short)}</span>')
    ordered_subs = [
        sub for _, sub in sorted(enumerate(subs), key=subskill_priority)
    ]
    inline_subs = ordered_subs[:3]
    extra_subs = ordered_subs[3:]
    parts.append('<ul class="subskill-mini-list">')
    if inline_subs:
        parts.extend(render_subskill_item(sub) for sub in inline_subs)
    else:
        parts.append('<li class="subskill-mini subskill-mini-empty">No subskills tracked yet</li>')
    parts.append("</ul>")
    if len(ordered_subs) > 3:
        extra_items_html = "".join(render_subskill_item(sub) for sub in extra_subs)
        parts.append(
            '<details class="topic-subskills-drawer">'
            f"<summary>{ICON_CHEVRON}<span>{len(extra_subs)} more subskill"
            f'{"s" if len(extra_subs) != 1 else ""} ({len(ordered_subs)} total)</span></summary>'
            f'<ul class="subskill-mini-list">{extra_items_html}</ul></details>'
        )
    parts.append("</div>")

    parts.append('<div class="topic-actions">')
    primary_class = "btn-secondary" if is_done else "btn-primary"
    parts.append(
        f'<a class="{primary_class}" href="{escape(primary_href)}">'
        f'<span>{escape(action_label)}</span>{ICON_ARROW}</a>'
    )
    parts.append(
        f'<a class="btn-secondary" href="{escape(reference_href(slug))}">'
        f"{ICON_BOOK}<span>Reference manual</span></a>"
    )
    parts.append("</div>")

    parts.append('<details class="topic-chapters-drawer">')
    parts.append(
        f"<summary>{ICON_CHEVRON}<span>Chapters ({len(chapters)})</span></summary>"
    )
    if chapters:
        parts.append('<ol class="topic-chapters">')
        for chapter in chapters:
            num = int(chapter.get("num") or 0)
            chapter_title = str(chapter.get("title") or "")
            chapter_status = str(chapter.get("status") or "")
            label = f"{num:02d} {escape(chapter_title)}"
            linked = chapter_status != "planned"
            if not linked and library is not None:
                try:
                    rel_file = chapter_rel_file(slug, chapter)
                except LibraryError:
                    rel_file = ""
                linked = bool(rel_file) and (library / slug / rel_file).is_file()
            if linked:
                body = f'<a href="{escape(chapter_href(slug, chapter))}">{label}</a>'
            else:
                body = f'<span class="topic-chapter-planned">{label}</span>'
            parts.append(
                f'<li class="topic-chapter" data-chapter-status="{escape(chapter_status)}">'
                f"{body}"
                f'<span class="chapter-state">{escape(status_label(chapter_status))}</span></li>'
            )
        parts.append("</ol>")
    else:
        parts.append('<p class="chapter-empty">No chapters written yet.</p>')
    parts.append("</details>")

    parts.append("</div>")
    parts.append("</article>")
    return "".join(parts)


def render_hub(topics: list[dict], library: Path | None = None) -> str:
    ordered = order_topics(topics)
    total = len(ordered)
    active = sum(1 for topic in ordered if topic.get("status") != "completed")
    completed = total - active
    rusty_topics = sum(1 for topic in ordered if rusty_count(topic))

    meta = "".join(
        f'<span class="hub-meta-item">{escape(label)}</span>'
        for label in (
            f"{total} topic" + ("" if total == 1 else "s"),
            f"{active} in progress",
            f"{completed} completed",
            f"{rusty_topics} rusty",
        )
    )

    filters = "".join(
        f'<div class="filter-group" role="group" aria-label="{escape(group)}">'
        + "".join(
            f'<button type="button" class="filter-btn'
            f'{" is-active" if value == "all" else ""}" '
            f'data-hub-filter="{value}" '
            f'aria-pressed="{"true" if value == "all" else "false"}">'
            f"{escape(label)}</button>"
            for value, label in pairs
        )
        + "</div>"
        for group, pairs in HUB_FILTER_GROUPS
    )

    if ordered:
        ledger = "\n".join(render_topic_row(topic, library) for topic in ordered)
    else:
        ledger = (
            '<div class="hub-empty"><p>No topics yet. Start one with the learn skill, then '
            "run <code>library.py init-topic</code>.</p></div>"
        )

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<!-- impeccable-disable cream-palette: warm mineral paper is pinned by the learn design spec, section 6.1 -->
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Learning Library</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Source+Sans+3:ital,wght@0,300..700;1,400&amp;family=JetBrains+Mono:wght@400;500;600&amp;display=swap">
<script>try{{var t=localStorage.getItem('learn-theme');if(t==='dark'||t==='light')document.documentElement.dataset.theme=t;}}catch(e){{}}</script>
<link rel="stylesheet" href="./_assets/learn.css">
<script src="./_assets/learn.js" defer></script>
</head>
<body data-surface="hub">
<a class="skip-link" href="#hub-main">Skip to topics</a>
<header class="topbar">
<div class="topbar-inner">
<p class="topbar-location">Learnings</p>
<button type="button" class="icon-btn" data-theme-toggle aria-pressed="false" aria-label="Switch to dark theme" title="Switch to dark theme"><span data-theme-icon aria-hidden="true">{ICON_MOON_16}</span></button>
</div>
</header>
<main class="hub-shell" id="hub-main">
<section class="hub-header">
<h1>Learning Library</h1>
<p class="hub-meta">{meta}</p>
</section>
<section class="hub-toolbar" aria-label="Find a topic">
<div class="hub-search">{ICON_SEARCH}<input id="hub-search-input" type="search" data-hub-search placeholder="Search topics, tags, subskills" autocomplete="off" aria-label="Search topics"><kbd class="hub-search-key">/</kbd></div>
<div class="hub-filters" role="group" aria-label="Filter topics">{filters}</div>
<p class="hub-count sr-only" data-hub-count aria-live="polite"></p>
</section>
<section class="hub-ledger" data-hub-ledger aria-label="Topics">
{ledger}
</section>
</main>
</body>
</html>
"""
    return document


def write_hub(library: Path) -> Path:
    path = library / "index.html"
    atomic_write(path, render_hub(discover_topics(library), library))
    return path


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------
def resolve_library(args: argparse.Namespace) -> Path:
    raw = args.library or os.environ.get("LEARN_DIR") or os.path.expanduser("~/learnings")
    return Path(raw).expanduser().resolve()


def resolve_assets_src(args: argparse.Namespace) -> Path:
    raw = args.assets_src or str(SKILL_DIR / "assets")
    return Path(raw).expanduser()


def cmd_init_library(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    with library_lock(library):
        library.mkdir(parents=True, exist_ok=True)
        (library / "_assets").mkdir(parents=True, exist_ok=True)
        changed = sync_assets(library, assets_src)
        hub = write_hub(library)
    print(f"Library ready: {library}")
    if changed:
        print("  synced: " + ", ".join(f"_assets/{name}" for name in changed))
    print(f"  hub:    {hub}")


def cmd_init_topic(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    title = args.title.strip()
    if not title:
        raise LibraryError("--title must not be empty")
    mission = (args.mission or "").strip()
    if not mission:
        raise LibraryError("--mission must not be empty")
    slug = safe_slug(args.slug or title, library)
    with library_lock(library):
        base = topic_base(library, slug)
        if (base / "topic.json").exists():
            raise LibraryError(f"topic already exists: {slug} ({base})")

        timestamp = now_iso()
        topic = {
            "slug": slug,
            "title": title,
            "horizon": args.horizon,
            "status": "in_progress",
            "mission": mission,
            "capstone": (args.capstone or "").strip(),
            "tags": as_tags(args.tags),
            "repo_path": (args.repo_path or "").strip(),
            "repo_commit": (args.repo_commit or "").strip(),
            "created_at": timestamp,
            "updated_at": timestamp,
            "subskills": [],
            "glossary": [],
            "chapters": [],
        }

        base.mkdir(parents=True, exist_ok=True)
        for subdir in TOPIC_SUBDIRS:
            (base / subdir).mkdir(parents=True, exist_ok=True)
        write_topic(library, topic)
        write_sources_md(library, topic)
        sync_assets(library, assets_src)
        hub = write_hub(library)

    print(f"Initialized topic: {slug}")
    print(f"  state:   {base / 'topic.json'}")
    print(f"  data:    {base / 'topic-data.js'}")
    print(f"  sources: {base / 'SOURCES.md'}")
    print(f"  lessons: {base / 'lessons'}")
    print(f"  hub:     {hub}")


def cmd_upsert_state(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    patch = load_patch(args.patch_json)
    slug = safe_slug(args.slug, library)
    with library_lock(library):
        topic = load_topic(library, slug)
        apply_patch(topic, patch)
        write_topic(library, topic)
        sync_assets(library, assets_src)
        hub = write_hub(library)
    print(f"Updated topic: {slug} (horizon={topic['horizon']}, status={topic['status']})")
    print(f"  state: {topic_base(library, slug) / 'topic.json'}")
    print(f"  hub:   {hub}")


def cmd_list(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    topics = order_topics(discover_topics(library))
    if args.as_json:
        payload = [
            {
                "slug": topic.get("slug"),
                "title": topic.get("title"),
                "horizon": topic.get("horizon"),
                "status": topic.get("status"),
                "mastery": mastery_summary(topic),
                "rusty_count": rusty_count(topic),
                "updated_at": topic.get("updated_at"),
                "chapters": len(topic.get("chapters") or []),
                "subskills": len(topic.get("subskills") or []),
            }
            for topic in topics
        ]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    if not topics:
        print(f"No topics yet in {library}. Start one with: library.py init-topic --help")
        return
    print(f"Library: {library}")
    print(f"{'SLUG':<26} {'HORIZON':<10} {'STATUS':<12} {'MASTERY':<8} {'RUSTY':<6} UPDATED")
    print("-" * 82)
    for topic in topics:
        mastery = mastery_summary(topic)
        print(
            f"{str(topic.get('slug'))[:26]:<26} "
            f"{str(topic.get('horizon'))[:10]:<10} "
            f"{str(topic.get('status'))[:12]:<12} "
            f"{mastery['average']:<8.2f} "
            f"{rusty_count(topic):<6} "
            f"{topic.get('updated_at') or ''}"
        )


def cmd_status(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    topic = load_topic(library, safe_slug(args.slug, library))
    if args.as_json:
        print(json.dumps(topic, indent=2, ensure_ascii=False))
        return
    mastery = mastery_summary(topic)
    print(f"{topic.get('title') or topic['slug']} ({topic['slug']})")
    print(f"  horizon: {topic.get('horizon')}   status: {topic.get('status')}")
    print(f"  mission: {topic.get('mission') or ''}")
    if topic.get("capstone"):
        print(f"  capstone: {topic['capstone']}")
    print(
        f"  mastery: {mastery['average']:.2f} / 5   target: {mastery['target_average']:.2f} / 5"
        f"   rusty: {rusty_count(topic)}"
    )
    subs = topic.get("subskills") or []
    print(f"  subskills ({len(subs)}):")
    for sub in subs:
        flags = []
        if sub.get("rusty"):
            flags.append("rusty")
        if sub.get("deferred"):
            flags.append("deferred")
        suffix = f"  [{', '.join(flags)}]" if flags else ""
        notes = f"  - {sub['notes']}" if sub.get("notes") else ""
        print(
            f"    {sub.get('id')}: {sub.get('name')} "
            f"{sub.get('level')}/{sub.get('target_level')}{suffix}{notes}"
        )
    chapters = topic.get("chapters") or []
    print(f"  chapters ({len(chapters)}):")
    for chapter in chapters:
        print(
            f"    {int(chapter.get('num') or 0):02d} {chapter.get('title')} "
            f"[{chapter.get('status')}] {chapter_href(topic['slug'], chapter)}"
        )
    print(f"  path: {topic_base(library, topic['slug'])}")


def cmd_build_hub(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    with library_lock(library):
        library.mkdir(parents=True, exist_ok=True)
        (library / "_assets").mkdir(parents=True, exist_ok=True)
        changed = sync_assets(library, assets_src)
        hub = write_hub(library)
        topics = discover_topics(library)
    print(f"Rebuilt hub: {hub} ({len(topics)} topics)")
    if changed:
        print("  synced: " + ", ".join(f"_assets/{name}" for name in changed))


def _load_render_module():
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        from render_md import (
            RenderError,
            _atomic_write,
            compile_markdown_file,
            compile_topic_markdown,
            render_markdown_file,
            render_topic_markdown,
        )
    except ImportError as exc:
        raise LibraryError(
            "render requires markdown-it-py, mdit-py-plugins, pyyaml, and jinja2 — "
            f"run via: uv run {SKILL_DIR}/scripts/library.py render ..."
        ) from exc
    return {
        "RenderError": RenderError,
        "compile_markdown_file": compile_markdown_file,
        "compile_topic_markdown": compile_topic_markdown,
        "render_markdown_file": render_markdown_file,
        "render_topic_markdown": render_topic_markdown,
        "atomic_write": _atomic_write,
    }


def _normalize_md_chapters(topic: dict) -> bool:
    """Rewrite chapter ``file`` entries ending in ``.md`` to their compiled ``.html``."""
    changed = False
    for chapter in topic.get("chapters") or []:
        num = int(chapter.get("num") or 0)
        rel = str(chapter.get("file") or "").strip()
        if not rel.lower().endswith(".md"):
            continue
        html_rel = confine_chapter_file(rel[:-3] + ".html", num)
        if html_rel != rel:
            chapter["file"] = html_rel
            changed = True
    return changed


def _resolve_render_file(topic_dir: Path, raw_path: str) -> Path:
    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        inside = topic_dir / candidate
        candidate = inside if inside.exists() else Path.cwd() / candidate
    resolved = candidate.resolve()
    root = topic_dir.resolve()
    if resolved != root and root not in resolved.parents:
        raise LibraryError(f"--file must point inside the topic directory: {raw_path}")
    if resolved.suffix.lower() != ".md":
        raise LibraryError(f"--file must be a .md source: {raw_path}")
    if not resolved.is_file():
        raise LibraryError(f"--file not found: {raw_path}")
    return resolved


def cmd_retire(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    slug = safe_slug(args.slug, library)
    target_slug = safe_slug(args.into, library) if args.into else None
    if target_slug == slug:
        raise LibraryError("--into must name a different topic")
    with library_lock(library):
        old_topic = load_topic(library, slug)
        old_dir = topic_base(library, slug)
        target_topic = load_topic(library, target_slug) if target_slug else None
        earned = [
            sub
            for sub in (old_topic.get("subskills") or [])
            if int(sub.get("level") or 0) > 0
        ]
        if target_topic is None and earned and not args.force:
            listed = ", ".join(
                f"{sub.get('id')} ({int(sub.get('level') or 0)}/5)" for sub in earned
            )
            raise LibraryError(
                f"topic {slug} has earned mastery: {listed}. "
                "Pass --into <target-slug> to transfer it or --force to archive anyway."
            )
        if target_topic is not None:
            target_subs = {
                str(sub.get("id")): sub for sub in (target_topic.get("subskills") or [])
            }
            for old_sub in old_topic.get("subskills") or []:
                target_sub = target_subs.get(str(old_sub.get("id")))
                if not target_sub:
                    continue
                old_level = int(old_sub.get("level") or 0)
                if old_level > int(target_sub.get("level") or 0):
                    target_sub["level"] = old_level
                if old_sub.get("rusty"):
                    target_sub["rusty"] = True
                old_notes = str(old_sub.get("notes") or "").strip()
                if old_notes:
                    current_notes = str(target_sub.get("notes") or "").strip()
                    if old_notes not in current_notes:
                        target_sub["notes"] = (
                            f"{current_notes}; {old_notes}" if current_notes else old_notes
                        )
            target_topic["updated_at"] = now_iso()
            write_topic(library, target_topic)

        archive_root = library / "_archive"
        archive_root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = archive_root / f"{slug}-{stamp}"
        counter = 1
        while dest.exists():
            counter += 1
            dest = archive_root / f"{slug}-{stamp}-{counter}"
        shutil.move(str(old_dir), str(dest))
        hub = write_hub(library)

    print(f"Retired topic: {slug}")
    if target_slug:
        print(f"  into:     {target_slug}")
    print(f"  archive:  {dest}")
    print(f"  hub:      {hub}")


def cmd_render(args: argparse.Namespace, library: Path, assets_src: Path) -> None:
    if args.file and not args.slug:
        raise LibraryError("--file requires --slug")
    render = _load_render_module()
    RenderError = render["RenderError"]
    templates_dir = assets_src / "templates"
    if not templates_dir.is_dir():
        templates_dir = SKILL_DIR / "assets" / "templates"

    def report(compiled_files) -> None:
        for item in compiled_files:
            if item.word_count is None:
                print(f"  {item.out_path}")
            else:
                print(f"  {item.out_path} ({item.word_count:,} words)")
            for warning in item.warnings:
                print(f"warning: {warning}", file=sys.stderr)

    if args.all:
        topics = discover_topics(library)
        if not topics:
            raise LibraryError(f"no topics found in {library}")
        batches = []
        errors: list[str] = []
        for topic in topics:
            slug = str(topic.get("slug") or "")
            topic_dir = topic_base(library, slug)
            try:
                compiled = render["compile_topic_markdown"](
                    topic_dir, topic, templates_dir, allow_short=args.allow_short
                )
            except RenderError as exc:
                errors.append(str(exc))
                continue
            batches.append((topic, compiled))
        if errors:
            raise LibraryError("\n".join(errors))
        if args.check:
            total = sum(len(compiled) for _, compiled in batches)
            print(f"Checked {total} file(s) across {len(topics)} topic(s):")
            for _, compiled in batches:
                report(compiled)
            return
        rendered_paths: list[Path] = []
        with library_lock(library):
            for topic, compiled in batches:
                for item in compiled:
                    render["atomic_write"](item.out_path, item.html)
                    rendered_paths.append(item.out_path)
                if _normalize_md_chapters(topic):
                    write_topic(library, topic)
            hub = None
            if not args.no_hub:
                library.mkdir(parents=True, exist_ok=True)
                (library / "_assets").mkdir(parents=True, exist_ok=True)
                sync_assets(library, assets_src)
                hub = write_hub(library)
        print(f"Rendered {len(rendered_paths)} file(s) across {len(topics)} topic(s):")
        for _, compiled in batches:
            report(compiled)
        if hub is not None:
            print(f"  hub: {hub}")
        return

    slug = safe_slug(args.slug, library)
    topic = load_topic(library, slug)
    topic_dir = topic_base(library, slug)
    try:
        if args.file:
            md_path = _resolve_render_file(topic_dir, args.file)
            compiled = [
                render["compile_markdown_file"](
                    md_path, topic, templates_dir, allow_short=args.allow_short
                )
            ]
        else:
            compiled = render["compile_topic_markdown"](
                topic_dir, topic, templates_dir, allow_short=args.allow_short
            )
    except RenderError as exc:
        raise LibraryError(str(exc)) from exc

    if args.check:
        print(f"Checked topic: {slug} ({len(compiled)} file(s))")
        report(compiled)
        return

    if args.file:
        with library_lock(library):
            for item in compiled:
                render["atomic_write"](item.out_path, item.html)
            if args.sync_hub and not args.no_hub:
                if _normalize_md_chapters(topic):
                    write_topic(library, topic)
                sync_assets(library, assets_src)
                hub = write_hub(library)
            else:
                hub = None
        print(f"Rendered topic: {slug} ({len(compiled)} file(s))")
        report(compiled)
        if hub is not None:
            print(f"  hub: {hub}")
        return

    with library_lock(library):
        for item in compiled:
            render["atomic_write"](item.out_path, item.html)
        if _normalize_md_chapters(topic):
            write_topic(library, topic)
        hub = None
        if not args.no_hub:
            library.mkdir(parents=True, exist_ok=True)
            (library / "_assets").mkdir(parents=True, exist_ok=True)
            sync_assets(library, assets_src)
            hub = write_hub(library)
    print(f"Rendered topic: {slug} ({len(compiled)} file(s))")
    report(compiled)
    if hub is not None:
        print(f"  hub: {hub}")


def load_patch(raw: str) -> dict:
    text = raw
    if raw.startswith("@"):
        path = Path(raw[1:]).expanduser()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise LibraryError(f"cannot read patch file {path}: {exc}") from exc
    else:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            path = Path(raw).expanduser()
            if not path.is_file():
                raise LibraryError(
                    "--patch-json must be inline JSON or @path (a JSON object)"
                ) from None
            text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LibraryError(f"invalid patch JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise LibraryError("patch JSON must be a single object")
    return data


PATCH_KEYS = {
    "title",
    "mission",
    "capstone",
    "repo_path",
    "repo_commit",
    "horizon",
    "status",
    "tags",
    "subskills",
    "glossary",
    "chapters",
    "replace_subskills",
    "replace_glossary",
    "replace_chapters",
}


def apply_patch(topic: dict, patch: dict) -> None:
    unknown = sorted(set(patch) - PATCH_KEYS)
    if unknown:
        raise LibraryError("unsupported patch key(s): " + ", ".join(unknown))

    previous_horizon = str(topic.get("horizon") or "sprint")
    horizon = patch.get("horizon", previous_horizon)
    if horizon not in HORIZONS:
        raise LibraryError(f"horizon must be one of: {', '.join(HORIZONS)}")
    topic["horizon"] = horizon

    for field in ("title", "mission", "capstone", "repo_path", "repo_commit"):
        if field in patch:
            value = as_text(patch[field], field).strip()
            if field == "title" and not value:
                raise LibraryError("title must not be empty")
            topic[field] = value

    if "tags" in patch:
        topic["tags"] = as_tags(patch["tags"])

    if "status" in patch:
        status = patch["status"]
        if status not in STATUSES:
            raise LibraryError(f"status must be one of: {', '.join(STATUSES)}")
        topic["status"] = status

    if as_bool(patch.get("replace_subskills", False), "replace_subskills"):
        topic["subskills"] = []
    if "subskills" in patch:
        topic["subskills"] = merge_subskills(
            topic.get("subskills") or [], patch["subskills"], horizon
        )

    if as_bool(patch.get("replace_glossary", False), "replace_glossary"):
        topic["glossary"] = []
    if "glossary" in patch:
        topic["glossary"] = merge_glossary(topic.get("glossary") or [], patch["glossary"])

    if as_bool(patch.get("replace_chapters", False), "replace_chapters"):
        topic["chapters"] = []
    if "chapters" in patch:
        topic["chapters"] = merge_chapters(topic.get("chapters") or [], patch["chapters"])

    topic.setdefault("status", "in_progress")
    topic.setdefault("capstone", "")
    topic.setdefault("tags", [])
    topic.setdefault("repo_path", "")
    topic.setdefault("repo_commit", "")
    topic.setdefault("subskills", [])
    topic.setdefault("glossary", [])
    topic.setdefault("chapters", [])

    if previous_horizon == "sprint" and horizon in ("intensive", "course"):
        if topic.get("status") == "completed":
            topic["status"] = "in_progress"
        for sub in topic["subskills"]:
            if int(sub.get("target_level") or 0) < UPGRADE_TARGET:
                sub["target_level"] = UPGRADE_TARGET

    topic["updated_at"] = now_iso()


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
EPILOG = """\
Examples:
  library.py --library ~/learnings init-library
  library.py init-topic --title "Raft Consensus" --horizon intensive \\
      --mission "Ship a correct Raft" --tags distributed,consensus
  library.py upsert-state --slug raft-consensus \\
      --patch-json '{"subskills":[{"id":"election","name":"Leader election","level":2}]}'
  uv run library.py render --slug raft-consensus
  uv run library.py render --slug raft-consensus --check
  uv run library.py render --slug raft-consensus --file lessons/02-split-votes.md
  uv run library.py render --all
  library.py retire --slug old-topic --into new-topic
  library.py build-hub

State lives in <library>/<slug>/topic.json; topic-data.js mirrors it for file:// pages.
The script never launches a browser: copy the printed paths instead.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="library.py",
        description="State, asset sync, and hub engine for the learn skill.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--library",
        metavar="DIR",
        help="Library root (default: $LEARN_DIR or ~/learnings)",
    )
    parser.add_argument(
        "--assets-src",
        metavar="DIR",
        help="Directory holding learn.css and learn.js (default: <skill>/assets)",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    init_library = subparsers.add_parser(
        "init-library", help="Create the library, sync _assets/, and build the hub"
    )
    init_library.set_defaults(handler=cmd_init_library)

    list_parser = subparsers.add_parser("list", help="List topics with horizon, status, mastery")
    list_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON")
    list_parser.set_defaults(handler=cmd_list)

    status_parser = subparsers.add_parser("status", help="Show one topic's full state")
    status_parser.add_argument("--slug", required=True, help="Topic slug")
    status_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON")
    status_parser.set_defaults(handler=cmd_status)

    init_topic = subparsers.add_parser(
        "init-topic", help="Scaffold a topic directory, state, and hub entry"
    )
    init_topic.add_argument("--title", required=True, help="Human-readable topic title")
    init_topic.add_argument("--slug", help="Explicit slug (sanitized and confined)")
    init_topic.add_argument(
        "--horizon", required=True, choices=HORIZONS, help="sprint, intensive, or course"
    )
    init_topic.add_argument("--mission", required=True, help="Concrete mission for this topic")
    init_topic.add_argument("--tags", help="Comma-separated domain tags")
    init_topic.add_argument("--capstone", help="Capstone outcome (intensive/course)")
    init_topic.add_argument("--repo-path", dest="repo_path", help="Local repo under study")
    init_topic.add_argument("--repo-commit", dest="repo_commit", help="Commit SHA to anchor citations")
    init_topic.set_defaults(handler=cmd_init_topic)

    upsert = subparsers.add_parser(
        "upsert-state", help="Merge a JSON patch into a topic and rebuild the hub"
    )
    upsert.add_argument("--slug", required=True, help="Topic slug")
    upsert.add_argument(
        "--patch-json",
        required=True,
        metavar="JSON_OR_AT_FILE",
        help="Inline JSON object or @path/to/patch.json",
    )
    upsert.set_defaults(handler=cmd_upsert_state)

    build_hub = subparsers.add_parser("build-hub", help="Rebuild <library>/index.html")
    build_hub.set_defaults(handler=cmd_build_hub)

    retire = subparsers.add_parser(
        "retire", help="Archive a topic, optionally transferring earned mastery"
    )
    retire.add_argument("--slug", required=True, help="Topic slug to retire")
    retire.add_argument(
        "--into",
        metavar="TARGET_SLUG",
        help="Target topic that inherits earned mastery from --slug",
    )
    retire.add_argument(
        "--force",
        action="store_true",
        help="Archive even when mastery was earned and --into was not given",
    )
    retire.set_defaults(handler=cmd_retire)

    render = subparsers.add_parser(
        "render",
        help="Compile topic Markdown sources to HTML, sync assets, and rebuild the hub",
    )
    scope = render.add_mutually_exclusive_group(required=True)
    scope.add_argument("--slug", help="Topic slug to render")
    scope.add_argument("--all", action="store_true", help="Render every topic with Markdown sources")
    render.add_argument(
        "--file",
        metavar="PATH",
        help="Render one specific .md file inside the --slug topic",
    )
    render.add_argument(
        "--allow-short",
        action="store_true",
        help="Skip the lesson word-count threshold",
    )
    render.add_argument(
        "--check",
        action="store_true",
        help="Validate and print word counts/warnings without writing any files",
    )
    render.add_argument(
        "--no-hub",
        action="store_true",
        help="Skip asset sync and hub rebuild",
    )
    render.add_argument(
        "--sync-hub",
        action="store_true",
        help="Force asset sync and hub rebuild even with --file",
    )
    render.set_defaults(handler=cmd_render)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    library = resolve_library(args)
    assets_src = resolve_assets_src(args)
    try:
        args.handler(args, library, assets_src)
    except LibraryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if args.command == "render":
            return 2
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
