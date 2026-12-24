"""Compile Precision Field Manual Markdown sources into static HTML.

Uses markdown-it-py for CommonMark + tables, PyYAML for frontmatter, and
Jinja2 for page shells. Custom line-aware passes handle the fixed Field
Manual `{term}` roles, `[^id]` citations, and `:::` widget directives while
leaving fenced code blocks and raw HTML/SVG untouched.
"""

from __future__ import annotations

import html
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markdown_it import MarkdownIt
from markdown_it.token import Token
from markupsafe import Markup

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "assets" / "templates"

DIRECTIVE_NAMES = (
    "callout",
    "invariant",
    "stepper",
    "compare",
    "predict",
    "quiz",
    "checkpoint",
)
CALLOUT_KINDS = {
    "note": "note",
    "info": "note",
    "tip": "note",
    "warn": "warn",
    "warning": "warn",
    "caution": "warn",
    "danger": "warn",
    "rule": "rule",
    "ok": "ok",
    "done": "ok",
    "success": "ok",
}
ICON_PATHS = {
    "note": '<circle cx="8" cy="8" r="5.2"/><circle cx="8" cy="8" r="1.6"/>',
    "warn": '<path d="M8 2.8 13.4 12.8H2.6z"/><path d="M8 6.6v2.8M8 11.4v.4"/>',
    "ok": '<path d="M3 8.5 6.5 12 13 4.5"/>',
    "rule": '<rect x="3" y="2.8" width="10" height="10.4" rx="1"/><path d="M5.5 6h5M5.5 8.5h5M5.5 11h3"/>',
    "stepper": '<path d="M2.5 5h11M2.5 11h11"/><circle cx="6" cy="5" r="1.6"/><circle cx="10.5" cy="11" r="1.6"/>',
    "predict": '<path d="M8 2.4a3.6 3.6 0 0 0-2.1 6.5v1.6h4.2V8.9A3.6 3.6 0 0 0 8 2.4z"/><path d="M6.5 13.2h3"/>',
    "check": '<path d="M3 8.5 6.5 12 13 4.5"/>',
    "terminal": '<rect x="2.5" y="3" width="11" height="10" rx="1.5"/><path d="M5 6.5 7 8.5 5 10.5M8.5 10.5h2.5"/>',
    "copy": '<rect x="5.5" y="5.5" width="7.5" height="7.5" rx="1"/><path d="M10.5 5.5v-2.2a.8.8 0 0 0-.8-.8H3.2a.8.8 0 0 0-.8.8v6.5a.8.8 0 0 0 .8.8H5.5"/>',
}

FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
OPEN_RE = re.compile(r"^ {0,3}(:{3,})\s*([A-Za-z][A-Za-z0-9_-]*)(?:\s+(.*))?$")
CLOSE_RE = re.compile(r"^ {0,3}(:{3,})\s*$")
COLON_RE = re.compile(r"^ {0,3}(:{3,})(.*)$")
FOOTNOTE_DEF_RE = re.compile(r"^\[\^([^\]\s]+)\]:[ \t]*(.*)$")
BULLET_RE = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s+(.*)$")
WHY_RE = re.compile(r"^\s*why:\s*(.*)$")


class RenderError(RuntimeError):
    """User-facing compile/validation error formatted as path:line: message."""

    def __init__(self, md_path: Path | str, line: int | None, message: str):
        self.md_path = str(md_path)
        self.line = line
        self.message = message
        location = f"{md_path}:{line}" if line else f"{md_path}"
        super().__init__(f"{location}: {message}")


def _escape(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _slugify(text: object) -> str:
    value = str(text or "").strip().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "section"


def _normalize_term(value: object) -> str:
    return re.sub(r"[-_\s]+", " ", str(value or "").strip().lower())


def _atomic_write(path: Path, text: str) -> None:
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


def _icon(name: str) -> str:
    return (
        '<svg class="icon" viewBox="0 0 16 16" width="16" height="16" fill="none" '
        'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{ICON_PATHS[name]}</svg>'
    )


class _DuplicateKeyError(Exception):
    def __init__(self, key: object, yaml_line: int | None):
        self.key = key
        self.yaml_line = yaml_line


class _UniqueLoader(yaml.SafeLoader):
    pass


def _unique_mapping_constructor(loader: yaml.Loader, node: yaml.Node, deep: bool = False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            line = key_node.start_mark.line if key_node.start_mark else None
            raise _DuplicateKeyError(key, line)
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping_constructor
)


def _split_frontmatter(md_path: Path, text: str):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise RenderError(md_path, 1, "missing YAML frontmatter: expected '---' on line 1")
    close_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            close_idx = idx
            break
    if close_idx is None:
        raise RenderError(md_path, 1, "unterminated YAML frontmatter: missing closing '---'")
    yaml_lines = lines[1:close_idx]
    key_lines: dict[str, int] = {}
    for offset, raw_line in enumerate(yaml_lines):
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:", raw_line)
        if match and match.group(1) not in key_lines:
            key_lines[match.group(1)] = offset + 2
    try:
        meta = yaml.load("\n".join(yaml_lines), Loader=_UniqueLoader)
    except _DuplicateKeyError as exc:
        line_no = (exc.yaml_line + 2) if exc.yaml_line is not None else 1
        raise RenderError(md_path, line_no, f"duplicate YAML key {exc.key!r}") from exc
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        line_no = (mark.line + 2) if mark is not None else 1
        problem = getattr(exc, "problem", None) or str(exc)
        raise RenderError(
            md_path,
            line_no,
            f"invalid YAML frontmatter ({problem}); quote strings containing ': '",
        ) from exc
    if meta is None:
        meta = {}
    if not isinstance(meta, dict):
        raise RenderError(md_path, 1, "YAML frontmatter must be a mapping")
    body_lines = [
        (close_idx + 2 + idx, line_text)
        for idx, line_text in enumerate(lines[close_idx + 1 :])
    ]
    body_text = "\n".join(lines[close_idx + 1 :])
    return meta, body_lines, key_lines, body_text


def _fence_end(lines: list[tuple[int, str]], start: int) -> int | None:
    match = FENCE_RE.match(lines[start][1])
    if not match:
        return None
    marker = match.group(1)
    char = marker[0]
    if char == "`" and "`" in match.group(2):
        return None
    length = len(marker)
    close_re = re.compile(rf"^ {{0,3}}{re.escape(char)}{{{length},}}[ \t]*$")
    for idx in range(start + 1, len(lines)):
        if close_re.match(lines[idx][1]):
            return idx + 1
    return len(lines)


def _raw_html_start(text: str) -> str | None:
    stripped = text.lstrip().lower()
    if re.match(r"<svg\b", stripped):
        return "svg"
    if re.match(r"<script\b", stripped):
        return "script"
    if re.match(r"<div\b", stripped) and re.search(
        r"class\s*=\s*['\"][^'\"]*sim-frame", stripped
    ):
        return "div"
    return None


def _raw_html_end(lines: list[tuple[int, str]], start: int) -> int | None:
    kind = _raw_html_start(lines[start][1])
    if not kind:
        return None
    if kind in ("svg", "script"):
        closing = f"</{kind}>"
        for idx in range(start, len(lines)):
            if closing in lines[idx][1].lower():
                return idx + 1
        return len(lines)
    depth = 0
    for idx in range(start, len(lines)):
        lowered = lines[idx][1].lower()
        depth += len(re.findall(r"<div\b", lowered))
        depth -= len(re.findall(r"</div>", lowered))
        if depth <= 0:
            return idx + 1
    return len(lines)


def _figure_start(text: str) -> bool:
    stripped = text.lstrip().lower()
    return stripped.startswith("<figure") and bool(
        re.search(r"class\s*=\s*['\"][^'\"]*breakout", stripped)
    )


def _figure_end(lines: list[tuple[int, str]], start: int) -> int:
    depth = 0
    for idx in range(start, len(lines)):
        lowered = lines[idx][1].lower()
        depth += len(re.findall(r"<figure\b", lowered))
        depth -= len(re.findall(r"</figure>", lowered))
        if depth <= 0:
            return idx + 1
    return len(lines)


def _contains_directive(lines: list[tuple[int, str]]) -> bool:
    idx = 0
    while idx < len(lines):
        end = _fence_end(lines, idx)
        if end is not None:
            idx = end
            continue
        raw_end = _raw_html_end(lines, idx)
        if raw_end is not None:
            idx = raw_end
            continue
        if OPEN_RE.match(lines[idx][1].rstrip()):
            return True
        idx += 1
    return False


def _extract_footnotes(md_path: Path, lines: list[tuple[int, str]]):
    defs: list[dict] = []
    seen: set[str] = set()
    idx = 0
    while idx < len(lines):
        end = _fence_end(lines, idx)
        if end is not None:
            idx = end
            continue
        raw_end = _raw_html_end(lines, idx)
        if raw_end is not None:
            idx = raw_end
            continue
        lineno, text = lines[idx]
        match = FOOTNOTE_DEF_RE.match(text)
        if not match:
            idx += 1
            continue
        fid = match.group(1).strip()
        parts = [match.group(2).strip()]
        lines[idx] = (lineno, "")
        next_idx = idx + 1
        while next_idx < len(lines):
            cont_text = lines[next_idx][1]
            if not cont_text.strip():
                break
            if not re.match(r"^(?: {2,}|\t)\S", cont_text):
                break
            if BULLET_RE.match(cont_text):
                break
            parts.append(cont_text.strip())
            lines[next_idx] = (lines[next_idx][0], "")
            next_idx += 1
        if fid not in seen:
            seen.add(fid)
            defs.append(
                {
                    "id": fid,
                    "title": f"Source [{fid}]",
                    "body": "\n".join(part for part in parts if part),
                    "line": lineno,
                }
            )
        idx = next_idx
    return defs


def _plain_text_from_html(rendered: str) -> str:
    stripped = re.sub(r"<[^>]*>", "", rendered)
    return re.sub(r"\s+", " ", html.unescape(stripped)).strip()


def _sanitize_glossary_term(raw_term: object, *, is_code: bool = False) -> tuple[str, bool]:
    text = re.sub(r"\s+", " ", str(raw_term or "").strip()).rstrip(":.")
    if not text:
        return "", False
    if len(text) >= 2 and text[0] == "`" and text[-1] == "`":
        return re.sub(r"\s+", " ", text[1:-1].strip()), True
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


def _build_glossary(topic: dict, plain_md: MarkdownIt):
    index: dict[str, dict] = {}
    entries: list[dict] = []
    seen_ids: set[str] = set()
    for raw in topic.get("glossary") or []:
        if not isinstance(raw, dict):
            continue
        raw_term = str(raw.get("term") or "").strip()
        if not raw_term:
            continue
        term, is_code = _sanitize_glossary_term(raw_term, is_code=bool(raw.get("code", False)))
        if not term:
            continue
        definition = str(raw.get("definition") or "")
        rendered = plain_md.renderInline(definition)
        key = _normalize_term(term)
        if key not in index:
            index[key] = {
                "canonical": term,
                "definition": definition,
                "plain": _plain_text_from_html(rendered),
                "chapter": raw.get("chapter"),
            }
        slug = "g-" + _slugify(term)
        base_slug = slug
        suffix = 2
        while slug in seen_ids:
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        seen_ids.add(slug)
        entries.append(
            {
                "id": slug,
                "term": term,
                "is_code": is_code,
                "chapter": raw.get("chapter"),
                "definition_html": Markup(rendered),
                "definition_plain": _plain_text_from_html(rendered),
            }
        )
    entries.sort(
        key=lambda item: (
            re.sub(r"[-_\s]+", " ", item["term"].casefold()).strip(),
            item["term"].casefold(),
            item["term"],
        )
    )
    return index, entries


def _make_md(ctx: dict) -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": True}).enable("table")

    def core_inline(state):
        for token in state.tokens:
            if token.type == "inline":
                if token.children is None:
                    token.children = []
                if token.map is not None:
                    state.env["_inline_block_line"] = state.env.get("_seg_offset", 1) + token.map[0]
                state.md.inline.parse(token.content, state.md, state.env, token.children)

    md.core.ruler.at("inline", core_inline)

    def inline_line(state) -> int:
        return int(state.env.get("_inline_block_line", 1)) + state.src[: state.pos].count("\n")

    def inline_term(state, silent: bool) -> bool:
        src = state.src
        pos = state.pos
        if not src.startswith("{term}", pos):
            return False
        qpos = pos + 6
        if qpos >= len(src) or src[qpos] != "`":
            return False
        end = src.find("`", qpos + 1)
        if silent:
            return end != -1
        md_path = state.env["md_path"]
        if end == -1:
            raise RenderError(md_path, inline_line(state), "malformed {term} role: missing closing backtick")
        raw = src[qpos + 1 : end].strip()
        if not raw:
            raise RenderError(md_path, inline_line(state), "empty {term} role")
        match = re.match(r"^(.*?)\s*<([^<>]+)>$", raw)
        if match and match.group(1).strip():
            display = match.group(1).strip()
            lookup = match.group(2).strip()
        else:
            display = raw
            lookup = raw
        entry = state.env["glossary"].get(_normalize_term(lookup))
        if entry is None:
            raise RenderError(
                md_path,
                inline_line(state),
                f"unknown glossary term {lookup!r}; register it via `library.py upsert-state`",
            )
        state.env.setdefault("used_terms", set()).add(_normalize_term(lookup))
        token = state.push("term_role", "", 0)
        token.content = display
        token.meta = {"canonical": entry["canonical"], "definition": entry["plain"]}
        state.pos = end + 1
        return True

    def inline_cite(state, silent: bool) -> bool:
        src = state.src
        pos = state.pos
        if not src.startswith("[^", pos):
            return False
        end = src.find("]", pos + 2)
        if end == -1:
            return False
        cid = src[pos + 2 : end].strip()
        if not cid or any(ch.isspace() for ch in cid):
            return False
        if silent:
            return True
        source = state.env["sources_by_id"].get(cid)
        if source is None:
            raise RenderError(
                state.env["md_path"],
                inline_line(state),
                f"unknown citation [^{cid}]: add a source with id {cid!r} in frontmatter sources or a [^{cid}]: definition",
            )
        token = state.push("cite_ref", "", 0)
        token.meta = {"cid": cid, "num": source["num"]}
        state.pos = end + 1
        return True

    md.inline.ruler.before("backticks", "term_role", inline_term)
    md.inline.ruler.before("link", "cite_ref", inline_cite)

    def render_term(tokens, idx, options, env):
        meta = tokens[idx].meta
        return (
            f'<span class="term" data-term="{_escape(meta["canonical"])}" '
            f'data-definition="{_escape(meta["definition"])}">{_escape(tokens[idx].content)}</span>'
        )

    def render_cite(tokens, idx, options, env):
        meta = tokens[idx].meta
        cid = str(meta["cid"])
        if env.get("in_sidenotes"):
            return f'<a class="cite-ref" href="#source-{_escape(cid)}">[{meta["num"]}]</a>'
        counts = env.setdefault("cite_counts", {})
        occ = counts.get(cid, 0) + 1
        counts[cid] = occ
        anchor_id = f"cite-{_slugify(cid)}-{occ}"
        env.setdefault("cite_first_anchor", {}).setdefault(cid, f"#{anchor_id}")
        return (
            f'<a class="cite-ref" id="{anchor_id}" data-cite="{_escape(cid)}" '
            f'href="#source-{_escape(cid)}">[{meta["num"]}]</a>'
        )

    def table_open(tokens, idx, options, env):
        ref = " data-ref-item" if env.get("surface") == "reference" else ""
        return f'<div class="table-wrap"{ref}>\n' + md.renderer.renderToken(tokens, idx, options, env)

    def table_close(tokens, idx, options, env):
        return md.renderer.renderToken(tokens, idx, options, env) + "\n</div>\n"

    md.renderer.rules["term_role"] = render_term
    md.renderer.rules["cite_ref"] = render_cite
    md.renderer.rules["table_open"] = table_open
    md.renderer.rules["table_close"] = table_close
    return md


def _render_tokens(ctx: dict, tokens: list[Token]) -> str:
    return ctx["md"].renderer.render(tokens, ctx["md"].options, ctx["env"])


def _render_inline(ctx: dict, text: str, line: int) -> str:
    ctx["env"]["_inline_block_line"] = line
    return ctx["md"].renderInline(text, ctx["env"])


_CODE_PATH_RE = re.compile(
    r"^([A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+?)(?::(\d+)(?:-(\d+))?)?$"
)
_ABS_CODE_PATH_RE = re.compile(r"^(/.+?)(?::(\d+)(?:-(\d+))?)?$")
_REPO_REMOTE_CACHE: dict[Path, tuple[str | None, str | None]] = {}
_GIT_TOPLEVEL_CACHE: dict[Path, Path | None] = {}
_GIT_TYPE_CACHE: dict[tuple[str, str, str], str | None] = {}
_GIT_TRACKED_CACHE: dict[tuple[str, str], bool] = {}


def _git_remote_and_head(repo_root: Path) -> tuple[str | None, str | None]:
    resolved = repo_root.resolve()
    cached = _REPO_REMOTE_CACHE.get(resolved)
    if cached is not None:
        return cached
    remote_url: str | None = None
    head_sha: str | None = None
    try:
        r = subprocess.run(
            ["git", "-C", str(resolved), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if r.returncode == 0:
            remote_url = r.stdout.strip() or None
    except Exception:
        remote_url = None
    try:
        h = subprocess.run(
            ["git", "-C", str(resolved), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if h.returncode == 0:
            head_sha = h.stdout.strip() or None
    except Exception:
        head_sha = None
    _REPO_REMOTE_CACHE[resolved] = (remote_url, head_sha)
    return remote_url, head_sha


def _web_base_from_remote(remote_url: str | None) -> tuple[str, str] | None:
    if not remote_url:
        return None
    url = remote_url.strip()
    m = re.match(r"^git@([^:]+):(.+?)(?:\.git)?$", url)
    if m:
        host, path = m.group(1), m.group(2).strip("/")
    else:
        m = re.match(r"^https?://([^/]+)/(.+?)(?:\.git)?$", url)
        if not m:
            return None
        host, path = m.group(1), m.group(2).strip("/")
    host_l = host.lower()
    if "gitlab" in host_l:
        return f"https://{host}/{path}", "gitlab"
    if "opendev.org" in host_l or "codeberg.org" in host_l or "gitea" in host_l:
        return f"https://{host}/{path}", "gitea"
    return f"https://{host}/{path}", "github"


def _git_toplevel(path: Path) -> Path | None:
    resolved = path.resolve()
    if resolved in _GIT_TOPLEVEL_CACHE:
        return _GIT_TOPLEVEL_CACHE[resolved]
    toplevel: Path | None = None
    try:
        r = subprocess.run(
            ["git", "-C", str(resolved), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if r.returncode == 0 and r.stdout.strip():
            toplevel = Path(r.stdout.strip()).resolve()
    except Exception:
        toplevel = None
    _GIT_TOPLEVEL_CACHE[resolved] = toplevel
    return toplevel


def _git_cat_file_type(toplevel: Path, sha: str, git_rel: str) -> str | None:
    key = (str(toplevel), sha, git_rel)
    if key in _GIT_TYPE_CACHE:
        return _GIT_TYPE_CACHE[key]
    kind: str | None = None
    try:
        r = subprocess.run(
            ["git", "-C", str(toplevel), "cat-file", "-t", f"{sha}:{git_rel}"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if r.returncode == 0:
            kind = r.stdout.strip() or None
    except Exception:
        kind = None
    _GIT_TYPE_CACHE[key] = kind
    return kind


def _git_is_tracked(toplevel: Path, git_rel: str) -> bool:
    key = (str(toplevel), git_rel)
    if key in _GIT_TRACKED_CACHE:
        return _GIT_TRACKED_CACHE[key]
    tracked = False
    try:
        r = subprocess.run(
            ["git", "-C", str(toplevel), "ls-files", "--error-unmatch", "--", git_rel],
            capture_output=True,
            text=True,
            timeout=2,
        )
        tracked = r.returncode == 0
    except Exception:
        tracked = False
    _GIT_TRACKED_CACHE[key] = tracked
    return tracked


def _discover_repo_bases(topic: dict, md_path: Path) -> list[dict]:
    candidates: list[tuple[Path, str | None]] = []
    repo_raw = str(topic.get("repo_path") or "").strip()
    commit_raw = str(topic.get("repo_commit") or "").strip() or None
    if repo_raw:
        candidates.append((Path(repo_raw).expanduser(), commit_raw))
    topic_dir = md_path.parent.parent
    sources_md = topic_dir / "SOURCES.md"
    if sources_md.is_file():
        try:
            text = sources_md.read_text(encoding="utf-8")
            for match in re.finditer(r"`(/[^`\n]+)`(?:\s*@\s*`([0-9a-fA-F]{7,40})`)?", text):
                candidates.append((Path(match.group(1)), match.group(2)))
        except OSError:
            pass
    repos: list[dict] = []
    seen: set[tuple[str, str | None, str]] = set()
    for root, explicit_sha in candidates:
        if not root.is_dir():
            continue
        resolved = root.resolve()
        toplevel = _git_toplevel(resolved)
        if toplevel is not None:
            try:
                prefix = resolved.relative_to(toplevel).as_posix()
            except ValueError:
                prefix = ""
            if prefix == ".":
                prefix = ""
            remote_url, head_sha = _git_remote_and_head(toplevel)
            web = _web_base_from_remote(remote_url)
            sha = explicit_sha or head_sha
            key = (str(toplevel), sha, prefix)
            if key in seen:
                continue
            seen.add(key)
            repos.append(
                {
                    "root": resolved,
                    "toplevel": toplevel,
                    "prefix": prefix,
                    "is_git": True,
                    "web": web,
                    "sha": sha,
                }
            )
        else:
            key = (str(resolved), None, "")
            if key in seen:
                continue
            seen.add(key)
            repos.append(
                {
                    "root": resolved,
                    "toplevel": None,
                    "prefix": "",
                    "is_git": False,
                    "web": None,
                    "sha": None,
                }
            )
    return repos


def _resolve_code_permalink(
    repos: list[dict], raw_code: str, topic_dir: Path | None = None
) -> tuple[str, bool] | None:
    if not repos and topic_dir is None:
        return None
    raw = raw_code.strip()
    rel: str | None = None
    abs_path: Path | None = None
    line_start: str | None = None
    line_end: str | None = None
    tm = _CODE_PATH_RE.match(raw)
    if tm and ".." not in Path(tm.group(1)).parts:
        rel = tm.group(1)
        line_start, line_end = tm.group(2), tm.group(3)
    else:
        am = _ABS_CODE_PATH_RE.match(raw)
        if not am:
            return None
        abs_path = Path(am.group(1)).expanduser().resolve()
        line_start, line_end = am.group(2), am.group(3)

    if topic_dir is not None:
        td = Path(topic_dir).resolve()
        topic_rel = rel
        if abs_path is not None:
            try:
                topic_rel = abs_path.relative_to(td).as_posix()
            except ValueError:
                topic_rel = None
        if topic_rel and (topic_rel.startswith("sources/") or topic_rel.startswith("labs/")):
            target = td / topic_rel
            if target.exists():
                return target.as_uri(), False

    def repo_paths(repo: dict) -> tuple[Path, str] | None:
        if abs_path is not None:
            root = repo.get("root")
            if root is not None:
                try:
                    root_rel = abs_path.relative_to(Path(root).resolve()).as_posix()
                    prefix = repo.get("prefix") or ""
                    git_rel = f"{prefix}/{root_rel}" if prefix else root_rel
                    return abs_path, git_rel
                except ValueError:
                    pass
            toplevel = repo.get("toplevel")
            if toplevel is not None:
                try:
                    top_rel = abs_path.relative_to(Path(toplevel).resolve()).as_posix()
                    return abs_path, top_rel
                except ValueError:
                    pass
            return None
        if rel is None:
            return None
        local = Path(repo["root"]) / rel
        prefix = repo.get("prefix") or ""
        git_rel = f"{prefix}/{rel}" if prefix else rel
        return local, git_rel

    # Pass 1: remote permalinks verified against the pinned commit.
    for repo in repos:
        paths = repo_paths(repo)
        if paths is None:
            continue
        _, git_rel = paths
        web = repo.get("web")
        sha = repo.get("sha")
        toplevel = repo.get("toplevel")
        if not (web and sha and toplevel is not None):
            continue
        kind = _git_cat_file_type(Path(toplevel), sha, git_rel)
        if kind not in ("blob", "tree"):
            continue
        is_dir = kind == "tree"
        base, host_kind = web
        if host_kind == "gitlab":
            kind_seg = "tree" if is_dir else "blob"
            href = f"{base}/-/{kind_seg}/{sha}/{git_rel}"
            if line_start and not is_dir:
                href += f"#L{line_start}" + (f"-{line_end}" if line_end else "")
        elif host_kind == "gitea":
            href = f"{base}/src/commit/{sha}/{git_rel}"
            if line_start and not is_dir:
                href += f"#L{line_start}" + (f"-L{line_end}" if line_end else "")
        else:
            kind_seg = "tree" if is_dir else "blob"
            href = f"{base}/{kind_seg}/{sha}/{git_rel}"
            if line_start and not is_dir:
                href += f"#L{line_start}" + (f"-L{line_end}" if line_end else "")
        return href, True

    # Pass 2: local file:// fallback for non-git roots or git repos without a remote.
    for repo in repos:
        paths = repo_paths(repo)
        if paths is None:
            continue
        local, git_rel = paths
        if repo.get("is_git"):
            if repo.get("web"):
                continue
            toplevel = repo.get("toplevel")
            if toplevel is None or not _git_is_tracked(Path(toplevel), git_rel):
                continue
            if local.exists():
                return local.as_uri(), False
            continue
        if local.exists():
            return local.as_uri(), False
    return None


def _linkify_source_code_paths(html_text: str, repos: list[dict], topic_dir: Path | None = None) -> str:
    if (not repos and topic_dir is None) or "<code>" not in html_text:
        return html_text
    parts = re.split(r"(<a\b[^>]*>.*?</a>)", html_text, flags=re.IGNORECASE | re.DOTALL)
    for idx in range(0, len(parts), 2):
        parts[idx] = re.sub(
            r"<code>([^<\n]+)</code>",
            lambda m: _replace_code_with_link(m.group(1), repos, topic_dir),
            parts[idx],
        )
    return "".join(parts)


def _replace_code_with_link(
    inner_escaped: str, repos: list[dict], topic_dir: Path | None = None
) -> str:
    raw = html.unescape(inner_escaped)
    resolved = _resolve_code_permalink(repos, raw, topic_dir)
    if not resolved:
        return f"<code>{inner_escaped}</code>"
    href, is_remote = resolved
    extra = ' target="_blank" rel="noopener noreferrer"' if is_remote else ""
    return f'<a class="source-link" href="{_escape(href)}"{extra}><code>{inner_escaped}</code></a>'


def _render_md_text(ctx: dict, text: str, line: int) -> str:
    if not text.strip():
        return ""
    ctx["env"]["_seg_offset"] = line
    tokens = ctx["md"].parse(text, ctx["env"])
    rendered = _render_tokens(ctx, tokens)
    if ctx["env"].get("in_sidenotes"):
        rendered = _linkify_source_code_paths(
            rendered, ctx.get("repos") or [], ctx.get("topic_dir")
        )
    return rendered


def _html_token(text: str) -> Token:
    tok = Token("html_block", "", 0)
    tok.content = text if text.endswith("\n") else text + "\n"
    tok.block = True
    return tok


def _parse_md_segment(ctx: dict, lines: list[tuple[int, str]]) -> list[Token]:
    if not any(text.strip() for _, text in lines):
        return []
    ctx["env"]["_seg_offset"] = lines[0][0]
    text = "\n".join(line_text for _, line_text in lines) + "\n"
    return ctx["md"].parse(text, ctx["env"])


def _unknown_directive(md_path: Path, line_no: int, name: str):
    raise RenderError(
        md_path,
        line_no,
        f"unknown directive {name!r}; valid directives: {', '.join(DIRECTIVE_NAMES)}",
    )


def _directive_opener(text: str):
    return OPEN_RE.match(text.rstrip())


def _directive_closer(text: str):
    return CLOSE_RE.match(text.rstrip())


def _child_error(md_path: Path, line_no: int, parent: str, child: str, raw: str):
    raise RenderError(
        md_path, line_no, f"{parent} content must be inside :::{child} blocks (found {raw.strip()!r})"
    )


def _find_container_close(lines: list[tuple[int, str]], open_idx: int, colon_len: int) -> int | None:
    stack = [colon_len]
    idx = open_idx + 1
    while idx < len(lines):
        fence_end = _fence_end(lines, idx)
        if fence_end is not None:
            idx = fence_end
            continue
        raw_end = _raw_html_end(lines, idx)
        if raw_end is not None:
            idx = raw_end
            continue
        text = lines[idx][1]
        closer = _directive_closer(text)
        if closer:
            length = len(closer.group(1))
            if length >= stack[-1]:
                stack.pop()
                if not stack:
                    return idx
            idx += 1
            continue
        opener = _directive_opener(text)
        if opener:
            stack.append(len(opener.group(1)))
        idx += 1
    return None


def _extract_children(ctx: dict, lines: list[tuple[int, str]], parent: str, child: str,
                      open_line: int, minimum: int, maximum: int):
    md_path = ctx["md_path"]
    children: list[dict] = []
    idx = 0
    while idx < len(lines):
        text = lines[idx][1]
        if not text.strip():
            idx += 1
            continue
        fence_end = _fence_end(lines, idx)
        if fence_end is not None:
            _child_error(md_path, lines[idx][0], parent, child, text)
        raw_end = _raw_html_end(lines, idx)
        if raw_end is not None:
            _child_error(md_path, lines[idx][0], parent, child, text)
        opener = _directive_opener(text)
        if opener:
            name = opener.group(2)
            if name != child:
                raise RenderError(
                    md_path,
                    lines[idx][0],
                    f"{parent} expects :::{child} blocks, found :::{name}",
                )
            colon_len = len(opener.group(1))
            close_idx = _find_container_close(lines, idx, colon_len)
            if close_idx is None:
                raise RenderError(
                    md_path, lines[idx][0], f"unclosed :::{name} container inside {parent}"
                )
            info = (opener.group(3) or "").strip()
            if not info:
                raise RenderError(md_path, lines[idx][0], f":::{child} requires a title")
            children.append(
                {
                    "line": lines[idx][0],
                    "title": info,
                    "lines": lines[idx + 1 : close_idx],
                }
            )
            idx = close_idx + 1
            continue
        if _directive_closer(text):
            raise RenderError(md_path, lines[idx][0], f"unexpected closing ':' fence inside {parent}")
        _child_error(md_path, lines[idx][0], parent, child, text)
    if len(children) < minimum or len(children) > maximum:
        raise RenderError(
            md_path,
            open_line,
            f"{parent} requires {minimum} to {maximum} :::{child} blocks (found {len(children)})",
        )
    return children


def _group_token_units(tokens: list[Token]) -> list[list[Token]]:
    units: list[list[Token]] = []
    idx = 0
    while idx < len(tokens):
        token = tokens[idx]
        if token.level != 0:
            idx += 1
            continue
        if token.nesting == 1:
            unit = [token]
            idx += 1
            while idx < len(tokens):
                unit.append(tokens[idx])
                if tokens[idx].level == 0 and tokens[idx].nesting == -1:
                    idx += 1
                    break
                idx += 1
            units.append(unit)
        else:
            units.append([token])
            idx += 1
    return units


def _plain_inline(token: Token) -> str:
    parts: list[str] = []
    for child in token.children or []:
        if child.type in ("text", "code_inline", "term_role"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
        elif child.type == "image":
            parts.append(child.content)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _parse_blocks(ctx: dict, lines: list[tuple[int, str]], *, surface: str) -> list[Token]:
    md_path = ctx["md_path"]
    out: list[Token] = []
    md_lines: list[tuple[int, str]] = []

    def flush():
        if md_lines:
            out.extend(_parse_md_segment(ctx, md_lines))
            md_lines.clear()

    idx = 0
    while idx < len(lines):
        lineno, text = lines[idx]
        fence_end = _fence_end(lines, idx)
        if fence_end is not None:
            md_lines.extend(lines[idx:fence_end])
            idx = fence_end
            continue
        raw_end = _raw_html_end(lines, idx)
        if raw_end is not None:
            flush()
            out.append(_html_token("\n".join(t for _, t in lines[idx:raw_end])))
            idx = raw_end
            continue
        if _figure_start(text):
            fig_end = _figure_end(lines, idx)
            if fig_end - idx >= 2 and _contains_directive(lines[idx + 1 : fig_end - 1]):
                flush()
                out.append(_html_token(lines[idx][1]))
                out.extend(_parse_blocks(ctx, lines[idx + 1 : fig_end - 1], surface=surface))
                out.append(_html_token(lines[fig_end - 1][1]))
            else:
                flush()
                out.append(_html_token("\n".join(t for _, t in lines[idx:fig_end])))
            idx = fig_end
            continue
        opener = _directive_opener(text)
        if opener:
            flush()
            name = opener.group(2)
            colon_len = len(opener.group(1))
            info = (opener.group(3) or "").strip()
            if name not in DIRECTIVE_NAMES:
                _unknown_directive(md_path, lineno, name)
            close_idx = _find_container_close(lines, idx, colon_len)
            if close_idx is None:
                raise RenderError(md_path, lineno, f"unclosed :::{name} container (missing closing ':' fence)")
            inner = lines[idx + 1 : close_idx]
            widget_html = _render_directive(ctx, lineno, name, info, inner, surface)
            out.append(_html_token(widget_html))
            idx = close_idx + 1
            continue
        if _directive_closer(text):
            raise RenderError(md_path, lineno, "unexpected closing ':' fence without an opening directive")
        colon = COLON_RE.match(text.rstrip())
        if colon:
            tail = colon.group(2).strip()
            name = tail.split()[0] if tail else ":::"
            _unknown_directive(md_path, lineno, name)
        md_lines.append((lineno, text))
        idx += 1
    flush()
    return out


def _render_lines_html(ctx: dict, lines: list[tuple[int, str]], surface: str) -> str:
    return _render_tokens(ctx, _parse_blocks(ctx, lines, surface=surface))


def _render_marked_block(ctx: dict, lines: list[tuple[int, str]], surface: str, cls: str,
                         elem_id: str | None = None) -> str:
    tokens = _parse_blocks(ctx, lines, surface=surface)
    units = _group_token_units(tokens)
    visible = [unit for unit in units if _render_tokens(ctx, unit).strip()]
    if not visible:
        return ""
    if len(visible) == 1 and visible[0][0].type == "paragraph_open":
        opener = visible[0][0]
        opener.attrJoin("class", cls)
        if elem_id:
            opener.attrSet("id", elem_id)
        return _render_tokens(ctx, visible[0]).strip()
    inner = _render_tokens(ctx, tokens).strip()
    id_attr = f' id="{_escape(elem_id)}"' if elem_id else ""
    return f'<div class="{cls}"{id_attr}>{inner}</div>'


def _ref_attr(surface: str) -> str:
    return " data-ref-item" if surface == "reference" else ""


def _render_callout(ctx: dict, lineno: int, info: str, inner, surface: str) -> str:
    md_path = ctx["md_path"]
    parts = info.strip().split(None, 1)
    if not parts:
        raise RenderError(md_path, lineno, "callout requires '<kind> <Title>'")
    kind = parts[0].lower()
    if kind not in CALLOUT_KINDS:
        valid = ", ".join(sorted(CALLOUT_KINDS))
        raise RenderError(md_path, lineno, f"unknown callout kind {kind!r}; valid kinds: {valid}")
    title = parts[1].strip() if len(parts) > 1 else ""
    if not title:
        raise RenderError(md_path, lineno, "callout requires a non-empty title")
    norm = CALLOUT_KINDS[kind]
    body = _render_lines_html(ctx, inner, surface)
    return (
        f'<div class="callout callout-{norm}"{_ref_attr(surface)}>\n'
        f'<p class="callout-head">{_icon(norm)} {_escape(title)}</p>\n'
        f'<div class="callout-body">{body}</div>\n</div>'
    )


def _render_invariant(ctx: dict, lineno: int, info: str, inner, surface: str) -> str:
    title = info.strip()
    if not title:
        raise RenderError(ctx["md_path"], lineno, "invariant requires a title")
    body = _render_lines_html(ctx, inner, surface)
    return (
        f'<div class="invariant"{_ref_attr(surface)}>\n'
        f'<p class="invariant-head">{_icon("note")} {_escape(title)}</p>\n'
        f'<div class="invariant-body">{body}</div>\n</div>'
    )


def _parse_stepper_info(info: str):
    tokens = re.split(r"\s*\|\s*", info.strip())
    title = tokens[0].strip() if tokens else ""
    fig = None
    caption = None
    for token in tokens[1:]:
        lowered = token.lower()
        if lowered.startswith("fig:"):
            fig = token[4:].strip()
        elif lowered.startswith("caption:"):
            caption = token[8:].strip()
        elif caption is not None:
            caption = f"{caption} | {token}"
        else:
            title = f"{title} | {token}" if title else token
    return title, fig, caption


def _render_stepper(ctx: dict, lineno: int, info: str, inner, surface: str) -> str:
    md_path = ctx["md_path"]
    title, fig, caption = _parse_stepper_info(info)
    if not title:
        raise RenderError(md_path, lineno, "stepper requires a title")
    steps = _extract_children(ctx, inner, "stepper", "step", lineno, 2, 8)
    step_html = []
    for idx, step in enumerate(steps):
        body_tokens = _parse_blocks(ctx, step["lines"], surface=surface)
        last_para = None
        for token in body_tokens:
            if token.type == "paragraph_open" and token.level == 0:
                last_para = token
        if last_para is not None:
            last_para.attrJoin("class", "stepper-caption")
        body_html = _render_tokens(ctx, body_tokens).strip()
        hidden = "" if idx == 0 else " hidden"
        step_html.append(
            f'<div data-step{hidden}><p class="step-title">Step {idx + 1:02d} · '
            f'{_escape(step["title"])}</p>{body_html}</div>'
        )
    count = len(steps)
    sidx = ctx["counters"].get("stepper", 0) + 1
    ctx["counters"]["stepper"] = sidx
    lid = f"trace-{sidx}"
    if surface == "lesson":
        ctx["landmarks"].append(
            {
                "id": lid,
                "kind": "trace",
                "label": title if "trace" in title.lower() else f"Trace: {title}",
            }
        )
    ref = "" if (fig or caption) else _ref_attr(surface)
    stepper_id = "" if (fig or caption) else f' id="{lid}"'
    stepper = (
        f'<div class="learn-stepper"{stepper_id} role="group" aria-label="{_escape(title)}" tabindex="0"{ref}>\n'
        f'<div class="widget-head">{_icon("stepper")}'
        f'<p class="widget-title">{_escape(title)}</p>'
        f'<span class="widget-aside" data-stepper-status>STEP 01 / {count:02d}</span></div>\n'
        f'<div class="stepper-stage">{"".join(step_html)}</div>\n'
        '<div class="stepper-controls">'
        '<button type="button" class="btn-ghost" data-stepper-prev disabled>Prev</button>'
        '<button type="button" class="btn-ghost" data-stepper-next>Next</button>'
        "</div>\n</div>"
    )
    if fig or caption:
        fig_attr = _ref_attr(surface)
        fig_id = f'<span class="fig-id">{_escape(fig or "")}</span>' if fig else ""
        cap = f'<span>{_escape(caption or "")}</span>' if caption else ""
        return (
            f'<figure class="breakout" id="{lid}"{fig_attr}>{stepper}\n<figcaption>{fig_id}{cap}'
            '<span class="scroll-note">Swipe the trace sideways to see every step.</span>'
            "</figcaption>\n</figure>"
        )
    return stepper


def _render_compare(ctx: dict, lineno: int, info: str, inner, surface: str) -> str:
    md_path = ctx["md_path"]
    label = info.strip()
    if not label:
        raise RenderError(md_path, lineno, "compare requires an accessible label")
    tabs = _extract_children(ctx, inner, "compare", "tab", lineno, 2, 4)
    cidx = ctx["counters"].get("compare", 0)
    ctx["counters"]["compare"] = cidx + 1
    buttons = []
    panels = []
    for tidx, tab in enumerate(tabs):
        tid = f"tab-{cidx}-{tidx}"
        pid = f"panel-{cidx}-{tidx}"
        selected = "true" if tidx == 0 else "false"
        buttons.append(
            f'<button type="button" role="tab" id="{tid}" aria-controls="{pid}" '
            f'aria-selected="{selected}" data-compare-tab>{_escape(tab["title"])}</button>'
        )
        hidden = "" if tidx == 0 else " hidden"
        body = _render_lines_html(ctx, tab["lines"], surface)
        panels.append(
            f'<div role="tabpanel" id="{pid}" aria-labelledby="{tid}" '
            f'data-compare-panel{hidden}>{body}</div>'
        )
    return (
        f'<div class="learn-compare"{_ref_attr(surface)}>\n'
        f'<div class="compare-tabs" role="tablist" aria-label="{_escape(label)}">'
        f'{"".join(buttons)}</div>\n'
        f'{"".join(panels)}\n</div>'
    )


def _split_predict(ctx: dict, inner, open_line: int):
    md_path = ctx["md_path"]
    question_lines: list[tuple[int, str]] = []
    idx = 0
    answer_found = False
    answer_lines: list[tuple[int, str]] = []
    answer_line = open_line
    while idx < len(inner):
        fence_end = _fence_end(inner, idx)
        if fence_end is not None:
            question_lines.extend(inner[idx:fence_end])
            idx = fence_end
            continue
        raw_end = _raw_html_end(inner, idx)
        if raw_end is not None:
            question_lines.extend(inner[idx:raw_end])
            idx = raw_end
            continue
        opener = _directive_opener(inner[idx][1])
        if opener:
            name = opener.group(2)
            if name != "answer":
                raise RenderError(
                    md_path, inner[idx][0], f"predict only accepts :::answer (found :::{name})"
                )
            colon_len = len(opener.group(1))
            close_idx = _find_container_close(inner, idx, colon_len)
            if close_idx is None:
                raise RenderError(md_path, inner[idx][0], "unclosed :::answer container inside predict")
            if answer_found:
                raise RenderError(md_path, inner[idx][0], "predict may contain only one :::answer block")
            answer_found = True
            answer_line = inner[idx][0]
            answer_lines = inner[idx + 1 : close_idx]
            trailing = [line for line in inner[close_idx + 1 :] if line[1].strip()]
            if trailing:
                raise RenderError(md_path, trailing[0][0], "unexpected content after :::answer in predict")
            break
        if _directive_closer(inner[idx][1]):
            raise RenderError(md_path, inner[idx][0], "unexpected closing ':' fence inside predict")
        question_lines.append(inner[idx])
        idx += 1
    if not answer_found:
        raise RenderError(md_path, open_line, "predict requires a :::answer block")
    return question_lines, answer_lines, answer_line


def _render_predict(ctx: dict, lineno: int, info: str, inner, surface: str) -> str:
    md_path = ctx["md_path"]
    question_lines, answer_lines, answer_line = _split_predict(ctx, inner, lineno)
    placeholder = info.strip() or "Write your prediction first."
    pidx = ctx["counters"].get("predict", 0) + 1
    ctx["counters"]["predict"] = pidx
    lid = f"predict-{pidx}"
    if surface == "lesson":
        ctx["landmarks"].append({"id": lid, "kind": "predict", "label": "Predict"})
    qid = f"predict-question-{pidx}"
    question_html = _render_marked_block(ctx, question_lines, surface, "predict-question", qid)
    if not question_html:
        raise RenderError(md_path, lineno, "predict requires a non-empty question")
    answer_html = _render_lines_html(ctx, answer_lines, surface).strip()
    if not answer_html:
        raise RenderError(md_path, answer_line, "predict :::answer must not be empty")
    return (
        f'<div class="learn-predict" id="{lid}"{_ref_attr(surface)}>\n'
        f'<p class="widget-head">{_icon("predict")}'
        '<span class="widget-title">Predict before you read on</span></p>\n'
        '<div class="predict-body">\n'
        f"{question_html}\n"
        f'<textarea class="predict-input" data-predict-input rows="4" '
        f'aria-labelledby="{qid}" placeholder="{_escape(placeholder)}"></textarea>\n'
        '<div class="predict-controls">'
        f'<button type="button" class="btn-primary" data-predict-submit>{_icon("check")}'
        '<span data-predict-label>Lock prediction and reveal</span></button>'
        '<span class="predict-hint" aria-hidden="true">or Cmd/Ctrl + Enter</span>'
        "</div>\n"
        '<div class="predict-echo" data-predict-echo hidden aria-live="polite"></div>\n'
        '<div class="predict-answer" data-predict-answer hidden>'
        '<p class="predict-answer-title">The answer</p>'
        f"{answer_html}</div>\n</div>\n</div>"
    )


def _parse_quiz(ctx: dict, lineno: int, info: str, inner):
    md_path = ctx["md_path"]
    info = info.strip()
    question_lines: list[tuple[int, str]] = []
    question_inline = ""
    rest: list[tuple[int, str]] = []
    if info:
        question_inline = info
        rest = inner
    else:
        idx = 0
        while idx < len(inner):
            if BULLET_RE.match(inner[idx][1]):
                break
            question_lines.append(inner[idx])
            idx += 1
        rest = inner[idx:]
        if not any(text.strip() for _, text in question_lines):
            raise RenderError(md_path, lineno, "quiz requires a question before its option list")
    options: list[dict] = []
    current = None
    for line_no, text in rest:
        if not text.strip():
            continue
        match = BULLET_RE.match(text)
        if match:
            if current is not None:
                options.append(current)
            current = {
                "checked": match.group(1).lower() == "x",
                "offer": [match.group(2).strip()],
                "why": None,
                "line": line_no,
            }
            continue
        if current is None:
            raise RenderError(md_path, line_no, "quiz options must use '- [x]' or '- [ ]' bullets")
        why = WHY_RE.match(text)
        if why:
            if current["why"] is not None:
                raise RenderError(md_path, line_no, "quiz option has more than one why: feedback line")
            current["why"] = why.group(1).strip()
            continue
        stripped = text.strip()
        if current["why"] is not None:
            current["why"] = f'{current["why"]} {stripped}'.strip()
        else:
            current["offer"].append(stripped)
    if current is not None:
        options.append(current)
    if len(options) < 3:
        raise RenderError(md_path, lineno, f"quiz requires at least 3 options (found {len(options)})")
    correct = [opt for opt in options if opt["checked"]]
    if len(correct) != 1:
        err_line = correct[1]["line"] if len(correct) > 1 else lineno
        raise RenderError(
            md_path, err_line, f"quiz requires exactly one [x] option (found {len(correct)})"
        )
    for opt in options:
        if opt["why"] is None or not opt["why"].strip():
            raise RenderError(md_path, opt["line"], "quiz option requires a non-empty 'why:' feedback line")
        opt["offer_text"] = " ".join(opt["offer"]).strip()
    return question_inline, question_lines, options


def _render_quiz(ctx: dict, lineno: int, info: str, inner, surface: str) -> str:
    question_inline, question_lines, options = _parse_quiz(ctx, lineno, info, inner)
    qidx = ctx["counters"].get("quiz", 0) + 1
    ctx["counters"]["quiz"] = qidx
    lid = f"quiz-{qidx}"
    if surface == "lesson":
        ctx["landmarks"].append({"id": lid, "kind": "quiz", "label": "Quiz"})
    if question_inline:
        qhtml = _render_inline(ctx, question_inline, lineno)
        prompt = f'<p class="quiz-prompt">{qhtml}</p>'
    else:
        prompt = _render_marked_block(ctx, question_lines, surface, "quiz-prompt")
    buttons = []
    for opt in options:
        offer_html = _render_inline(ctx, opt["offer_text"], opt["line"])
        why_html = _render_inline(ctx, opt["why"], opt["line"])
        why_plain = _plain_text_from_html(why_html)
        correct = ' data-correct="true"' if opt["checked"] else ""
        buttons.append(
            f'<button type="button" data-quiz-option{correct} '
            f'data-feedback="{_escape(why_plain)}">'
            '<span class="quiz-key" data-quiz-key></span>'
            f'<span class="quiz-offer">{offer_html}</span>'
            f'<template data-feedback-html>{why_html}</template></button>'
        )
    return (
        f'<div class="learn-quiz" id="{lid}"{_ref_attr(surface)}>\n'
        f'<p class="widget-head">{_icon("note")}'
        '<span class="widget-title">Check: one question, six seconds</span>'
        f'<span class="widget-aside">keys 1 to {len(options)}</span></p>\n'
        f'<div class="quiz-body">{prompt}\n'
        f'<div class="quiz-options" data-quiz-options>{"".join(buttons)}</div>\n'
        '<p class="quiz-feedback" data-option-feedback hidden aria-live="polite"></p>\n'
        '<p class="quiz-hint">Options are shuffled on load, so position is never the hint.</p>\n'
        "</div>\n</div>"
    )


def _render_checkpoint(ctx: dict, lineno: int, info: str, inner, surface: str) -> str:
    md_path = ctx["md_path"]
    topic = ctx["topic"]
    tokens = [part.strip() for part in info.split(",") if part.strip()]
    subs = topic.get("subskills") or []
    names: list[str] = []
    matched_ids: list[str] = []
    for token in tokens:
        matched = None
        for sub in subs:
            if not isinstance(sub, dict):
                continue
            if str(sub.get("id") or "") == token or str(sub.get("name") or "").strip().lower() == token.lower():
                matched = sub
                break
        if matched is not None:
            names.append(str(matched.get("name") or matched.get("id") or token))
            matched_ids.append(str(matched.get("id") or token))
        elif subs:
            raise RenderError(
                md_path,
                lineno,
                f"unknown subskill {token!r} in checkpoint; register it via `library.py upsert-state`",
            )
        else:
            names.append(token)
    gate = _render_marked_block(ctx, inner, surface, "checkpoint-gate")
    if not gate:
        raise RenderError(md_path, lineno, "checkpoint requires a non-empty gate prompt")
    chapter_num = int(ctx.get("chapter_num") or 1)
    gate_plain = _plain_text_from_html(gate)
    if len(gate_plain) > 220:
        gate_plain = gate_plain[:219].rstrip() + "…"
    ids_part = f" [{', '.join(matched_ids)}]" if matched_ids else ""
    prompt_text = (
        f"learn {topic.get('slug') or 'topic'} checkpoint ch {chapter_num:02d}"
        f"{ids_part}: {gate_plain}"
    )
    badges = "".join(f'<span class="badge badge-soft">{_escape(name)}</span>' for name in names)
    cidx = ctx["counters"].get("checkpoint", 0) + 1
    ctx["counters"]["checkpoint"] = cidx
    lid = "checkpoint" if cidx == 1 else f"checkpoint-{cidx}"
    if surface == "lesson":
        ctx["landmarks"].append({"id": lid, "kind": "checkpoint", "label": "Terminal checkpoint"})
    return (
        f'<div class="learn-checkpoint" id="{lid}"{_ref_attr(surface)} data-prompt-text="{_escape(prompt_text)}">\n'
        f'<div class="widget-head">{_icon("terminal")}'
        '<span class="widget-title">Terminal checkpoint</span>'
        f'<span class="widget-aside">Chapter {chapter_num:02d}</span></div>\n'
        '<div class="checkpoint-body">'
        f"{gate}\n"
        f'<p class="checkpoint-skills">{badges}</p>\n'
        f'<p class="checkpoint-prompt">{_escape(prompt_text)}</p>\n'
        '<div class="checkpoint-actions">'
        f'<button type="button" class="btn-primary" data-copy-prompt>{_icon("copy")}'
        '<span data-copy-label>Copy checkpoint prompt</span></button>'
        '<span class="copy-state" aria-live="polite">Paste in your terminal session to continue</span>'
        "</div>\n</div>\n</div>"
    )


def _render_directive(ctx: dict, lineno: int, name: str, info: str, inner, surface: str) -> str:
    md_path = ctx["md_path"]
    if name == "callout":
        return _render_callout(ctx, lineno, info, inner, surface)
    if name == "invariant":
        return _render_invariant(ctx, lineno, info, inner, surface)
    if name == "stepper":
        return _render_stepper(ctx, lineno, info, inner, surface)
    if name == "compare":
        return _render_compare(ctx, lineno, info, inner, surface)
    if name == "predict":
        return _render_predict(ctx, lineno, info, inner, surface)
    if name == "quiz":
        return _render_quiz(ctx, lineno, info, inner, surface)
    if name == "checkpoint":
        return _render_checkpoint(ctx, lineno, info, inner, surface)
    _unknown_directive(md_path, lineno, name)


def _as_int(md_path: Path, line: int, value, field: str) -> int:
    if isinstance(value, bool):
        raise RenderError(md_path, line, f"{field} must be an integer")
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, str) and re.fullmatch(r"\s*-?\d+\s*", value):
        parsed = int(value.strip())
    elif isinstance(value, float) and value.is_integer():
        parsed = int(value)
    else:
        raise RenderError(md_path, line, f"{field} must be an integer")
    return parsed


def _as_bool(md_path: Path, line: int, value, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise RenderError(md_path, line, f"{field} must be true or false")


def _validate_scripts(md_path: Path, raw, line: int) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise RenderError(md_path, line, "scripts must be a list of .js filenames")
    base = md_path.parent.resolve()
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise RenderError(md_path, line, "scripts entries must be non-empty strings")
        rel = item.strip()
        if rel.startswith("/") or "\\" in rel or ".." in rel or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", rel):
            raise RenderError(md_path, line, f"invalid script path {rel!r}: use a sibling ./*.js file")
        if not rel.lower().endswith(".js"):
            raise RenderError(md_path, line, f"invalid script {rel!r}: scripts must be .js files")
        candidate = (md_path.parent / rel).resolve()
        if base != candidate.parent and base not in candidate.parents:
            raise RenderError(md_path, line, f"invalid script path {rel!r}: escapes the lesson directory")
        if not candidate.is_file():
            raise RenderError(md_path, line, f"script not found: {rel}")
        result.append(rel)
    return result


def _chapter_rel_file(chapter: dict) -> str:
    num = int(chapter.get("num") or 0)
    slug = str(chapter.get("slug") or f"chapter-{num:02d}")
    raw = str(chapter.get("file") or "").strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    if not raw:
        raw = f"lessons/{num:02d}-{slug}.html"
    if raw.lower().endswith(".md"):
        raw = raw[:-3] + ".html"
    if not raw.startswith("lessons/"):
        raw = f"lessons/{raw}"
    return raw


def _chapter_sibling_href(chapter: dict) -> str:
    rel = _chapter_rel_file(chapter)
    return rel[len("lessons/") :] if rel.startswith("lessons/") else rel


def _active_chapter(chapters: list[dict]):
    if not chapters:
        return None
    ordered = sorted(chapters, key=lambda ch: int(ch.get("num") or 0))
    for ch in ordered:
        if str(ch.get("status") or "") == "in_progress":
            return ch
    for ch in ordered:
        status = str(ch.get("status") or "planned")
        if status not in ("completed", "read", "planned"):
            return ch
    non_planned = [ch for ch in ordered if str(ch.get("status") or "planned") != "planned"]
    if non_planned:
        return non_planned[-1]
    return None


def _add_attr_to_first_tag(html_text: str, attr: str) -> str:
    stripped = html_text.lstrip()
    lead_len = len(html_text) - len(stripped)
    lead = html_text[:lead_len]
    if not stripped.startswith("<"):
        return html_text
    end = stripped.find(">")
    if end == -1:
        return html_text
    open_tag = stripped[: end + 1]
    if re.search(rf"\b{re.escape(attr)}\b", open_tag):
        return html_text
    if open_tag.endswith("/>"):
        open_tag = open_tag[:-2] + f" {attr}/>"
    else:
        open_tag = open_tag[:-1] + f" {attr}>"
    return lead + open_tag + stripped[end + 1 :]


def _render_reference_items(ctx: dict, tokens: list[Token]) -> str:
    units = _group_token_units(tokens)
    rendered: list[tuple[list[Token], str]] = []
    for unit in units:
        rendered.append((unit, _render_tokens(ctx, unit).strip()))
    out: list[str] = []
    idx = 0
    while idx < len(rendered):
        unit, content = rendered[idx]
        if not content:
            idx += 1
            continue
        first_type = unit[0].type
        lowered = re.sub(r"\s+", " ", content).strip().lower()
        if first_type == "heading_open" or lowered.startswith("<h"):
            out.append(content)
            idx += 1
            continue
        if first_type == "html_block" and lowered.startswith("<dl"):
            out.append(content)
            idx += 1
            continue
        is_svg = lowered.startswith("<svg")
        if is_svg and idx + 1 < len(rendered):
            next_content = rendered[idx + 1][1]
            next_low = re.sub(r"\s+", " ", next_content).strip().lower()
            if next_low.startswith("<p") and "scroll-note" in next_low.split(">", 1)[0]:
                out.append(f'<div data-ref-item>{content}\n{next_content}</div>')
                idx += 2
                continue
        if is_svg:
            out.append(f"<div data-ref-item>{content}</div>")
            idx += 1
            continue
        if lowered.startswith("<div") or lowered.startswith("<figure"):
            out.append(_add_attr_to_first_tag(content, "data-ref-item"))
            idx += 1
            continue
        out.append(f"<div data-ref-item>{content}</div>")
        idx += 1
    return "\n".join(out)


def _reference_sections(ctx: dict, tokens: list[Token], glossary_entries: list[dict]):
    starts: list[int] = []
    for idx, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag == "h2" and token.level == 0:
            starts.append(idx)
    sections: list[dict] = []
    html_parts: list[str] = []
    used_ids: set[str] = set()

    def unique_id(title: str) -> str:
        base = _slugify(title)
        candidate = base
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base}-{suffix}"
            suffix += 1
        used_ids.add(candidate)
        return candidate

    def add_section(title: str, title_html: str, body_tokens: list[Token]):
        sid = unique_id(title)
        items_html = _render_reference_items(ctx, body_tokens) if body_tokens else ""
        sections.append({"num_pad": f"{len(sections) + 1:02d}", "id": sid, "title": title})
        html_parts.append(
            f'<section data-ref-section id="{_escape(sid)}">\n{title_html}\n{items_html}\n</section>'
        )

    if starts:
        preamble = tokens[: starts[0]]
        if preamble and _render_tokens(ctx, preamble).strip():
            add_section("Overview", "<h2>Overview</h2>", preamble)
        for pos, start in enumerate(starts):
            end = starts[pos + 1] if pos + 1 < len(starts) else len(tokens)
            heading_tokens = tokens[start : start + 3]
            inline_token = heading_tokens[1] if len(heading_tokens) > 1 else None
            title = _plain_inline(inline_token) if inline_token is not None else "Section"
            title_html = _render_tokens(ctx, heading_tokens).strip()
            add_section(title, title_html, tokens[start + 3 : end])
    else:
        if tokens and _render_tokens(ctx, tokens).strip():
            add_section("Overview", "<h2>Overview</h2>", tokens)
    manual_glossary = any(
        sec["id"] == "glossary" or sec["title"].strip().lower() == "glossary" for sec in sections
    )
    render_auto_glossary = bool(glossary_entries) and not manual_glossary
    if render_auto_glossary:
        sections.append(
            {"num_pad": f"{len(sections) + 1:02d}", "id": "glossary", "title": "Glossary"}
        )
    return "\n".join(html_parts), sections, render_auto_glossary


def _lesson_chapter_num(md_path: Path, meta: dict, key_lines: dict[str, int]) -> int:
    if "chapter" in meta:
        line = key_lines.get("chapter", 1)
        chapter = _as_int(md_path, line, meta.get("chapter"), "chapter")
        if chapter < 1:
            raise RenderError(md_path, line, f"chapter must be >= 1 (got {chapter})")
        return chapter
    match = re.match(r"^(\d+)-", md_path.name)
    if match:
        chapter = int(match.group(1))
        if chapter >= 1:
            return chapter
    raise RenderError(
        md_path,
        1,
        "lesson frontmatter requires chapter (integer >= 1) or a filename starting with NN-",
    )


def _normalize_layer(meta: dict, chapter_num: int, total_chapters: int) -> str:
    raw = meta.get("layer")
    if raw is None or not str(raw).strip():
        return f"Layer {chapter_num} of {total_chapters}"
    text = str(raw).strip()
    match = re.match(r"^(?i:layer\s+)?(\d+)\s+of\s+(\d+)$", text)
    if match:
        return f"Layer {match.group(1)} of {match.group(2)}"
    return text


def _validate_frontmatter_common(md_path: Path, meta: dict, key_lines: dict[str, int], surface: str):
    title_line = key_lines.get("title", 1)
    title = meta.get("title")
    if not isinstance(title, str) or not title.strip():
        raise RenderError(md_path, title_line, "title is required and must be a non-empty string")
    math_line = key_lines.get("math", 1)
    math = _as_bool(md_path, math_line, meta.get("math", False), "math")
    scripts_line = key_lines.get("scripts", 1)
    scripts = _validate_scripts(md_path, meta.get("scripts"), scripts_line)
    return title.strip(), math, scripts


def _prose_word_count_from_html(body_html: str) -> int:
    cleaned = re.sub(r"<pre\b.*?</pre>", " ", body_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<svg\b.*?</svg>", " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<script\b.*?</script>", " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<template\b.*?</template>", " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r'<p class="widget-head">.*?</p>', " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r'<div class="widget-head">.*?</div>', " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r'<p class="quiz-hint">.*?</p>', " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r'<div class="checkpoint-actions">.*?</div>', " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    text = _plain_text_from_html(cleaned)
    return len(re.findall(r"[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*", text))


def _check_leaked_term_roles(md_path: Path, body_html: str, default_line: int) -> None:
    without_pre = re.sub(r"<pre\b.*?</pre>", " ", body_html, flags=re.IGNORECASE | re.DOTALL)
    if "{term}" not in without_pre:
        return
    raise RenderError(
        md_path,
        default_line,
        "literal '{term}' found in rendered HTML (remove surrounding backticks around {term}`...`)",
    )


_LOCAL_LINK_RE = re.compile(
    r'<a\b[^>]*\bhref=(["\'])(\.\./(?:labs|sources)/[^"\']*)\1',
    re.IGNORECASE,
)


def _check_local_links(md_path: Path, body_html: str, default_line: int) -> None:
    for match in _LOCAL_LINK_RE.finditer(body_html):
        href = html.unescape(match.group(2)).split("#", 1)[0].split("?", 1)[0]
        if not href:
            continue
        target = md_path.parent / href
        if not target.exists():
            raise RenderError(
                md_path,
                default_line,
                f"broken local link {href!r}: target not found",
            )


def _build_sources(md_path: Path, meta: dict, key_lines: dict[str, int], footnotes: list[dict]):
    sources_line = key_lines.get("sources", 1)
    raw_sources = meta.get("sources")
    sources: list[dict] = []
    seen: set[str] = set()
    if raw_sources is not None:
        if not isinstance(raw_sources, list):
            raise RenderError(md_path, sources_line, "sources must be a list of objects")
        for raw in raw_sources:
            if not isinstance(raw, dict):
                raise RenderError(md_path, sources_line, "each source must be an object with id, title, body")
            sid_raw = raw.get("id")
            if sid_raw is None or not str(sid_raw).strip():
                raise RenderError(md_path, sources_line, "source entries require a non-empty id")
            sid = str(sid_raw).strip()
            if sid in seen:
                raise RenderError(md_path, sources_line, f"duplicate source id {sid!r}")
            seen.add(sid)
            title_raw = raw.get("title")
            title = str(title_raw).strip() if title_raw is not None else ""
            if not title:
                title = f"Source [{sid}]"
            body_raw = raw.get("body", "")
            if body_raw is None:
                body_raw = ""
            if not isinstance(body_raw, str):
                raise RenderError(md_path, sources_line, f"source {sid!r} body must be a string")
            sources.append({"id": sid, "title": title, "body": body_raw, "line": sources_line})
    for definition in footnotes:
        sid = definition["id"]
        if sid in seen:
            continue
        seen.add(sid)
        sources.append(definition)
    by_id = {}
    for idx, source in enumerate(sources):
        source["num"] = idx + 1
        entry = dict(source)
        by_id[source["id"]] = entry
    return sources, by_id


def _build_sidenotes(ctx: dict, meta: dict, key_lines: dict[str, int], surface: str,
                     sources: list[dict], sources_by_id: dict) -> list[dict]:
    md_path = ctx["md_path"]
    notes_line = key_lines.get("sidenotes", 1)
    raw_notes = meta.get("sidenotes")
    first_anchors = ctx["env"].get("cite_first_anchor") or {}
    manual: list[dict] = []
    prev_flag = ctx["env"].get("in_sidenotes", False)
    ctx["env"]["in_sidenotes"] = True
    try:
        if raw_notes is not None:
            if not isinstance(raw_notes, list):
                raise RenderError(md_path, notes_line, "sidenotes must be a list of objects")
            for raw in raw_notes:
                if not isinstance(raw, dict):
                    raise RenderError(md_path, notes_line, "each sidenote must be an object")
                title_raw = raw.get("title")
                if not isinstance(title_raw, str) or not title_raw.strip():
                    raise RenderError(md_path, notes_line, "sidenotes entries require a non-empty title")
                body_raw = raw.get("body", "")
                if body_raw is None:
                    body_raw = ""
                if not isinstance(body_raw, str):
                    raise RenderError(md_path, notes_line, "sidenote body must be a string")
                cite_id = None
                cite_num = None
                cite_href = None
                cite_raw = raw.get("cite")
                if cite_raw is not None and str(cite_raw).strip():
                    cite_id = str(cite_raw).strip()
                    source = sources_by_id.get(cite_id)
                    if source is None:
                        raise RenderError(
                            md_path, notes_line, f"sidenote cite refers to unknown source id {cite_id!r}"
                        )
                    cite_num = source["num"]
                    cite_href = first_anchors.get(cite_id)
                term_value = None
                term_raw = raw.get("term")
                if term_raw is not None and str(term_raw).strip():
                    candidate = str(term_raw).strip()
                    if _normalize_term(candidate) not in ctx["env"]["glossary"]:
                        raise RenderError(
                            md_path,
                            notes_line,
                            f"unknown glossary term {candidate!r} in sidenote; register it via `library.py upsert-state`",
                        )
                    term_value = candidate
                id_raw = raw.get("id")
                id_value = str(id_raw).strip() if id_raw is not None and str(id_raw).strip() else None
                body_html = Markup(_render_md_text(ctx, body_raw, notes_line))
                manual.append(
                    {
                        "id": id_value,
                        "cite_num": cite_num,
                        "cite_href": cite_href,
                        "cite_source_id": cite_id,
                        "term": term_value,
                        "title": title_raw.strip(),
                        "body_html": body_html,
                        "_cite_id": cite_id,
                    }
                )
        covered = {
            (note["_cite_id"], note["title"])
            for note in manual
            if note["_cite_id"] is not None
        }
        auto_sources: list[dict] = []
        for source in sources:
            if (source["id"], source["title"]) in covered:
                continue
            body_html = Markup(_render_md_text(ctx, source["body"], source["line"]))
            auto_sources.append(
                {
                    "id": f"source-{source['id']}",
                    "cite_num": source["num"],
                    "cite_href": first_anchors.get(source["id"]),
                    "cite_source_id": source["id"],
                    "term": None,
                    "title": source["title"],
                    "body_html": body_html,
                }
            )
        return auto_sources + manual
    finally:
        ctx["env"]["in_sidenotes"] = prev_flag


def _lesson_nav(chapters: list[dict], chapter_num: int):
    ordered = sorted(chapters, key=lambda ch: int(ch.get("num") or 0))
    nav = []
    current_pos = None
    for idx, ch in enumerate(ordered):
        num = int(ch.get("num") or 0)
        status = str(ch.get("status") or "planned")
        nav.append(
            {
                "num_pad": f"{num:02d}",
                "title": str(ch.get("title") or f"Chapter {num:02d}"),
                "href": _chapter_sibling_href(ch),
                "status": status,
                "is_current": num == chapter_num,
                "_is_planned": status == "planned",
                "_num": num,
            }
        )
        if num == chapter_num:
            current_pos = idx
    prev_entry = None
    next_entry = None
    if current_pos is not None:
        if current_pos > 0:
            prev_entry = nav[current_pos - 1]
        if current_pos + 1 < len(nav):
            next_entry = nav[current_pos + 1]
    else:
        lower = [entry for entry in nav if entry["_num"] < chapter_num]
        higher = [entry for entry in nav if entry["_num"] > chapter_num]
        if lower:
            prev_entry = lower[-1]
        if higher:
            next_entry = higher[0]

    def public(entry):
        if entry is None:
            return None
        return {
            "num_pad": entry["num_pad"],
            "title": entry["title"],
            "href": entry["href"],
            "is_planned": entry["_is_planned"],
        }

    public_nav = [
        {k: v for k, v in entry.items() if not k.startswith("_")}
        for entry in nav
    ]
    return public_nav, public(prev_entry), public(next_entry)


_SVG_TAG_RE = re.compile(r"<svg\b[^>]*class=[\"'][^\"']*\bdiagram\b[^\"']*[\"'][^>]*>.*?</svg>", re.DOTALL | re.IGNORECASE)


def _svg_num(val: str | None, default: float = 0.0) -> float:
    if not val:
        return default
    m = re.match(r"[-+]?\d*\.?\d+", str(val).strip())
    return float(m.group(0)) if m else default


def _svg_text_content(el) -> str:
    return " ".join("".join(el.itertext()).split())


def _svg_boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 1.5) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return (min(ax1, bx1) - max(ax0, bx0)) > pad and (min(ay1, by1) - max(ay0, by0)) > pad


def _check_svg_diagrams(
    md_path: Path,
    body_html: str,
    body_lines: list[tuple[int, str]] | None = None,
) -> None:
    import math
    import xml.etree.ElementTree as ET

    svg_source_lines = [
        line_no
        for line_no, line_text in (body_lines or [])
        if re.search(r"<svg\b", line_text, re.IGNORECASE)
    ]
    svg_seq = 0
    seen_marker_ids: set[str] = set()
    allowed_colors = {"none", "currentcolor", "context-stroke", "context-fill", "transparent"}

    def _color_ok(value: str) -> bool:
        stripped = value.strip()
        if stripped.lower() in allowed_colors:
            return True
        return bool(re.match(r"^(?:url|var)\(.*\)$", stripped, re.IGNORECASE))

    def _mat_mul(m1, m2):
        a1, b1, c1, d1, e1, f1 = m1
        a2, b2, c2, d2, e2, f2 = m2
        return (
            a1 * a2 + c1 * b2,
            b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2,
            b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1,
            b1 * e2 + d1 * f2 + f1,
        )

    def _parse_transform(tr: str, mat):
        out = mat
        for name, argstr in re.findall(r"(translate|scale|rotate|matrix)\s*\(([^)]*)\)", tr or ""):
            nums = [float(n) for n in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", argstr)]
            if name == "translate" and nums:
                fn = (1.0, 0.0, 0.0, 1.0, nums[0], nums[1] if len(nums) > 1 else 0.0)
            elif name == "scale" and nums:
                sx = nums[0]
                sy = nums[1] if len(nums) > 1 else sx
                fn = (sx, 0.0, 0.0, sy, 0.0, 0.0)
            elif name == "rotate" and nums:
                ang = math.radians(nums[0])
                ca, sa = math.cos(ang), math.sin(ang)
                fn = (ca, sa, -sa, ca, 0.0, 0.0)
                if len(nums) >= 3:
                    cx, cy = nums[1], nums[2]
                    fn = _mat_mul(
                        _mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), fn),
                        (1.0, 0.0, 0.0, 1.0, -cx, -cy),
                    )
            elif name == "matrix" and len(nums) == 6:
                fn = tuple(nums)
            else:
                continue
            out = _mat_mul(out, fn)
        return out

    def _apply(mat, x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f = mat
        return (a * x + c * y + e, b * x + d * y + f)

    for match in _SVG_TAG_RE.finditer(body_html):
        raw_svg = match.group(0)
        svg_line = svg_source_lines[svg_seq] if svg_seq < len(svg_source_lines) else 1
        svg_seq += 1
        # Unescape named HTML entities except the XML built-ins before parsing.
        cleaned = re.sub(
            r"&([A-Za-z][A-Za-z0-9]+);",
            lambda m: m.group(0)
            if m.group(1) in ("amp", "lt", "gt", "quot", "apos")
            else html.unescape(m.group(0)),
            raw_svg,
        )
        cleaned = re.sub(r'\s+xmlns="[^"]*"', "", cleaned, count=1)
        try:
            root = ET.fromstring(cleaned)
        except ET.ParseError as exc:
            raise RenderError(md_path, svg_line, f"malformed SVG XML: {exc}") from exc

        fig_id = root.attrib.get("aria-labelledby") or "diagram"
        if "width" in root.attrib or "height" in root.attrib:
            raise RenderError(
                md_path,
                svg_line,
                f"SVG diagram ({fig_id}) must not set fixed width/height; use viewBox only",
            )
        if (root.attrib.get("role") or "").strip() != "img":
            raise RenderError(md_path, svg_line, f'SVG diagram ({fig_id}) must set role="img"')
        aria_labelledby = (root.attrib.get("aria-labelledby") or "").strip()
        if not aria_labelledby:
            raise RenderError(
                md_path, svg_line, f"SVG diagram ({fig_id}) requires non-empty aria-labelledby"
            )
        title_ids = {
            (el.attrib.get("id") or "").strip()
            for el in root.iter()
            if el.tag.split("}")[-1].lower() == "title"
        }
        if not any(tid and tid in aria_labelledby.split() for tid in title_ids):
            raise RenderError(
                md_path,
                svg_line,
                f"SVG diagram ({fig_id}) requires a <title> whose id matches aria-labelledby",
            )
        vb = (root.attrib.get("viewBox") or "").strip()
        vb_match = re.match(
            r"^([-+]?\d*\.?\d+)[\s,]+([-+]?\d*\.?\d+)[\s,]+([-+]?\d*\.?\d+)[\s,]+([-+]?\d*\.?\d+)$",
            vb,
        )
        if not vb_match:
            raise RenderError(
                md_path,
                svg_line,
                f"SVG diagram ({fig_id}) requires a valid 4-number viewBox (got {vb!r})",
            )
        vb_x, vb_y, vb_w, vb_h = (float(vb_match.group(i)) for i in range(1, 5))
        if vb_w <= 0 or vb_h <= 0:
            raise RenderError(
                md_path, svg_line, f"SVG diagram ({fig_id}) viewBox width/height must be positive"
            )

        rects: list[tuple[float, float, float, float]] = []
        texts: list[tuple[str, tuple[float, float, float, float], tuple[float, float], bool]] = []

        def _check_element_colors(el) -> None:
            for attr in ("fill", "stroke"):
                val = el.attrib.get(attr)
                if val is not None and not _color_ok(val):
                    raise RenderError(
                        md_path,
                        svg_line,
                        f"SVG diagram ({fig_id}) inline color {attr}={val!r} is banned; use a CSS class",
                    )
            style = el.attrib.get("style")
            if style:
                for decl in style.split(";"):
                    if ":" not in decl:
                        continue
                    prop, val = decl.split(":", 1)
                    if (
                        prop.strip().lower()
                        in ("fill", "stroke", "color", "background", "background-color")
                        and not _color_ok(val)
                    ):
                        raise RenderError(
                            md_path,
                            svg_line,
                            f"SVG diagram ({fig_id}) inline color in style {decl.strip()!r} is banned; use a CSS class",
                        )

        def _add_text_segment(txt, seg_x, seg_y, seg_fs, seg_cls, seg_anchor, mat) -> float:
            char_w = seg_fs * (0.68 if "d-label-strong" in seg_cls else 0.615)
            w = len(txt) * char_w
            if seg_anchor == "middle":
                lx0, lx1, lcx = seg_x - w / 2.0, seg_x + w / 2.0, seg_x
                end_x = seg_x + w / 2.0
            elif seg_anchor == "end":
                lx0, lx1, lcx = seg_x - w, seg_x, seg_x - w / 2.0
                end_x = seg_x
            else:
                lx0, lx1, lcx = seg_x, seg_x + w, seg_x + w / 2.0
                end_x = seg_x + w
            ly0, ly1 = seg_y - seg_fs * 0.85, seg_y + seg_fs * 0.25
            lcy = (ly0 + ly1) / 2.0
            corners = [
                _apply(mat, px, py)
                for px, py in ((lx0, ly0), (lx1, ly0), (lx0, ly1), (lx1, ly1))
            ]
            xs = [p[0] for p in corners]
            ys = [p[1] for p in corners]
            box = (min(xs), min(ys), max(xs), max(ys))
            center = _apply(mat, lcx, lcy)
            angle = math.degrees(math.atan2(mat[1], mat[0]))
            rotated = abs(math.sin(math.radians(angle))) > 0.01
            texts.append((txt, box, center, rotated))
            return end_x

        def _walk(node, mat) -> None:
            mat = _parse_transform(node.attrib.get("transform") or "", mat)
            tag = node.tag.split("}")[-1].lower()
            if tag == "rect":
                rx = _svg_num(node.attrib.get("x"))
                ry = _svg_num(node.attrib.get("y"))
                rw = _svg_num(node.attrib.get("width"))
                rh = _svg_num(node.attrib.get("height"))
                if rw > 0 and rh > 0:
                    corners = [
                        _apply(mat, px, py)
                        for px, py in ((rx, ry), (rx + rw, ry), (rx, ry + rh), (rx + rw, ry + rh))
                    ]
                    xs = [p[0] for p in corners]
                    ys = [p[1] for p in corners]
                    rects.append((min(xs), min(ys), max(xs), max(ys)))
            elif tag == "marker":
                mid = (node.attrib.get("id") or "").strip()
                if mid:
                    if mid in seen_marker_ids:
                        raise RenderError(
                            md_path,
                            svg_line,
                            f"SVG diagram ({fig_id}) duplicate marker id {mid!r}",
                        )
                    seen_marker_ids.add(mid)
            elif tag == "text":
                p_x = _svg_num(node.attrib.get("x")) + _svg_num(node.attrib.get("dx"))
                p_y = _svg_num(node.attrib.get("y")) + _svg_num(node.attrib.get("dy"))
                base_cls = node.attrib.get("class") or ""
                base_fs = _svg_num(
                    node.attrib.get("font-size"), 12.5 if "d-label" in base_cls else 13.0
                )
                base_anchor = (node.attrib.get("text-anchor") or "start").strip().lower()
                tspans = [
                    child for child in node if child.tag.split("}")[-1].lower() == "tspan"
                ]
                if not tspans:
                    txt = _svg_text_content(node)
                    if txt:
                        _add_text_segment(txt, p_x, p_y, base_fs, base_cls, base_anchor, mat)
                else:
                    cursor_x, cursor_y = p_x, p_y
                    lead = " ".join((node.text or "").split())
                    if lead:
                        cursor_x = _add_text_segment(
                            lead, cursor_x, cursor_y, base_fs, base_cls, base_anchor, mat
                        )
                    for child in node:
                        if child.tag.split("}")[-1].lower() == "tspan":
                            c_cls = child.attrib.get("class") or base_cls
                            c_fs = _svg_num(child.attrib.get("font-size"), base_fs)
                            c_anchor = (
                                (child.attrib.get("text-anchor") or base_anchor).strip().lower()
                            )
                            if child.attrib.get("x") is not None:
                                cursor_x = _svg_num(child.attrib.get("x"))
                            cursor_x += _svg_num(child.attrib.get("dx"))
                            if child.attrib.get("y") is not None:
                                cursor_y = _svg_num(child.attrib.get("y"))
                            cursor_y += _svg_num(child.attrib.get("dy"))
                            txt = " ".join("".join(child.itertext()).split())
                            if txt:
                                cursor_x = _add_text_segment(
                                    txt, cursor_x, cursor_y, c_fs, c_cls, c_anchor, mat
                                )
                        tail = " ".join((child.tail or "").split())
                        if tail:
                            cursor_x = _add_text_segment(
                                tail, cursor_x, cursor_y, base_fs, base_cls, base_anchor, mat
                            )
            _check_element_colors(node)
            for child in node:
                _walk(child, mat)

        _walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))

        for txt, (x0, y0, x1, y1), (cx, cy), rotated in texts:
            if rotated:
                if not (vb_x <= cx <= vb_x + vb_w and vb_y <= cy <= vb_y + vb_h):
                    raise RenderError(
                        md_path,
                        svg_line,
                        f"SVG diagram ({fig_id}) rotated text {txt!r} center outside viewBox: "
                        f"({cx:.0f}, {cy:.0f})",
                    )
                continue
            if x0 < vb_x - 2 or x1 > vb_x + vb_w + 2 or y0 < vb_y - 2 or y1 > vb_y + vb_h + 2:
                raise RenderError(
                    md_path,
                    svg_line,
                    f"SVG diagram ({fig_id}) text {txt!r} overflows viewBox ({vb_w:.0f}x{vb_h:.0f}): "
                    f"[{x0:.0f}..{x1:.0f}, {y0:.0f}..{y1:.0f}]",
                )

        for i in range(len(texts)):
            t1, b1, _, rot1 = texts[i]
            if rot1:
                continue
            for j in range(i + 1, len(texts)):
                t2, b2, _, rot2 = texts[j]
                if rot2:
                    continue
                if _svg_boxes_overlap(b1, b2, pad=1.5):
                    raise RenderError(
                        md_path,
                        svg_line,
                        f"SVG diagram ({fig_id}) overlapping text: {t1!r} and {t2!r}",
                    )

        for txt, box, (cx, cy), rotated in texts:
            if rotated:
                continue
            containing = [
                rect for rect in rects if rect[0] <= cx <= rect[2] and rect[1] <= cy <= rect[3]
            ]
            own = (
                min(containing, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
                if containing
                else None
            )
            if own is not None:
                rx0, ry0, rx1, ry1 = own
                if box[0] < rx0 - 2.0 or box[2] > rx1 + 2.0:
                    raise RenderError(
                        md_path,
                        svg_line,
                        f"SVG diagram ({fig_id}) text {txt!r} overflows its box "
                        f"[{rx0:.0f},{ry0:.0f}..{rx1:.0f},{ry1:.0f}]: x [{box[0]:.0f}..{box[2]:.0f}]",
                    )
            for rect in rects:
                if own is not None and rect == own:
                    continue
                rx0, ry0, rx1, ry1 = rect
                if _svg_boxes_overlap(box, (rx0, ry0, rx1, ry1), pad=2.0):
                    raise RenderError(
                        md_path,
                        svg_line,
                        f"SVG diagram ({fig_id}) text {txt!r} collides with box [{rx0:.0f},{ry0:.0f}..{rx1:.0f},{ry1:.0f}]",
                    )


@dataclass
class CompiledFile:
    md_path: Path
    out_path: Path
    html: str
    surface: str
    word_count: int | None
    warnings: list[str]


def compile_markdown_file(
    md_path: Path,
    topic: dict,
    templates_dir: Path = TEMPLATES_DIR,
    *,
    allow_short: bool = False,
) -> CompiledFile:
    md_path = Path(md_path)
    text = md_path.read_text(encoding="utf-8")
    meta, body_lines, key_lines, _body_text = _split_frontmatter(md_path, text)
    explicit_surface = meta.get("surface")
    if explicit_surface in ("lesson", "reference"):
        surface = str(explicit_surface)
    elif md_path.parent.name == "reference" or md_path.stem.startswith("reference"):
        surface = "reference"
    else:
        surface = "lesson"

    plain_md = MarkdownIt("commonmark", {"html": True}).enable("table")
    glossary_index, glossary_entries = _build_glossary(topic, plain_md)
    footnotes = _extract_footnotes(md_path, body_lines)
    title, math, scripts = _validate_frontmatter_common(md_path, meta, key_lines, surface)
    warnings: list[str] = []
    word_count: int | None = None

    chapters = [ch for ch in (topic.get("chapters") or []) if isinstance(ch, dict)]
    if surface == "lesson":
        chapter_num = _lesson_chapter_num(md_path, meta, key_lines)
        chapter_entry = next(
            (ch for ch in chapters if int(ch.get("num") or 0) == chapter_num), None
        )
        if chapter_entry is not None:
            expected_file = f"lessons/{md_path.stem}.html"
            actual_file = _chapter_rel_file(chapter_entry)
            if actual_file != expected_file:
                warnings.append(
                    f"chapter {chapter_num:02d} topic.json file {actual_file!r} does not match "
                    f"rendered lesson file {expected_file!r}"
                )
            if str(chapter_entry.get("status") or "planned") == "planned":
                warnings.append(
                    f"chapter {chapter_num:02d} is marked planned in topic.json but a lesson "
                    "file is being rendered"
                )
    else:
        active = _active_chapter(chapters)
        chapter_num = int(active.get("num") or 0) if active is not None else 1

    sources, sources_by_id = _build_sources(md_path, meta, key_lines, footnotes)
    topic_dir = md_path.parent.parent
    ctx = {
        "md_path": md_path,
        "topic": topic,
        "repos": _discover_repo_bases(topic, md_path),
        "topic_dir": topic_dir,
        "surface": surface,
        "chapter_num": chapter_num,
        "plain_md": plain_md,
        "counters": {},
        "landmarks": [],
        "env": {
            "md_path": md_path,
            "glossary": glossary_index,
            "sources_by_id": sources_by_id,
            "surface": surface,
            "body_line_offset": body_lines[0][0] if body_lines else 1,
        },
    }
    ctx["md"] = _make_md(ctx)

    body_tokens = _parse_blocks(ctx, body_lines, surface=surface)
    jinja = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
    )
    horizon_value = str(topic.get("horizon") or "").strip().lower()
    horizon_label = {
        "sprint": "Sprint",
        "intensive": "Intensive",
        "course": "Course",
    }.get(horizon_value, horizon_value.replace("_", " ").title() if horizon_value else "Sprint")
    default_line = body_lines[0][0] if body_lines else 1

    if surface == "lesson":
        toc: list[dict] = []
        used_ids: set[str] = set()
        first_top_h2 = None
        for idx, token in enumerate(body_tokens):
            if token.type == "heading_open" and token.tag == "h2" and token.level == 0:
                if first_top_h2 is None:
                    first_top_h2 = idx
                inline_token = body_tokens[idx + 1] if idx + 1 < len(body_tokens) else None
                heading_text = _plain_inline(inline_token) if inline_token is not None else ""
                base = _slugify(heading_text)
                slug = base
                suffix = 2
                while slug in used_ids:
                    slug = f"{base}-{suffix}"
                    suffix += 1
                used_ids.add(slug)
                token.attrSet("id", slug)
                toc.append(
                    {
                        "num_pad": f"{len(toc) + 1:02d}",
                        "id": slug,
                        "title": heading_text,
                    }
                )
        limit = first_top_h2 if first_top_h2 is not None else len(body_tokens)
        for idx in range(limit):
            token = body_tokens[idx]
            if token.type == "paragraph_open" and token.level == 0:
                token.attrJoin("class", "lede")
                break
        body_html = Markup(_render_tokens(ctx, body_tokens))
        word_count = _prose_word_count_from_html(str(body_html))
        threshold = 500 if "refresher" in md_path.stem.lower() else 1500
        if not allow_short and word_count < threshold:
            raise RenderError(
                md_path,
                default_line,
                f"lesson is too short: {word_count} words (requires at least {threshold}); "
                "pass --allow-short only for intentional stubs",
            )
        if word_count > 3000:
            warnings.append(
                f"lesson has {word_count} rendered prose words (over 3,000); consider splitting it"
            )
        _check_leaked_term_roles(md_path, str(body_html), default_line)
        _check_local_links(md_path, str(body_html), default_line)
        _check_svg_diagrams(md_path, str(body_html), body_lines)

        landmarks = [dict(item) for item in ctx["landmarks"]]
        kind_counts: dict[str, int] = {}
        for item in landmarks:
            if item["kind"] in ("predict", "quiz", "checkpoint"):
                kind_counts[item["kind"]] = kind_counts.get(item["kind"], 0) + 1
        kind_seen: dict[str, int] = {}
        for item in landmarks:
            kind = item["kind"]
            if kind_counts.get(kind, 0) > 1:
                kind_seen[kind] = kind_seen.get(kind, 0) + 1
                item["label"] = f'{item["label"]} {kind_seen[kind]}'

        chapter_terms: list[dict] = []
        for entry in glossary_entries:
            raw_chapter = entry.get("chapter")
            if isinstance(raw_chapter, bool):
                continue
            try:
                entry_chapter = int(raw_chapter)
            except (TypeError, ValueError):
                continue
            if entry_chapter == chapter_num:
                chapter_terms.append(entry)

        total_chapters = max([chapter_num] + [int(ch.get("num") or 0) for ch in chapters] + [len(chapters)])
        layer_label = _normalize_layer(meta, chapter_num, total_chapters)
        read_line = key_lines.get("read_minutes", 1)
        read_minutes = _as_int(md_path, read_line, meta.get("read_minutes", 15), "read_minutes")
        if read_minutes < 1:
            raise RenderError(md_path, read_line, "read_minutes must be >= 1")
        description = meta.get("description")
        if description is None or not str(description).strip():
            description = str(topic.get("mission") or "")
        else:
            description = str(description).strip()
        chapters_nav, prev_chapter, next_chapter = _lesson_nav(chapters, chapter_num)
        subskills_view = []
        for sub in topic.get("subskills") or []:
            if not isinstance(sub, dict):
                continue
            level = int(sub.get("level") or 0)
            subskills_view.append(
                {
                    "id": str(sub.get("id") or ""),
                    "name": str(sub.get("name") or sub.get("id") or "Subskill"),
                    "level": level,
                    "pct": max(0, min(100, round(level * 100 / 5))),
                    "rusty": bool(sub.get("rusty")),
                    "deferred": bool(sub.get("deferred")),
                }
            )
        sidenotes = _build_sidenotes(ctx, meta, key_lines, surface, sources, sources_by_id)
        used_terms = ctx["env"].get("used_terms") or set()
        for entry in glossary_entries:
            raw_chapter = entry.get("chapter")
            if isinstance(raw_chapter, bool):
                continue
            try:
                entry_chapter = int(raw_chapter)
            except (TypeError, ValueError):
                continue
            if entry_chapter == chapter_num and _normalize_term(entry["term"]) not in used_terms:
                warnings.append(
                    f"glossary term {entry['term']!r} is assigned to chapter {chapter_num} "
                    "but is never referenced with {term}"
                )
        for key in sorted(used_terms):
            entry = glossary_index.get(key)
            if entry is None:
                continue
            raw_chapter = entry.get("chapter")
            if isinstance(raw_chapter, bool):
                continue
            try:
                entry_chapter = int(raw_chapter)
            except (TypeError, ValueError):
                continue
            if entry_chapter > chapter_num:
                warnings.append(
                    f"glossary term {entry['canonical']!r} is referenced in chapter {chapter_num} "
                    f"but is assigned to chapter {entry_chapter}"
                )
        context = {
            "topic": topic,
            "meta": {
                "title": title,
                "description": description,
                "math": math,
                "scripts": scripts,
            },
            "horizon_label": horizon_label,
            "chapter_num": chapter_num,
            "chapter_num_pad": f"{chapter_num:02d}",
            "total_chapters": total_chapters,
            "total_chapters_pad": f"{total_chapters:02d}",
            "layer_label": layer_label,
            "read_minutes": read_minutes,
            "track_label": f"{horizon_label} track",
            "toc": toc,
            "chapters_nav": chapters_nav,
            "prev_chapter": prev_chapter,
            "next_chapter": next_chapter,
            "subskills_view": subskills_view,
            "sidenotes": sidenotes,
            "landmarks": landmarks,
            "chapter_terms": chapter_terms,
            "body_html": body_html,
        }
        template = jinja.get_template("lesson.html.j2")
    else:
        sections_html, sections, render_auto_glossary = _reference_sections(
            ctx, body_tokens, glossary_entries
        )
        body_html = Markup(sections_html)
        sources_view: list[dict] = []
        manual_sources = any(
            sec["id"] == "sources" or sec["title"].strip().lower() == "sources" for sec in sections
        )
        if sources and not manual_sources:
            first_anchors = ctx["env"].get("cite_first_anchor") or {}
            for src in sources:
                body_text = str(src.get("body") or "")
                rendered_body = _render_inline(ctx, body_text, src["line"]) if body_text.strip() else ""
                linked_body = _linkify_source_code_paths(
                    rendered_body, ctx.get("repos") or [], ctx.get("topic_dir")
                )
                sources_view.append(
                    {
                        "id": src["id"],
                        "num": src["num"],
                        "title": src["title"],
                        "body_html": Markup(linked_body),
                        "first_anchor": first_anchors.get(src["id"]),
                    }
                )
            glossary_sec = None
            if render_auto_glossary and sections and sections[-1]["id"] == "glossary":
                glossary_sec = sections.pop()
            sections.append(
                {"num_pad": f"{len(sections) + 1:02d}", "id": "sources", "title": "Sources"}
            )
            if glossary_sec is not None:
                glossary_sec["num_pad"] = f"{len(sections) + 1:02d}"
                sections.append(glossary_sec)
        combined_body = str(body_html) + "".join(str(item["body_html"]) for item in sources_view)
        _check_leaked_term_roles(md_path, combined_body, default_line)
        _check_local_links(md_path, combined_body, default_line)
        _check_svg_diagrams(md_path, str(body_html), body_lines)
        updated_line = key_lines.get("updated_after", 1)
        updated_raw = meta.get("updated_after")
        if updated_raw is not None and str(updated_raw).strip():
            updated_after = str(updated_raw).strip()
        else:
            updated_pool = [
                ch
                for ch in chapters
                if str(ch.get("status") or "") in ("completed", "read", "in_progress")
            ]
            if not updated_pool:
                updated_pool = [ch for ch in chapters if str(ch.get("status") or "") == "ready"]
            if updated_pool:
                highest = max(updated_pool, key=lambda ch: int(ch.get("num") or 0))
                updated_after = f"Updated after chapter {int(highest.get('num') or 0):02d}"
            else:
                updated_after = "Living reference"
        summary_raw = meta.get("source_summary")
        source_summary = (
            str(summary_raw).strip()
            if summary_raw is not None and str(summary_raw).strip()
            else str(topic.get("title") or topic.get("slug") or "")
        )
        footer_raw = meta.get("footer_source")
        footer_text = (
            str(footer_raw).strip()
            if footer_raw is not None and str(footer_raw).strip()
            else source_summary
        )
        footer_source_html = Markup(_render_inline(ctx, footer_text, key_lines.get("footer_source", 1)))
        back_chapter = _active_chapter(chapters)
        back_href = f"../{_chapter_rel_file(back_chapter)}" if back_chapter is not None else "../index.html"
        description = meta.get("description")
        if description is None or not str(description).strip():
            description = str(topic.get("mission") or "")
        else:
            description = str(description).strip()
        context = {
            "topic": topic,
            "meta": {
                "title": title,
                "description": description,
                "math": math,
                "scripts": scripts,
            },
            "horizon_label": horizon_label,
            "updated_after": updated_after,
            "source_summary": source_summary,
            "footer_source_html": footer_source_html,
            "back_href": back_href,
            "sections": sections,
            "sources_view": sources_view,
            "render_auto_glossary": render_auto_glossary,
            "glossary_entries": glossary_entries,
            "body_html": body_html,
        }
        template = jinja.get_template("reference.html.j2")

    output = template.render(**context)
    out_path = md_path.with_suffix(".html")
    return CompiledFile(
        md_path=md_path,
        out_path=out_path,
        html=output,
        surface=surface,
        word_count=word_count,
        warnings=warnings,
    )


def render_markdown_file(
    md_path: Path,
    topic: dict,
    templates_dir: Path = TEMPLATES_DIR,
    *,
    allow_short: bool = False,
) -> Path:
    compiled = compile_markdown_file(md_path, topic, templates_dir, allow_short=allow_short)
    _atomic_write(compiled.out_path, compiled.html)
    return compiled.out_path


def compile_topic_markdown(
    topic_dir: Path,
    topic: dict,
    templates_dir: Path = TEMPLATES_DIR,
    *,
    allow_short: bool = False,
) -> list[CompiledFile]:
    topic_dir = Path(topic_dir)
    candidates: list[Path] = []
    lessons_dir = topic_dir / "lessons"
    reference_dir = topic_dir / "reference"
    if lessons_dir.is_dir():
        candidates.extend(sorted(lessons_dir.glob("*.md")))
    if reference_dir.is_dir():
        candidates.extend(sorted(reference_dir.glob("*.md")))
    compiled: list[CompiledFile] = []
    errors: list[str] = []
    for md_path in candidates:
        try:
            compiled.append(
                compile_markdown_file(
                    md_path, topic, templates_dir, allow_short=allow_short
                )
            )
        except RenderError as exc:
            errors.append(str(exc))
    if errors:
        raise RenderError(topic_dir, None, "\n".join(errors))
    return compiled


def render_topic_markdown(
    topic_dir: Path,
    topic: dict,
    templates_dir: Path = TEMPLATES_DIR,
    *,
    allow_short: bool = False,
) -> list[Path]:
    compiled = compile_topic_markdown(topic_dir, topic, templates_dir, allow_short=allow_short)
    paths: list[Path] = []
    for item in compiled:
        _atomic_write(item.out_path, item.html)
        paths.append(item.out_path)
    return paths
