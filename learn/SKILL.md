---
name: learn
description: Use when someone wants to learn or be taught a topic, requests a study session, course, curriculum, full-day intensive, or 15–30 minute sprint, or asks to resume, continue, or upgrade a topic in ~/learnings/ ("teach me X", "help me learn X", "deep dive", "continue my X course"); also when a study request would become a single chat lecture.
---

# learn

Violating these rules' letter—even under time pressure or "skip testing me"—violates their spirit.

Resolve `<skill-dir>` from this `SKILL.md`'s directory. State lives in `~/learnings/`; never write artifacts into `cwd`.

## Phase 0 — Ambiguity guard and library check

A prompt that might only want chat (`"how does X work?"`) gets one question: *"Quick answer, or a structured `learn` session?"* Casual debugging and `"what is X"` stay chat.

Confirmed request → `python3 <skill-dir>/scripts/library.py list`; on a match, `status`, read `SOURCES.md`, resume or upgrade. Superseding a topic: `retire --slug <S> [--into <NEW>]`, never `rm -rf`. Cross-session resume: run `status`, read the chapter `.md` `:::checkpoint` gate, grade the answer against it.

## Phase 1 — Grounded orientation, scope, diagnostic

1. **Orient from primary sources.** Open specs, papers, docs; inspect a `cwd` repo read-only. After `init-topic`, log opened sources in `SOURCES.md`. Cite only those; mark the rest `[unverified]`. For long specs, keep a local copy and a plain-text extract; cite only section numbers grepped verbatim from it.
2. **Scope goal and horizon.** Confirm via `ask` or chat: `sprint` (15–30 min), `intensive` (one day, 4–8 modules), `course` (multi-day).
3. **Diagnose, don't teach.** Split into 4–10 subskills (2–4 for sprint). `sprint`: 1–2 probes, skipped only for stated zero exposure. `intensive`/`course`/deep dive: 3–5 probes. Claimed prerequisites still get one edge-case probe unless the user says `"move on"`. On an upfront `course` with stated zero exposure, probe prerequisites first and schedule a refresher chapter as `planned`.
4. **Persist baseline.** Read `references/state-schema.md`; `init-topic`, then `upsert-state` setting each subskill's `target_level` to `2–3` (sprint) or `4` plus top-level `capstone` (intensive/course).

## Phase 2 — Build the Field Manual

Multi-chapter / upfront `intensive` and `course` builds: read `references/course-build.md`.

1. **Register state first.** Register subskills, glossary terms, and chapter metadata in `topic.json` via `python3 <skill-dir>/scripts/library.py upsert-state`. Validation checks these at compile time.
2. **Author Markdown sources.** Write `~/learnings/<slug>/lessons/NN-<cslug>.md` and `~/learnings/<slug>/reference/index.md` per `references/authoring-guide.md`, modeled on `assets/lesson-example.md` and `assets/reference-example.md`.
3. **Compile and sync.** Run `uv run <skill-dir>/scripts/library.py render --slug <slug>`. It validates, renders HTML, syncs assets, and rebuilds the hub. Fix every line-numbered error before yielding. Legacy `.html`-only topics stay untouched.

- **Every horizon builds HTML.** Chat never replaces them.
- **Voice and density.** Plain technical English, terms defined at first use, zero filler. Chapters: 1,500–3,000 words, worked numbers, 2–4 diagrams.
- **Section order.** Scenario and visual trace → mental-model SVG → mechanics and failure modes → predict, shuffled quiz, checkpoint. `predict` precedes revealing the mechanism, or poses a genuinely novel case never solved in the chapter.
- **Capstone pages** ship only the constraint sheet and grading rubric; omit model answers until the defense is answered.
- **Distill and sync.** Update `reference/index.md` every horizon. Never run `open`; print clickable chapter, reference, and hub paths, then await the checkpoint.

## Phase 3 — Checkpoints, cumulative layers, completion

- **`sprint`:** one closing synthesis check in chat → `status: "completed"`.
- **`intensive`/`course`:** one chapter per checkpoint. Push back on vague answers, challenge correct ones, raise to `4/5` only on unprompted reasoning.
- **Escape hatches:** `"move on"`/`"skip"` → `deferred: true`; `"just tell me"` → direct answer only; `"go deeper"` → deeper sub-layer.
- **Cumulative reinforcement.** Chapter N requires Chapters 1..N-1. A cracked prerequisite: lower level, `rusty: true`, patch inline; write `lessons/NN-refresher-<slug>.md` when a core one collapsed.
- **Exit.** All non-deferred subskills at `target_level` → one integrative Capstone; pass → `status: "completed"`.

## Rationalization table

| Excuse | Counter |
|---|---|
| "Deadline: just chat it." | A sprint still ships HTML plus a reference manual. |
| "State the prerequisite instead of probing." | A stated fact is not a diagnosis; probe one edge case. |
| "Cite papers from memory." | Cite only opened sources; else `[unverified]`. |

## Red flags

Chat prose not compiled HTML; hand-edited `.html` diverging from its `.md`; lesson under 1,500 words or no reference; running `open`; unopened citations; guessed subskill levels; unregistered terms or subskills; artifacts in `cwd`.
