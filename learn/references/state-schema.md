# `learn` State & Library Schema Reference

All persistent state lives in `~/learnings/` (override with `--library <dir>` or `$LEARN_DIR` only for isolated tests). Never write learning artifacts into `cwd`.

## Directory Layout

```text
~/learnings/
├── index.html                      # Study Command Center (rebuilt by library.py)
├── _assets/
│   ├── learn.css                   # Auto-synced Precision Field Manual stylesheet
│   └── learn.js                    # Auto-synced widget & hydration runtime
└── <slug>/
    ├── topic.json                  # Canonical topic state (read/written via library.py)
    ├── topic-data.js               # Auto-emitted window.LEARN_TOPIC for file:// hydration
    ├── SOURCES.md                  # Primary sources actually opened + reliability notes
    ├── sources/                    # Local copies of opened specs (optional)
    │   └── extracts/               # Plain-text extracts of long PDFs (optional)
    ├── labs/                       # Standalone runnable lab scripts (optional)
    ├── lessons/
    │   ├── 01-<chapter-slug>.md    # Authored Markdown source (compiled by render)
    │   └── 01-<chapter-slug>.html  # Generated chapter-grade lesson
    └── reference/
        ├── index.md                # Authored Markdown source (compiled by render)
        └── index.html              # Generated living single-column indexed manual
```

Topics created as `.html`-only (no `.md` source) keep working untouched; `render` only compiles Markdown sources and never deletes or overwrites sibling `.html` files without a matching `.md`.

## CLI Recipes

State commands run with plain `python3` (stdlib-only):

```bash
python3 <skill-dir>/scripts/library.py <command> ...
```

`render` needs third-party packages declared in PEP 723 inline metadata, so run it through `uv`:

```bash
uv run <skill-dir>/scripts/library.py render --slug <slug>
```

Run `<skill-dir>/scripts/library.py --help` (or `<subcommand> --help`) for exact flags.

1. **Check existing topics before Phase 1:**
   ```bash
   python3 <skill-dir>/scripts/library.py list
   python3 <skill-dir>/scripts/library.py status --slug <slug>
   ```
2. **Initialize a new topic (syncs `_assets/` and rebuilds `index.html`):**
   ```bash
   python3 <skill-dir>/scripts/library.py init-topic \
     --title "Distributed Consensus & Raft" \
     --horizon course \
     --mission "Debug production etcd split-brain and election stalls" \
     --tags "distributed-systems,consensus" \
     --capstone "Trace a 5-node asymmetric partition and prove safety vs liveness"
   ```
   For local codebase learning, also pass `--repo-path "<abs-cwd>" --repo-commit "<git-sha>"`.
3. **Update subskills, glossary, chapters, status, or horizon (`upsert-state`):**
   `upsert-state` merges `subskills` by `id`, `glossary` by case-insensitive `term`, and `chapters` by `num` (pass `"replace_subskills": true` / `"replace_glossary": true` / `"replace_chapters": true` only to wipe and replace). It rewrites both `topic.json` and `topic-data.js` and rebuilds `~/learnings/index.html`.
   ```bash
   python3 <skill-dir>/scripts/library.py upsert-state --slug raft-consensus --patch-json '{
     "subskills": [
       {"id": "terms", "name": "Terms & Monotonicity", "level": 3, "target_level": 4, "notes": "Solid on term advancement"},
       {"id": "election", "name": "Leader Election & Timeouts", "level": 2, "target_level": 4, "rusty": false}
     ],
     "glossary": [
       {"term": "election timeout", "definition": "Follower wait interval without AppendEntries before starting a new election.", "chapter": 1}
     ],
     "chapters": [
       {"num": 1, "slug": "split-votes", "title": "Why Identical Timers Deadlock Leader Election", "file": "lessons/01-split-votes.html", "status": "in_progress", "summary": "Concrete 4-node split-vote trace and RTT << timeout << MTBF.", "read_minutes": 15}
     ]
   }'
   ```
   Register glossary terms, subskills, and chapter metadata **before** rendering: `{term}` roles, checkpoint subskill IDs, and chapter numbers are validated against this state at compile time. Every chapter's `status` is one of `planned`, `ready`, `in_progress`, `completed`; legacy `"read"` is accepted as completed when selecting the active chapter.
4. **Author Markdown sources, then compile to HTML and sync the hub (`render`):**
   ```bash
   uv run <skill-dir>/scripts/library.py render --slug raft-consensus
   uv run <skill-dir>/scripts/library.py render --all
   uv run <skill-dir>/scripts/library.py render --slug raft-consensus --file lessons/01-split-votes.md
   uv run <skill-dir>/scripts/library.py render --slug raft-consensus --check
   ```
   `render` compiles `<slug>/lessons/*.md` and `<slug>/reference/*.md` into sibling `.html` files via `render_md.py`, validates frontmatter, glossary terms, citations, directives, SVG diagrams, local lab/source links, and rendered-prose word count (skip with `--allow-short`), normalizes any chapter `file` ending in `.md` to `.html` in `topic.json`/`topic-data.js`, syncs `_assets/`, and rebuilds `~/learnings/index.html`. It prints each rendered file with its word count (`  <path> (N,NNN words)`) and writes compiler warnings to stderr as `warning: ...`.
   - `--check`: compile and validate only; writes no `.html`, `topic.json`, `_assets/`, or `index.html`. Exits `0` on success or `2` on validation errors.
   - `--no-hub`: skip `sync_assets` and `write_hub`.
   - `--sync-hub`: force `sync_assets` and `write_hub` even with `--file`.
   - `--file` without `--sync-hub` renders only that file and skips `sync_assets`, `write_hub`, and `write_topic`, so parallel chapter authors never race on shared library files. `--file` requires `--slug`.
   Validation errors print as `file:line: message` and exit with status `2`; never hand-edit generated `.html` while its `.md` is the source of truth.
5. **Retire a superseded topic (`retire`):**
   ```bash
   python3 <skill-dir>/scripts/library.py retire --slug old-topic --into new-topic
   python3 <skill-dir>/scripts/library.py retire --slug old-topic --force
   ```
   Never `rm -rf` a topic directory. `retire` moves `<slug>/` to `_archive/<slug>-<utc-stamp>/` and rebuilds the hub. If any subskill has `level > 0`, `retire` refuses unless `--force` is given or `--into <target>` transfers earned levels, `rusty`, and missing notes to subskills with matching `id` in the target topic.

## `0–5` Subskill Mastery Scale

| Level | Meaning | Evidence Required |
|---|---|---|
| `0` | Unaware | Has not encountered the concept |
| `1` | Surface familiarity | Recognizes terminology; cannot trace mechanism |
| `2` | Follows along | Understands walkthrough; needs scaffolding to apply (default Sprint target) |
| `3` | Guided application | Solves concrete problems with minor hints |
| `4` | Independent mastery | Reasons through unseen cases & edge conditions unprompted (default Intensive/Course target) |
| `5` | Adversarial / teachable | Defends invariants under devil's-advocate pressure and explains clearly enough to teach |

## Horizon Transitions & Exit Rules

- **Chapter statuses:** `planned` (reserved, not authored), `ready` (authored and rendered), `in_progress` (current chapter), `completed` (checkpoint passed). Active-chapter precedence: first `in_progress`, else first non-`completed`/non-`planned`, else last non-`planned`.
- **Sprint (`15–30m`):** Subskills default to `target_level: 2` (use `3` if user starts at `2`). After the single chapter + 1 closing synthesis check in chat, patch `"status": "completed"` and `"chapters": [{"num": 1, "status": "completed"}]`.
- **Upgrading Sprint → Intensive / Course:** Patch `{"horizon": "course", "capstone": "..."}`. `library.py` automatically reopens `"status": "in_progress"` and bumps any `target_level < 4` to `4` while keeping all earned `level` scores, chapters, and `SOURCES.md`.
- **Rusty-layer handling:** If a cumulative task in Chapter $N$ reveals decay on an earlier subskill, lower its `level`, set `"rusty": true`, and record the misconception in `"notes"`. Clear `"rusty": false` once re-demonstrated.
- **Intensive / Course completion:** When every non-deferred subskill reaches `level >= target_level`, run the integrative Capstone Challenge. On pass, patch `"status": "completed"`.

## `SOURCES.md` Contract

Maintain `~/learnings/<slug>/SOURCES.md` with every primary source **actually opened** via `read` / repo inspection:
- External URLs: title, URL, date/section read, and what claims it grounds.
- Pinned local repos: `` `<abs-repo-path>` @ `<sha>` `` (for example `` `/work/repos/raft` @ `3f9a1c2` ``); `render` verifies cited files at that commit with `git cat-file`.
- Local codebase: repo path, commit SHA, and key `path:line` files inspected.
- Downloaded files under `sources/`: filename, SHA-256, edition or date, and the section numbers actually read.
- Large PDFs: keep the extract under `sources/extracts/<name>.txt`, cite only section numbers verified verbatim in the extract, and never list a URL or section from parametric memory that was not opened in session.
