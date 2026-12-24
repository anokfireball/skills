# `learn` Markdown Authoring Guide

Author two Markdown files per topic; `uv run <skill-dir>/scripts/library.py render --slug <slug>` compiles them to Precision Field Manual HTML via `render_md.py` and `assets/templates/`:

- `~/learnings/<slug>/lessons/NN-<cslug>.md` → sibling `.html`
- `~/learnings/<slug>/reference/index.md` → sibling `.html`

Model every page on `assets/lesson-example.md` and `assets/reference-example.md`. Never edit generated `.html` or `~/learnings/_assets/` by hand; `library.py` syncs assets and regenerates pages.

## 1. Prerequisites and validation

Register subskills, glossary terms, and chapter metadata in `topic.json` with `upsert-state` **before** rendering:

```bash
python3 <skill-dir>/scripts/library.py upsert-state --slug <slug> --patch-json '...'
uv run <skill-dir>/scripts/library.py render --slug <slug>
```

`render` fails with `file:line: message` (exit status `2`) on:

- Malformed YAML, missing required frontmatter, non-positive chapter numbers.
- `{term}` names not registered in `topic.json`'s `glossary`, or a literal `{term}` leaked inside backticks or inline `<code>`.
- `[^id]` citations with no matching source (frontmatter `sources` or `[^id]:` definition).
- Invalid `scripts` entries (missing file, `..`, leading `/`, backslash, or URL/scheme).
- Unknown `:::` directives, malformed stepper/compare/predict/quiz/checkpoint blocks.
- Malformed or unsafe SVG diagrams (see section 5).
- Broken relative links to `../labs/...` or `../sources/...`.
- Lesson rendered-prose word count under **1,500 words** (**500** when `refresher` appears in the filename). Pass `--allow-short` only for intentional stubs.

The word count is measured from rendered prose after `{term}` roles and Markdown are resolved and excludes fenced code, SVG, scripts, templates, and widget chrome. `render` prints each rendered file with its count (`  <path> (N,NNN words)`) and sends non-fatal warnings to stderr as `warning: ...`. Warnings cover chapter `file` mismatches, rendering a lesson whose chapter is still `planned`, unused chapter glossary terms, forward-referenced `{term}` roles, and lessons over 3,000 words.

Lessons target 1,500–3,000 words, worked numbers, 2–4 diagrams, and plain technical English with every term defined at first use.

## 2. Frontmatter (YAML at line 1)

Quote any string containing `: `.

**Lesson:**

```yaml
---
chapter: 2                    # required unless filename starts with NN-
title: "Split votes: when two candidates tie"
description: "A concrete four-node split vote and the timing budget that ends it."
layer: "2 of 4"               # displays as "Layer 2 of 4"
read_minutes: 16
math: false                   # true loads KaTeX
scripts: ["./split-votes-sim.js"]
sources:
  - id: "1"
    title: "Primary source"
    body: "Author, *Title*, venue year, sections read."
sidenotes:
  - term: election-timeout    # optional glossary term key
    id: election-timeout      # optional custom anchor
    cite: "1"                 # optional citation number link
    title: "Election timeout"
    body: "Margin gloss shown in the right rail."
---
```

- `chapter`, `title`, `description`, `layer`, `read_minutes`, `math`, `scripts`, `sources`, `sidenotes` are the supported keys.
- Markdown body definitions `[^1]: Markdown text` also create sources (`title` defaults to `Source [1]`) when that id is absent from frontmatter `sources`.
- `sources` render in the right rail (and as the reference page's `## Sources` section); `sidenotes` add margin notes, optionally bound to a glossary `term`.
- Backticked source file paths (`` `path/to/file.py` `` or `` `path/to/file.py:42` ``) inside `sources` and `sidenotes` automatically link to exact commit permalinks (`https://.../blob/<sha>/...#L42`). Accepted paths are repo-relative (`pkg/router.py:2`) or repo-contained absolute paths (`/abs/repo/pkg/router.py:10-20`). The path is rewritten relative to the repo and verified at the pinned commit with `git cat-file`; untracked working-tree files never link to a remote. `topic.repo_path`, pinned repos in `SOURCES.md` (`` `/abs/path` @ `<sha>` ``), and topic-local `sources/...` and `labs/...` paths are all searched. A non-git repo or a repo without a remote falls back to `file://`. Explicit Markdown links also work.

**Reference:**

```yaml
---
surface: reference
title: "Raft reference manual"
description: "Single-column indexed manual and glossary."
updated_after: "Updated after chapter 02"
source_summary: "Raft Consensus"
footer_source: "Sources actually opened, with venue and year."
math: false
scripts: []
---
```

`updated_after` defaults from the highest `completed` or `in_progress` chapter, else the highest `ready` chapter, else `"Living reference"`. `source_summary` labels the manual's Source block; `footer_source` is Markdown inline text for `.ref-foot`.

When a reference page declares sources and has no manual `## Sources` heading, `render` appends a `## Sources` section automatically (`<section data-ref-section id="sources">` with `id="source-<id>"` anchors) from frontmatter `sources` and `[^id]` definitions. The SSR "back to lessons" link uses the same active-chapter rule as hydration: first `in_progress`, else first non-`completed`/non-`planned`, else last non-`planned`.

## 3. Prose, roles, citations

Write CommonMark Markdown: headings, paragraphs, lists, tables, fenced code, blockquotes. The compiler handles shells, `table-wrap`, `.lede`, TOC, `data-ref-item` filtering, and auto-glossary.

- **Glossary role:** `` {term}`election timeout` `` or `` {term}`election timers <election timeout>` ``. The lookup value must match a `glossary` term after case/`-`/`_`/whitespace normalization. Register prose concepts with spaces (`Election timeout`; sentence-cased automatically) and literal code/service symbols with `-`/`_` or backticks (`` `fsync` ``, `glance_store`, `glance-api`).
- **Never backtick a role:** write `` {term}`term` ``, not `` `{term}`term` ``. A literal `{term}` inside inline code or plain HTML fails validation.
- **Citation:** `[^1]` or `[^slug]` → `<a class="cite-ref" href="#source-1">[1]</a>`. Must resolve to a declared source.
- **Raw HTML passes through:** author SVG diagrams and `.sim-frame` simulator markup directly. Keep `<title>`, `role="img"`, and `aria-labelledby` on every diagram; keep marker ids unique per page; use `class="d-edge-label"` on connector labels for a clean background halo. `render` validates SVG text bounds against `viewBox`, other text, and foreign boxes.

Lesson prose order: concrete scenario + visual trace → mental-model SVG → mechanics, worked examples, failure modes → predict, shuffled quiz, checkpoint. Reference pages split at `<h2>` into filtered sections; include `## Glossary` only if overriding the auto-rendered glossary from `topic.json`.

## 4. The six fixed directives

Unknown `:::` names fail validation. Use exactly these forms:

**Callout** (`note`/`info`/`tip`, `warn`/`warning`/`caution`/`danger`, `rule`, `ok`/`done`/`success`):

```markdown
:::callout warn Safety first
Body Markdown.
:::
```

**Invariant:**

```markdown
:::invariant Election safety
At most one leader per term.
:::
```

**Stepper** — 2–8 `:::step` children; optional `| fig: FIG 2.1 | caption: ...` auto-wraps in `figure.breakout`. Each step's last paragraph becomes `.stepper-caption`.

```markdown
::::stepper Split vote trace | fig: FIG 2.1 | caption: Five servers, two voters each.
:::step The timers start
Step body, with raw SVG.
:::
:::step A campaigns
Step body.
:::
::::
```

**Compare** — 2–4 `:::tab` children; end each tab with a verdict.

```markdown
::::compare Fixed and randomized timers
:::tab Fixed 150 ms
**Verdict:** liveness is lost.
:::
:::tab Random 150–300 ms
**Verdict:** liveness restored.
:::
::::
```

**Predict** — question Markdown plus required `:::answer`; optional placeholder text on the open line. Place `predict` before the text reveals the mechanism, or pose a genuinely novel case the chapter never solved.

```markdown
::::predict Write the decision rule, then the answer.
A heartbeat is delayed 40 ms and D's timeout is 212 ms. Does D campaign?
:::answer
No: 40 ms never reaches 212 ms.
:::
::::
```

**Quiz** — question on the directive line (or first paragraph), then 3+ list options. Exactly one `[x]`; every option needs `why:` feedback. `why:` is inline Markdown: backticks, emphasis, `[^id]` citations, and `{term}` roles are validated and rendered in the answer panel.

```markdown
:::quiz Which change reduces repeated split votes without weakening safety?
- [x] Draw each timeout at random from a range several round trips wide.
  why: Independent draws break the symmetry.
- [ ] Lower the quorum from three to two.
  why: Two disjoint pairs could elect two leaders.
- [ ] Let a candidate vote twice in the same term.
  why: Two candidates could both reach three votes.
:::
```

**Checkpoint** — comma-separated subskill IDs or names, plus a non-empty gate prompt. The prompt is generated from topic title and chapter number.

```markdown
:::checkpoint election, timing-budget
Explain why two candidates in the same term cannot both win, then draw three timeout values.
:::
```

## 5. SVG diagrams

Use these classes only; never inline colors (except marker `fill="context-stroke"`).

| Class | Meaning |
|---|---|
| `.diagram` | root `<svg>`, panel background, hairline border |
| `.d-node` | neutral box |
| `.d-node-ok` | healthy / passed / committed |
| `.d-node-warn` | degraded / candidate / caution |
| `.d-node-fault` | failed / rejected / split |
| `.d-line` | structural connection |
| `.d-line-strong` | axis, timeline, hard boundary |
| `.d-accent` | event under discussion |
| `.d-flow` | data flow between peers |
| `.d-label` | muted 12.5 px mono annotation |
| `.d-label-strong` | ink uppercase actor/axis label |

Rules: `viewBox` mandatory with four numbers (design ~720–760 wide; no fixed root `width` or `height`); `<title>` with matching `id` plus `role="img"` and non-empty `aria-labelledby` on every diagram; unique marker ids across the page; wrap wide diagrams in `<figure class="breakout">` with `<figcaption>` (`.fig-id`, concrete caption, `.scroll-note` when viewBox > 640); every diagram carries a number, state, or transition referenced by the prose.

The validator reports the real source line of the failing `<svg>`. It unescapes named HTML entities before parsing and rejects malformed XML. `fill`, `stroke`, and `style` accept only `none`, `currentColor`, `context-stroke`, `context-fill`, `transparent`, `url(...)`, or `var(...)`; inline hex or named colors fail. Text bounds account for `<tspan>` children separately, `translate`/`scale`/`rotate` transforms on `<g>` and `<text>`, and rotated text centers. Text centered inside a `<rect>` must fit that rect horizontally within 2 px; text colliding with any other rect or text fails.

## 6. Simulators

Add bespoke interactivity only when direct manipulation beats a static diagram; skip on sprints unless trivial. Put markup in Markdown and script in a sibling `./*.js` declared in `frontmatter.scripts`:

- Chrome classes: `.sim-frame[data-sim]`, `.sim-controls`, `.sim-slider`, `.sim-readout` with `.readout-label`. Do not restyle them.
- Every control has a visible `<label>` and `id`; every output is `<output>` or `.sim-readout`; add `aria-live="polite"` to rapidly changing readouts.
- Listen for `learn:themechange` on `document` if drawing with hard-coded colors (Canvas); CSS variables repaint SVG.
- Idle costs nothing: no timers or animation loops; `requestAnimationFrame` only inside handlers.
- Script under ~40 lines, IIFE-scoped, no globals, no libraries, no `type="module"`.

## 7. Math

Set `math: true` in frontmatter to load KaTeX automatically. Write `\( ... \)` inline and `\[ ... \]` block (never `$`, which collides with prices and shell variables). Offline the raw TeX stays visible, so restate every equation in words directly above or below it.

## 8. Craft bans and hand-off

Rejections, not preferences:

1. **No kicker or eyebrow above any heading.** Metadata lives below headings in `.meta-line` or the topbar.
2. **No one-sided accent bars** (border-left/inset shadow/pseudo-element stripe). Use full borders + tinted surfaces via callouts.
3. **No Unicode glyphs as UI icons.** Icons are inline SVG 16×16, `fill="none"`, `stroke="currentColor"`, `stroke-width="1.5"`, `aria-hidden="true"`; arrows in prose are fine.
4. **No `fetch()`.** Local files are CORS-blocked under `file://`; shared data is `window.LEARN_TOPIC`.
5. **No nested cards, hero-metric blocks, glassmorphism, decorative shadows, gradient text, or scroll hijacking.**
6. **No page-level `<style>` beyond a handful of simulator declarations**; never redefine tokens/widget classes or edit `_assets/`.
7. **No `open`, `xdg-open`, or auto-launching browsers.** Print paths.
8. **No external JS libraries** except KaTeX via `math: true`.

Before yielding:

- Every `{term}` is registered in `topic.json`; every `[^id]` resolves; no literal `{term}` sits inside backticks.
- One `[x]` per quiz with `why:` on every option; predict has an answer; stepper has 2–8 steps; compare has 2–4 tabs.
- Every diagram has accessible title/ids and no inline colors; `math: true` only when equations appear.
- Every `../labs/...` and `../sources/...` link resolves to a real file; each lab states its runnable command and expected output.
- Run `uv run <skill-dir>/scripts/library.py render --slug <slug>` and fix all errors; confirm the printed word counts, chapter, `reference/index.html`, and hub paths.
