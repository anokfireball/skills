# Multi-Chapter Course Builds (`intensive` / `course`)

Read this only for upfront multi-chapter builds. `sprint` topics follow `SKILL.md` alone.

## Build modes

- **Upfront:** scope every chapter and freeze `topic.json` before authoring chapters. Use this when the learner wants a complete course now.
- **Incremental:** author one chapter per checkpoint and update `reference/index.md` after each. Use this when the learner wants to start immediately.
- **Prerequisite probe:** when the learner states zero exposure on an upfront `course`, probe prerequisites first with 2–4 edge-case questions. Schedule a refresher chapter as `planned`, and lower an earlier `target_level` if the probe collapses.

Example probe order:

1. One question on the first prerequisite concept the course assumes.
2. One edge case where the naive answer is wrong.
3. One transfer question to a new example.

If all three fail, add a refresher chapter at the front and keep later chapter numbering stable.

Order of work:

- **Upfront:** orient sources → scope and probe → freeze `topic.json` → author chapters in parallel → join with one full `render` → independent audit gate → handoff.
- **Incremental:** author one chapter → render with `--file` → teach and checkpoint → patch status and levels with `upsert-state` → update reference → next chapter.

## Chapter lifecycle

`chapters[].status` moves through:

- `planned` — reserved in `topic.json`, not authored yet.
- `ready` — authored and rendered, not started.
- `in_progress` — the learner is working through it now.
- `completed` — checkpoint passed.

Only one chapter is `in_progress` at a time. Active-chapter selection (hub button, JS hydration, reference back link): first `in_progress`, else first non-`completed`/non-`planned`, else last non-`planned`. Legacy `"read"` counts as `completed`. Moving a chapter from `planned` to `ready` does not mark it current while another chapter is `in_progress`.

## Parallel-authoring contract

Freeze shared state in one `upsert-state` call before fanning out authors:

- Subskill `id`s, names, and target levels.
- Every glossary term, definition, and owning `chapter`.
- Chapter metadata: `num`, `slug`, title, `file`, `status`, summary, `read_minutes`.
- Shared `layer` convention, citation numbering, and source IDs.

Freeze patch skeleton:

```json
{
  "glossary": [{"term": "election timeout", "definition": "...", "chapter": 1}],
  "chapters": [{"num": 1, "slug": "elections", "title": "...", "file": "lessons/01-elections.html", "status": "planned"}]
}
```

Then fan out chapter files. Parallel chapter authors:

- NEVER run `upsert-state`; concurrent shared-state writes race.
- Self-validate with `render --slug <slug> --file lessons/NN-<slug>.md` (add `--check` to skip all writes). These flags skip hub and asset writes.
- `--check` exits `2` on validation errors and prints each file's rendered-prose word count.
- Report line-numbered errors and missing state to the coordinator instead of editing `topic.json`.

At join, one author runs the full `render --slug <slug>` to sync assets, rewrite `topic-data.js`, and rebuild the hub. Re-run the reference render after all chapters land.

## Primary sources and large specs

- Store downloaded specs under `sources/` and record SHA-256, edition or date, and the sections read in `SOURCES.md`.
- For PDFs over ~50 pages, extract plain text into `sources/extracts/` with `pdftotext` or `uv run --with pypdf python3 -c '...'`.
- Slice the extract by printed TOC headings. Cite only section numbers verified verbatim in the extract with grep; never cite a section from memory.
- Record pinned local repos in `SOURCES.md` as `` `/abs/path` @ `<sha>` `` so code permalinks resolve at that commit.
- Log each download as its filename, SHA-256, edition or date, and the claims it grounds.
- Prefer section-number citations in prose; keep page numbers only when the extract preserves them.

## Work-repo transferability

- Core prose teaches the general mechanism, not one employer's codebase.
- Repo specifics, file paths, and internal IDs live strictly inside `:::callout note Case Study: <repo>` boxes.
- End every case study with `**What changes on another platform:**` and state the portable rule.
- Capstones test an unseen platform or scenario first; a repo-specific capstone is a second checkpoint, not the only one.

Example closing line:

```markdown
**What changes on another platform:** the lock primitive changes; the two-phase commit ordering does not.
```

## Standalone labs

- Runnable scripts live under `labs/` inside the topic directory and need no hidden setup.
- Every lesson referencing a lab prints the exact runnable command and its expected output.
- Link labs with a valid relative path (`../labs/<script>`). `render` fails on broken `../labs/` or `../sources/` links.
- Keep each lab deterministic with fixed seeds, and print pass/fail lines the learner can compare.
- A lab referenced by more than one chapter states its output once in the lesson that introduces it; later chapters reuse the link.

## Phase 2.5 independent technical audit

Before handoff on `intensive` or `course`:

1. Spawn an unbiased `reviewer` subagent with the chapter Markdown plus the opened `sources/` extracts.
2. Ask it to verify each cited claim and misconception guardrail against the extract, and to flag unsupported claims, wrong section numbers, and contradictions.
3. Fix every P1 and P2 finding, then re-render the affected chapters and reference.

Do not reuse the authoring agent for this gate. Record the audit outcome in the handoff notes with the findings fixed.

## Capstone spoilers

Upfront capstone chapters ship only the constraint sheet and grading rubric. Keep sample defenses, worked solutions, and full walkthroughs out of open prose until the learner defends in chat. If a hint must be bundled, gate it inside `:::answer` or a separate post-defense section added at completion.
