#!/usr/bin/env python3
"""End-to-end pipeline tests for the learn Markdown -> HTML renderer.

Covers ``render_markdown_file``, ``render_topic_markdown``, and the
``library.py render`` CLI against the bundled example Markdown files.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(os.environ.get("LEARN_SKILL_DIR") or Path(__file__).resolve().parents[1])
SCRIPTS_DIR = SKILL_DIR / "scripts"
LIBRARY_PY = SCRIPTS_DIR / "library.py"
ASSETS_DIR = SKILL_DIR / "assets"
TEMPLATES_DIR = ASSETS_DIR / "templates"
LESSON_EXAMPLE = ASSETS_DIR / "lesson-example.md"
REFERENCE_EXAMPLE = ASSETS_DIR / "reference-example.md"
SLUG = "raft-consensus"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import render_md  # noqa: E402  (after sys.path setup)

PATCH = {
    "subskills": [
        {"id": "election", "name": "Leader election", "level": 2, "target_level": 4},
        {"id": "timing", "name": "Timing budget", "level": 1, "target_level": 4},
        {"id": "quorum", "name": "Quorum math", "level": 3, "target_level": 4},
    ],
    "glossary": [
        {
            "term": "term",
            "definition": "A logical clock number carried by every RPC.",
            "chapter": 2,
        },
        {
            "term": "election timeout",
            "definition": "A random delay drawn by each follower for each round.",
            "chapter": 2,
        },
        {
            "term": "quorum",
            "definition": "A majority of the whole cluster.",
            "chapter": 2,
        },
        {
            "term": "split vote",
            "definition": "An election in which no candidate reaches a quorum because the votes divide.",
            "chapter": 2,
        },
    ],
    "chapters": [
        {
            "num": 2,
            "slug": "split-votes",
            "title": "Split votes: when two candidates tie",
            "file": "lessons/02-split-votes.html",
            "status": "in_progress",
            "summary": "Split votes and election timers.",
            "read_minutes": 16,
        },
        {
            "num": 3,
            "slug": "refresher-timers",
            "title": "Refresher: timers",
            "file": "lessons/03-refresher-timers.html",
            "status": "planned",
            "summary": "A timer refresher.",
            "read_minutes": 4,
        },
    ],
}


def run_library(library: Path, *args: str) -> subprocess.CompletedProcess[str]:
    command = ["uv", "run", str(LIBRARY_PY), "--library", str(library), *args]
    return subprocess.run(command, capture_output=True, text=True)


def rendered_paths(result: object) -> list[Path]:
    if isinstance(result, (list, tuple, set)):
        return [Path(item) for item in result]
    if isinstance(result, dict):
        return [Path(value) for value in result.values() if str(value).endswith(".html")]
    return [Path(result)]


class RenderPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._base_tmp = tempfile.TemporaryDirectory()
        cls.base_library = Path(cls._base_tmp.name) / "library"
        cls.base_library.mkdir(parents=True, exist_ok=True)

        proc = run_library(
            cls.base_library,
            "init-topic",
            "--title",
            "Raft Consensus",
            "--slug",
            SLUG,
            "--horizon",
            "intensive",
            "--mission",
            "Ship a correct Raft implementation",
            "--tags",
            "distributed,consensus",
        )
        if proc.returncode != 0:
            raise RuntimeError(f"init-topic failed: {proc.stdout}\n{proc.stderr}")

        proc = run_library(
            cls.base_library,
            "upsert-state",
            "--slug",
            SLUG,
            "--patch-json",
            json.dumps(PATCH),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"upsert-state failed: {proc.stdout}\n{proc.stderr}")

        cls.base_topic_dir = cls.base_library / SLUG
        cls.base_topic = json.loads((cls.base_topic_dir / "topic.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._base_tmp.cleanup()

    def workspace(self) -> tuple[Path, Path, dict]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        library = Path(tmp.name) / "library"
        shutil.copytree(self.base_library, library)
        topic_dir = library / SLUG
        topic = json.loads((topic_dir / "topic.json").read_text(encoding="utf-8"))
        return library, topic_dir, topic

    def write_lesson(self, topic_dir: Path, text: str, name: str = "02-split-votes.md") -> Path:
        path = topic_dir / "lessons" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_reference(self, topic_dir: Path, text: str) -> Path:
        path = topic_dir / "reference" / "index.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def assert_lesson_surface(self, html: str) -> None:
        class_patterns = {
            "lede": r'class=["\'][^"\']*\blede\b',
            "table-wrap": r'class=["\'][^"\']*\btable-wrap\b',
            "callout-head": r'class=["\'][^"\']*\bcallout-head\b',
            "learn-stepper": r'class=["\'][^"\']*\blearn-stepper\b',
            "learn-compare": r'class=["\'][^"\']*\blearn-compare\b',
            "learn-predict": r'class=["\'][^"\']*\blearn-predict\b',
            "learn-quiz": r'class=["\'][^"\']*\blearn-quiz\b',
            "learn-checkpoint": r'class=["\'][^"\']*\blearn-checkpoint\b',
            "cite-ref": r'class=["\'][^"\']*\bcite-ref\b',
        }
        for name, pattern in class_patterns.items():
            self.assertRegex(html, pattern, f"missing .{name} in rendered lesson")

        self.assertRegex(html, r'data-correct=["\']true["\']')
        self.assertRegex(html, r'data-feedback=["\']')

        term_tags = re.findall(r'<[^>]*class=["\'][^"\']*\bterm\b[^"\']*["\'][^>]*>', html)
        self.assertTrue(
            any("data-term=" in tag and "data-definition=" in tag for tag in term_tags),
            "expected a .term tag carrying data-term and data-definition",
        )

        self.assertRegex(html, r'id=["\']source-1["\']')
        self.assertRegex(html, r'href=["\']#source-1["\']')
        self.assertIn('viewBox="0 0 720 232"', html)
        self.assertNotIn("viewbox=", html)

    def assert_render_error(
        self,
        text: str,
        *needles: str,
        filename: str = "02-split-votes.md",
        check_cli: bool = True,
        extra_regex: str | None = None,
    ) -> tuple[str, str]:
        library, topic_dir, topic = self.workspace()
        md_path = self.write_lesson(topic_dir, text, filename)

        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
        message = str(ctx.exception)

        self.assertRegex(message, re.escape(md_path.name) + r":\d+:", f"error is not line-numbered: {message}")
        for needle in needles:
            self.assertIn(needle.lower(), message.lower(), f"error should mention {needle!r}: {message}")
        if extra_regex:
            self.assertRegex(message, extra_regex)

        cli_message = ""
        if check_cli:
            proc = run_library(library, "render", "--slug", SLUG, "--file", f"lessons/{md_path.name}")
            self.assertEqual(
                proc.returncode,
                2,
                f"render should exit 2, got {proc.returncode}\nstdout={proc.stdout}\nstderr={proc.stderr}",
            )
            self.assertIn("error:", proc.stderr.lower())
            self.assertRegex(proc.stderr, re.escape(md_path.name) + r":\d+:")
            for needle in needles:
                self.assertIn(needle.lower(), proc.stderr.lower())
            if extra_regex:
                self.assertRegex(proc.stderr, extra_regex)
            cli_message = proc.stderr

        return message, cli_message

    def test_render_markdown_file_lesson_example(self) -> None:
        _, topic_dir, topic = self.workspace()
        md_path = self.write_lesson(topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8"))
        result = render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
        output = md_path.with_suffix(".html")
        paths = [p.resolve() for p in rendered_paths(result)]
        self.assertIn(output.resolve(), paths)
        self.assertTrue(output.is_file())
        html = output.read_text(encoding="utf-8")
        self.assert_lesson_surface(html)
        self.assertIn('id="cite-1-1" data-cite="1" href="#source-1">[1]</a>', html)
        self.assertIn('class="cite-ref sidenote-backref" href="#cite-1-1"', html)
        self.assertNotIn('<span class="sidenote-title"><a class="cite-ref" href="#source-1">', html)

    def test_sources_autolink_repo_commit_permalinks_only_when_file_exists(self) -> None:
        _, topic_dir, topic = self.workspace()
        with tempfile.TemporaryDirectory() as repo_tmp:
            repo_root = Path(repo_tmp)
            (repo_root / "pkg").mkdir()
            (repo_root / "pkg" / "router.py").write_text("def route():\n    return 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo_root), "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_root), "config", "user.email", "t@example.com"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_root), "config", "user.name", "Test"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_root), "remote", "add", "origin", "git@github.com:org/demo.git"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_root), "add", "."], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_root), "commit", "-m", "init"], check=True, capture_output=True)
            sha = subprocess.run(["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
            topic["repo_path"] = str(repo_root)
            topic["repo_commit"] = sha

            text = LESSON_EXAMPLE.read_text(encoding="utf-8").replace(
                "body: \"Diego Ongaro and John Ousterhout",
                "body: \"See `pkg/router.py:2` and non-existent `pkg/missing.py` and `/v2/images`. Diego Ongaro and John Ousterhout",
                2,
            )
            md_path = self.write_lesson(topic_dir, text)
            render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
            html = md_path.with_suffix(".html").read_text(encoding="utf-8")
            self.assertIn(f'href="https://github.com/org/demo/blob/{sha}/pkg/router.py#L2"', html)
            self.assertNotIn("pkg/missing.py\"", html)
            self.assertNotIn("/v2/images\"", html)

    def test_render_markdown_file_reference_example(self) -> None:
        _, topic_dir, topic = self.workspace()
        md_path = self.write_reference(topic_dir, REFERENCE_EXAMPLE.read_text(encoding="utf-8"))
        result = render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
        output = md_path.with_suffix(".html")
        self.assertIn(output.resolve(), [p.resolve() for p in rendered_paths(result)])
        self.assertTrue(output.is_file())
        html = output.read_text(encoding="utf-8")
        self.assertIn('data-surface="reference"', html)
        self.assertIn("data-ref-filter", html)
        self.assertIn("data-ref-item", html)
        self.assertRegex(html, r'class=["\'][^"\']*\btable-wrap\b')
        self.assertRegex(html, r'class=["\'][^"\']*\bcallout-head\b')
        self.assertRegex(html, r'id=["\']glossary["\']')
        self.assertRegex(html, r'class=["\'][^"\']*\bglossary\b')
        self.assertIn('viewBox="0 0 720 240"', html)
        self.assertNotIn("viewbox=", html)

    def test_render_topic_markdown_compiles_lesson_and_reference(self) -> None:
        _, topic_dir, topic = self.workspace()
        lesson_md = self.write_lesson(topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8"))
        ref_md = self.write_reference(topic_dir, REFERENCE_EXAMPLE.read_text(encoding="utf-8"))
        result = render_md.render_topic_markdown(topic_dir, topic, TEMPLATES_DIR)
        paths = [p.resolve() for p in rendered_paths(result)]
        lesson_html = lesson_md.with_suffix(".html")
        ref_html = ref_md.with_suffix(".html")
        self.assertIn(lesson_html.resolve(), paths)
        self.assertIn(ref_html.resolve(), paths)
        self.assertTrue(lesson_html.is_file())
        self.assertTrue(ref_html.is_file())
        self.assert_lesson_surface(lesson_html.read_text(encoding="utf-8"))
        self.assertIn("data-ref-filter", ref_html.read_text(encoding="utf-8"))

    def test_reference_auto_renders_glossary_when_section_omitted(self) -> None:
        _, topic_dir, topic = self.workspace()
        full_reference = REFERENCE_EXAMPLE.read_text(encoding="utf-8")
        self.assertNotIn("\n## Glossary\n", full_reference)
        md_path = self.write_reference(topic_dir, full_reference)
        render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
        html = md_path.with_suffix(".html").read_text(encoding="utf-8")
        self.assertRegex(html, r'id=["\']glossary["\']')
        self.assertRegex(html, r'class=["\'][^"\']*\bglossary\b')
        self.assertIn("An election in which no candidate reaches a quorum because the votes divide.", html)
        self.assertIn("A majority of the whole cluster.", html)
        self.assertIn("election timeout", html)
        jump_terms = re.findall(r'<li><a href="#g-[^"]+">([^<]+)</a></li>', html)
        dt_terms = re.findall(r'<dt id="g-[^"]+">([^<]+)</dt>', html)
        expected_sorted = sorted(
            jump_terms,
            key=lambda t: (re.sub(r"[-_\s]+", " ", t.casefold()).strip(), t.casefold(), t),
        )
        self.assertGreaterEqual(len(jump_terms), 4)
        self.assertEqual(jump_terms, expected_sorted)
        self.assertEqual(dt_terms, expected_sorted)

    def test_fenced_code_is_escaped_and_not_parsed_as_directives_or_roles(self) -> None:
        _, topic_dir, topic = self.workspace()
        code_block = (
            "\n```go\n"
            ":::quiz fake directive\n"
            "{term}`fake`\n"
            "[^99]\n"
            "if a < b && c > d {\n"
            "    mask := a & b\n"
            "}\n"
            "```\n"
        )
        md_path = self.write_lesson(topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8") + code_block)
        render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
        html = md_path.with_suffix(".html").read_text(encoding="utf-8")

        code_blocks = re.findall(r"<pre[^>]*>\s*<code[^>]*>(.*?)</code>\s*</pre>", html, flags=re.S)
        target = next((block for block in code_blocks if ":::quiz fake directive" in block), None)
        self.assertIsNotNone(target, "fenced code block content was not rendered")
        assert target is not None
        self.assertIn("{term}`fake`", target)
        self.assertIn("[^99]", target)
        self.assertIn("&lt;", target)
        self.assertIn("&amp;", target)
        self.assertIn("&gt;", target)
        self.assertNotIn("<", target)
        self.assertIsNone(re.search(r"&(?!lt;|gt;|amp;|quot;|#\d+;|#x[0-9a-fA-F]+;)", target))

        self.assertNotIn('data-term="fake"', html)
        self.assertNotRegex(html, r'href=["\']#source-99["\']')
        self.assertNotRegex(html, r'id=["\']source-99["\']')
        self.assertEqual(len(re.findall(r"data-quiz-option(?![a-zA-Z0-9_-])", html)), 4)
        self.assertEqual(len(re.findall(r'class=["\'][^"\']*\blearn-quiz\b', html)), 1)

    def test_raw_svg_viewbox_passthrough_top_level_and_in_step(self) -> None:
        _, topic_dir, topic = self.workspace()
        top_svg = (
            '\n<svg class="diagram" viewBox="0 0 720 200" role="img" aria-labelledby="fig-top">\n'
            '  <title id="fig-top">Top-level diagram</title>\n'
            '  <rect class="d-node" x="10" y="10" width="100" height="40"/>\n'
            "</svg>\n"
        )
        step_svg = (
            '\n::::stepper SVG passthrough\n'
            ':::step First diagram\n'
            '<svg class="diagram" viewBox="0 0 720 200" role="img" aria-labelledby="fig-step">\n'
            '  <title id="fig-step">Step diagram</title>\n'
            '  <rect class="d-node" x="10" y="10" width="100" height="40"/>\n'
            "</svg>\n\n"
            "This step carries a diagram.\n"
            ":::\n"
            ":::step Second step\n"
            "Plain caption for the second step.\n"
            ":::\n"
            "::::\n"
        )
        md_path = self.write_lesson(
            topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8") + top_svg + step_svg
        )
        render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
        html = md_path.with_suffix(".html").read_text(encoding="utf-8")
        self.assertGreaterEqual(html.count('viewBox="0 0 720 200"'), 2)
        self.assertNotIn("viewbox=", html)
        self.assertIn('id="fig-top"', html)
        self.assertIn('id="fig-step"', html)
        step_starts = [
            match.start() for match in re.finditer(r'\bdata-step(?=[\s>])', html)
        ]
        self.assertGreaterEqual(len(step_starts), 2, "stepper should emit [data-step] blocks")
        first_step = html[step_starts[-2] : step_starts[-1]]
        self.assertIn('id="fig-step"', first_step)
        self.assertIn('viewBox="0 0 720 200"', first_step)

    def test_error_unquoted_colon_in_frontmatter(self) -> None:
        text = LESSON_EXAMPLE.read_text(encoding="utf-8").replace(
            'title: "Split votes: when two candidates tie"',
            "title: Bad: title",
            1,
        )
        message, _ = self.assert_render_error(text, "quote strings containing ': '")
        self.assertIn(":3:", message)

    def test_error_unknown_glossary_term(self) -> None:
        text = LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\nUnknown {term}`nonexistent` role.\n"
        self.assert_render_error(text, "nonexistent")

    def test_error_unknown_citation(self) -> None:
        text = LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\nMissing source[^99].\n"
        self.assert_render_error(text, "99")

    def test_error_unknown_directive(self) -> None:
        text = LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\n:::bogus\nBody text.\n:::\n"
        self.assert_render_error(text, "bogus")

    def test_error_quiz_variants(self) -> None:
        variants = {
            "zero_correct": (
                ":::quiz Zero correct options?\n"
                "- [ ] Option one.\n"
                "  why: Because one.\n"
                "- [ ] Option two.\n"
                "  why: Because two.\n"
                "- [ ] Option three.\n"
                "  why: Because three.\n"
                ":::\n"
            ),
            "two_correct": (
                ":::quiz Two correct options?\n"
                "- [x] Option one.\n"
                "  why: Because one.\n"
                "- [x] Option two.\n"
                "  why: Because two.\n"
                "- [ ] Option three.\n"
                "  why: Because three.\n"
                ":::\n"
            ),
            "too_few_options": (
                ":::quiz Too few options?\n"
                "- [x] Option one.\n"
                "  why: Because one.\n"
                "- [ ] Option two.\n"
                "  why: Because two.\n"
                ":::\n"
            ),
            "missing_why": (
                ":::quiz Missing why?\n"
                "- [x] Option one.\n"
                "  why: Because one.\n"
                "- [ ] Option two.\n"
                "  why: Because two.\n"
                "- [ ] Option three.\n"
                ":::\n"
            ),
        }
        for name, block in variants.items():
            with self.subTest(variant=name):
                text = LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\n" + block
                self.assert_render_error(
                    text, extra_regex=r"(?i)(quiz|option|correct|why|\[x\])"
                )

    def test_error_predict_missing_answer(self) -> None:
        block = "::::predict Missing answer\nWhat happens if a heartbeat never arrives?\n::::\n"
        text = LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\n" + block
        self.assert_render_error(text, extra_regex=r"(?i)(predict|answer)")

    def test_error_stepper_and_compare_arity(self) -> None:
        variants = {
            "stepper_one_step": (
                "stepper",
                "::::stepper One step\n:::step Only\nBody text.\n:::\n::::\n",
            ),
            "compare_one_tab": (
                "compare",
                "::::compare One tab\n:::tab Only\n**Verdict:** none.\n:::\n::::\n",
            ),
            "compare_five_tabs": (
                "compare",
                "::::compare Five tabs\n"
                + "".join(
                    f":::tab Tab {index}\n**Verdict:** verdict {index}.\n:::\n"
                    for index in range(1, 6)
                )
                + "::::\n",
            ),
        }
        for name, (needle, block) in variants.items():
            with self.subTest(variant=name):
                text = LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\n" + block
                self.assert_render_error(text, extra_regex=rf"(?i){needle}|step|tab")

    def test_error_checkpoint_unknown_subskill(self) -> None:
        block = ":::checkpoint no-such-skill\nExplain why quorum overlap matters.\n:::\n"
        text = LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\n" + block
        self.assert_render_error(text, "no-such-skill")

    def test_error_scripts_must_be_local_and_relative(self) -> None:
        base = LESSON_EXAMPLE.read_text(encoding="utf-8")
        for script in ("../escape.js", "https://evil.example/x.js"):
            with self.subTest(script=script):
                text = base.replace("scripts: []", f'scripts: ["{script}"]', 1)
                self.assert_render_error(text, extra_regex=r"(?i)script")

    def _short_lesson(self, title: str, words: int) -> str:
        frontmatter = (
            "---\n"
            "chapter: 3\n"
            f'title: "{title}"\n'
            'description: "A generated lesson for the word-count checks."\n'
            'layer: "3 of 4"\n'
            "read_minutes: 2\n"
            "math: false\n"
            "scripts: []\n"
            "sources: []\n"
            "sidenotes: []\n"
            "---\n\n"
        )
        body = " ".join(["timer"] * words)
        return frontmatter + body + "\n"

    def test_word_count_thresholds_refresher_and_allow_short(self) -> None:
        library, topic_dir, topic = self.workspace()

        short_md = self.write_lesson(topic_dir, self._short_lesson("Short lesson", 100), "03-short.md")
        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.render_markdown_file(short_md, topic, TEMPLATES_DIR)
        short_message = str(ctx.exception)
        self.assertRegex(short_message, re.escape(short_md.name) + r":\d+:")
        self.assertRegex(short_message, r"(?i)(word|short|1500|allow-short)")

        proc = run_library(library, "render", "--slug", SLUG, "--file", "lessons/03-short.md")
        self.assertEqual(proc.returncode, 2, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("error:", proc.stderr.lower())
        self.assertRegex(proc.stderr, r":\d+:")

        result = render_md.render_markdown_file(
            short_md, topic, TEMPLATES_DIR, allow_short=True
        )
        self.assertIn(short_md.with_suffix(".html").resolve(), [p.resolve() for p in rendered_paths(result)])
        self.assertTrue(short_md.with_suffix(".html").is_file())
        proc = run_library(
            library, "render", "--slug", SLUG, "--file", "lessons/03-short.md", "--allow-short"
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

        refresher_md = self.write_lesson(
            topic_dir,
            self._short_lesson("Refresher: timers", 600),
            "03-refresher-timers.md",
        )
        result = render_md.render_markdown_file(refresher_md, topic, TEMPLATES_DIR)
        self.assertIn(
            refresher_md.with_suffix(".html").resolve(),
            [p.resolve() for p in rendered_paths(result)],
        )
        self.assertTrue(refresher_md.with_suffix(".html").is_file())
        proc = run_library(
            library, "render", "--slug", SLUG, "--file", "lessons/03-refresher-timers.md"
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

    def test_cli_render_slug_compiles_topic(self) -> None:
        library, topic_dir, _ = self.workspace()
        self.write_lesson(topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8"))
        self.write_reference(topic_dir, REFERENCE_EXAMPLE.read_text(encoding="utf-8"))
        proc = run_library(library, "render", "--slug", SLUG)
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("Rendered topic", proc.stdout)
        lesson_html = topic_dir / "lessons" / "02-split-votes.html"
        ref_html = topic_dir / "reference" / "index.html"
        self.assertTrue(lesson_html.is_file())
        self.assertTrue(ref_html.is_file())
        self.assert_lesson_surface(lesson_html.read_text(encoding="utf-8"))

    def test_cli_render_all_preserves_legacy_html(self) -> None:
        library, topic_dir, _ = self.workspace()
        self.write_lesson(topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8"))
        self.write_reference(topic_dir, REFERENCE_EXAMPLE.read_text(encoding="utf-8"))

        legacy_bytes = (
            b"<!doctype html>\n<html lang=\"en\"><body><p>legacy bytes \xc3\xa9</p></body></html>\n"
        )
        legacy_in_topic = topic_dir / "lessons" / "01-legacy.html"
        legacy_in_topic.write_bytes(legacy_bytes)

        proc = run_library(
            library,
            "init-topic",
            "--title",
            "Legacy Topic",
            "--slug",
            "legacy-topic",
            "--horizon",
            "sprint",
            "--mission",
            "Keep the existing HTML lesson untouched",
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        legacy_topic_dir = library / "legacy-topic"
        legacy_lesson = legacy_topic_dir / "lessons" / "01-legacy.html"
        legacy_lesson.write_bytes(legacy_bytes)
        self.assertEqual(list((legacy_topic_dir / "lessons").glob("*.md")), [])

        proc = run_library(
            library,
            "upsert-state",
            "--slug",
            "legacy-topic",
            "--patch-json",
            json.dumps(
                {
                    "chapters": [
                        {
                            "num": 1,
                            "slug": "legacy",
                            "title": "Legacy lesson",
                            "file": "lessons/01-legacy.html",
                            "status": "completed",
                        }
                    ]
                }
            ),
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

        proc = run_library(library, "render", "--all")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertTrue((topic_dir / "lessons" / "02-split-votes.html").is_file())
        self.assertTrue((topic_dir / "reference" / "index.html").is_file())
        self.assertEqual(legacy_in_topic.read_bytes(), legacy_bytes)
        self.assertEqual(legacy_lesson.read_bytes(), legacy_bytes)

    def test_lesson_rail_landmarks_and_chapter_scoped_terms(self) -> None:
        library, topic_dir, topic = self.workspace()
        patch = {
            "glossary": list(PATCH["glossary"])
            + [
                {
                    "term": "append entries",
                    "definition": "The RPC used by a leader to replicate log entries.",
                    "chapter": 3,
                }
            ]
        }
        proc = run_library(
            library, "upsert-state", "--slug", SLUG, "--patch-json", json.dumps(patch)
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        topic = json.loads((topic_dir / "topic.json").read_text(encoding="utf-8"))

        lesson_md = self.write_lesson(topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8"))
        out = render_md.render_markdown_file(lesson_md, topic, TEMPLATES_DIR)
        html_text = out.read_text(encoding="utf-8")

        self.assertIn('id="trace-1"', html_text)
        self.assertIn('id="predict-1"', html_text)
        self.assertIn('id="quiz-1"', html_text)
        self.assertIn('id="checkpoint"', html_text)
        self.assertIn("Practice &amp; traces", html_text)
        self.assertIn('data-landmark-link data-landmark-kind="trace" data-landmark-target="trace-1"', html_text)
        self.assertIn('data-landmark-link data-landmark-kind="predict" data-landmark-target="predict-1"', html_text)
        self.assertIn('data-landmark-link data-landmark-kind="quiz" data-landmark-target="quiz-1"', html_text)
        self.assertIn('data-landmark-link data-landmark-kind="checkpoint" data-landmark-target="checkpoint"', html_text)
        self.assertNotIn('data-landmark-link" href="#checkpoint" data-outline-link', html_text)

        self.assertIn("New terms (4)", html_text)
        self.assertIn('data-term="Election timeout"', html_text)
        self.assertNotIn('class="rail-term-btn term" data-term="append entries"', html_text)

    def test_reference_rail_collapses_glossary_jump_drawer(self) -> None:
        _, topic_dir, topic = self.workspace()
        ref_md = self.write_reference(topic_dir, REFERENCE_EXAMPLE.read_text(encoding="utf-8"))
        out = render_md.render_markdown_file(ref_md, topic, TEMPLATES_DIR)
        html_text = out.read_text(encoding="utf-8")

        self.assertIn('class="rail-drawer rail-glossary-drawer" data-ref-glossary-drawer>', html_text)
        self.assertIn("Glossary jump (4)", html_text)
        self.assertIn('class="rail-block rail-back-block"', html_text)

    def test_glossary_sanitization_and_dedup(self) -> None:
        library, topic_dir, _ = self.workspace()
        patch = {
            "replace_glossary": True,
            "glossary": [
                {"term": "  location URI: ", "definition": "Where bytes live.", "chapter": 1},
                {"term": "glance_store", "definition": "Storage library.", "chapter": 1},
                {"term": "glance-api", "definition": "API service.", "chapter": 1},
                {"term": "eBPF", "definition": "Kernel VM.", "chapter": 1},
                {"term": "`fsync`", "definition": "Flush syscall.", "chapter": 1},
                {"term": "election timeout", "definition": "Timer.", "chapter": 2},
                {"term": "election_timeout", "definition": "Updated timer.", "chapter": 2},
            ],
        }
        proc = run_library(
            library, "upsert-state", "--slug", SLUG, "--patch-json", json.dumps(patch)
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        topic = json.loads((topic_dir / "topic.json").read_text(encoding="utf-8"))
        terms = {entry["term"]: entry for entry in topic["glossary"]}
        self.assertIn("Location URI", terms)
        self.assertIn("glance_store", terms)
        self.assertTrue(terms["glance_store"].get("code"))
        self.assertIn("glance-api", terms)
        self.assertTrue(terms["glance-api"].get("code"))
        self.assertIn("eBPF", terms)
        self.assertIn("fsync", terms)
        self.assertTrue(terms["fsync"].get("code"))
        self.assertIn("Election timeout", terms)
        self.assertEqual(terms["Election timeout"]["definition"], "Updated timer.")
        self.assertNotIn("election_timeout", terms)

        ref_md = self.write_reference(topic_dir, REFERENCE_EXAMPLE.read_text(encoding="utf-8"))
        out = render_md.render_markdown_file(ref_md, topic, TEMPLATES_DIR)
        html_text = out.read_text(encoding="utf-8")
        self.assertIn('<dt id="g-location-uri">Location URI</dt>', html_text)
        self.assertIn('<dt id="g-glance-store" class="is-code">glance_store</dt>', html_text)
        self.assertIn('<dt id="g-fsync" class="is-code">fsync</dt>', html_text)
        self.assertIn('<li><a class="is-code" href="#g-glance-store">glance_store</a></li>', html_text)
        self.assertIn('<li><a href="#g-location-uri">Location URI</a></li>', html_text)

        lesson_src = self._short_lesson("Chapter 01", 600).replace("chapter: 3", "chapter: 1")
        lesson_md = self.write_lesson(topic_dir, lesson_src, "01-test.md")
        lesson_out = render_md.render_markdown_file(lesson_md, topic, TEMPLATES_DIR, allow_short=True)
        lesson_html = lesson_out.read_text(encoding="utf-8")
        self.assertIn('class="rail-term-btn term is-code" data-term="glance_store"', lesson_html)
        self.assertIn('class="rail-term-btn term" data-term="Location URI"', lesson_html)

    def test_svg_geometry_checker_flags_overlaps_and_allows_clean_diagrams(self):
        library, topic_dir, topic = self.workspace()

        # 1. Clean diagram passes
        clean_svg = (
            '<svg class="diagram" viewBox="0 0 400 120" role="img" aria-labelledby="fig-ok">'
            '<title id="fig-ok">OK</title>'
            '<rect class="d-node" x="20" y="30" width="120" height="50" rx="2"/>'
            '<text x="80" y="60" text-anchor="middle">Client</text>'
            '<rect class="d-node" x="240" y="30" width="120" height="50" rx="2"/>'
            '<text x="300" y="60" text-anchor="middle">Server</text>'
            '<line class="d-flow" x1="140" y1="55" x2="236" y2="55"/>'
            '<text class="d-edge-label" x="188" y="42" text-anchor="middle">RPC</text>'
            '</svg>'
        )
        ok_md = self.write_lesson(topic_dir, self._short_lesson("Clean SVG", 600) + "\n\n" + clean_svg, "01-ok.md")
        render_md.render_markdown_file(ok_md, topic, TEMPLATES_DIR, allow_short=True)

        # 2. Text-to-text overlap fails
        overlap_txt_svg = (
            '<svg class="diagram" viewBox="0 0 400 120" role="img" aria-labelledby="fig-t2t">'
            '<title id="fig-t2t">Overlap</title>'
            '<text x="40" y="60">First long label</text>'
            '<text x="90" y="60">Second label</text>'
            '</svg>'
        )
        bad1 = self.write_lesson(topic_dir, self._short_lesson("T2T", 600) + "\n\n" + overlap_txt_svg, "02-t2t.md")
        with self.assertRaises(render_md.RenderError) as ctx1:
            render_md.render_markdown_file(bad1, topic, TEMPLATES_DIR, allow_short=True)
        self.assertIn("overlapping text", str(ctx1.exception))

        # 3. Text colliding with foreign rect fails
        collide_box_svg = (
            '<svg class="diagram" viewBox="0 0 400 120" role="img" aria-labelledby="fig-box">'
            '<title id="fig-box">Box</title>'
            '<rect class="d-node" x="200" y="20" width="120" height="50"/>'
            '<text class="d-label-strong" x="20" y="34">very long header colliding with box</text>'
            '</svg>'
        )
        bad2 = self.write_lesson(topic_dir, self._short_lesson("Box", 600) + "\n\n" + collide_box_svg, "03-box.md")
        with self.assertRaises(render_md.RenderError) as ctx2:
            render_md.render_markdown_file(bad2, topic, TEMPLATES_DIR, allow_short=True)
        self.assertIn("collides with box", str(ctx2.exception))

        # 4. ViewBox overflow fails
        overflow_svg = (
            '<svg class="diagram" viewBox="0 0 200 100" role="img" aria-labelledby="fig-ov">'
            '<title id="fig-ov">Overflow</title>'
            '<text x="150" y="50">way too wide for viewBox</text>'
            '</svg>'
        )
        bad3 = self.write_lesson(topic_dir, self._short_lesson("Ov", 600) + "\n\n" + overflow_svg, "04-ov.md")
        with self.assertRaises(render_md.RenderError) as ctx3:
            render_md.render_markdown_file(bad3, topic, TEMPLATES_DIR, allow_short=True)
        self.assertIn("overflows viewBox", str(ctx3.exception))


# --- library/CLI regression tests ---


class LibraryCliRegressionTests(unittest.TestCase):
    """Regression tests for library.py state lifecycle, locking, and CLI flags."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.library = Path(self._tmp.name) / "library"
        self.library.mkdir(parents=True)
        proc = self.run_cli(
            "init-topic",
            "--title",
            "Raft Consensus",
            "--slug",
            SLUG,
            "--horizon",
            "intensive",
            "--mission",
            "Ship a correct Raft implementation",
            "--tags",
            "distributed,consensus",
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        proc = self.run_cli(
            "upsert-state",
            "--slug",
            SLUG,
            "--patch-json",
            json.dumps(PATCH),
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.topic_dir = self.library / SLUG

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        command = [
            sys.executable,
            str(LIBRARY_PY),
            "--library",
            str(self.library),
            *args,
        ]
        return subprocess.run(command, capture_output=True, text=True)

    def write_lesson(self, text: str, name: str = "02-split-votes.md") -> Path:
        path = self.topic_dir / "lessons" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_reference(self, text: str) -> Path:
        path = self.topic_dir / "reference" / "index.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_sync_assets_detects_content_change_without_version_bump(self) -> None:
        assets_src = Path(self._tmp.name) / "assets"
        assets_src.mkdir()
        header = "/* learn-assets-version: 1.3.15 */\n"
        css = assets_src / "learn.css"
        js = assets_src / "learn.js"
        css.write_text(header + "body { color: red; }\n", encoding="utf-8")
        js.write_text(header + "window.version = 1;\n", encoding="utf-8")

        proc = self.run_cli("--assets-src", str(assets_src), "init-library")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        synced_css = self.library / "_assets" / "learn.css"
        self.assertEqual(synced_css.read_text(encoding="utf-8"), header + "body { color: red; }\n")

        css.write_text(header + "body { color: blue; }\n", encoding="utf-8")
        proc = self.run_cli("--assets-src", str(assets_src), "build-hub")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertEqual(synced_css.read_text(encoding="utf-8"), header + "body { color: blue; }\n")
        self.assertIn("_assets/learn.css", proc.stdout)
        self.assertNotIn("_assets/learn.js", proc.stdout)

    def test_ready_chapters_link_in_hub_with_in_progress_precedence(self) -> None:
        existing_planned = self.topic_dir / "lessons" / "04-extra.html"
        existing_planned.parent.mkdir(parents=True, exist_ok=True)
        existing_planned.write_text("<!DOCTYPE html><html><body>old</body></html>\n", encoding="utf-8")
        chapters = [
            {
                "num": 1,
                "slug": "basics",
                "title": "Basics",
                "file": "lessons/01-basics.html",
                "status": "ready",
            },
            {
                "num": 2,
                "slug": "split-votes",
                "title": "Split votes",
                "file": "lessons/02-split-votes.html",
                "status": "in_progress",
            },
            {
                "num": 3,
                "slug": "timers",
                "title": "Timers",
                "file": "lessons/03-timers.html",
                "status": "ready",
            },
            {
                "num": 4,
                "slug": "extra",
                "title": "Extra",
                "file": "lessons/04-extra.html",
                "status": "planned",
            },
            {
                "num": 5,
                "slug": "missing",
                "title": "Missing",
                "file": "lessons/05-missing.html",
                "status": "planned",
            },
        ]
        proc = self.run_cli(
            "upsert-state",
            "--slug",
            SLUG,
            "--patch-json",
            json.dumps({"chapters": chapters}),
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        hub = (self.library / "index.html").read_text(encoding="utf-8")

        self.assertIn(f'href="./{SLUG}/lessons/01-basics.html">01 Basics</a>', hub)
        self.assertIn(f'href="./{SLUG}/lessons/02-split-votes.html">02 Split votes</a>', hub)
        self.assertIn(f'href="./{SLUG}/lessons/03-timers.html">03 Timers</a>', hub)
        # Planned chapter with an on-disk file becomes clickable.
        self.assertIn(f'href="./{SLUG}/lessons/04-extra.html">04 Extra</a>', hub)
        # Planned chapter without a file stays inert.
        self.assertNotIn(f'href="./{SLUG}/lessons/05-missing.html"', hub)
        self.assertIn('<span class="topic-chapter-planned">05 Missing</span>', hub)
        # Primary action follows precedence: in_progress beats ready.
        self.assertIn("Continue: Ch 02", hub)
        self.assertIn('<span class="chapter-state">Ready</span>', hub)

    def test_render_file_check_no_hub_and_sync_hub(self) -> None:
        lesson_md = self.write_lesson(LESSON_EXAMPLE.read_text(encoding="utf-8"))
        self.write_reference(REFERENCE_EXAMPLE.read_text(encoding="utf-8"))
        lesson_html = lesson_md.with_suffix(".html")
        ref_html = self.topic_dir / "reference" / "index.html"
        hub_path = self.library / "index.html"
        sentinel = "<!-- sentinel hub -->\n"

        # --check compiles and prints counts but writes nothing at all.
        before = {
            path.relative_to(self.library): path.read_bytes()
            for path in self.library.rglob("*")
            if path.is_file()
        }
        proc = self.run_cli("render", "--slug", SLUG, "--check")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        after = {
            path.relative_to(self.library): path.read_bytes()
            for path in self.library.rglob("*")
            if path.is_file()
        }
        self.assertEqual(before, after)
        self.assertFalse(lesson_html.exists())
        self.assertFalse(ref_html.exists())
        self.assertRegex(proc.stdout, r"02-split-votes\.html \(\d[\d,]* words\)")

        # --file without --sync-hub writes only its own HTML.
        hub_path.write_text(sentinel, encoding="utf-8")
        topic_before = (self.topic_dir / "topic.json").read_text(encoding="utf-8")
        proc = self.run_cli("render", "--slug", SLUG, "--file", "lessons/02-split-votes.md")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertTrue(lesson_html.is_file())
        self.assertFalse(ref_html.exists())
        self.assertEqual(hub_path.read_text(encoding="utf-8"), sentinel)
        self.assertEqual((self.topic_dir / "topic.json").read_text(encoding="utf-8"), topic_before)

        # --file with --sync-hub rebuilds hub and normalizes chapter .md entries.
        proc = self.run_cli(
            "upsert-state",
            "--slug",
            SLUG,
            "--patch-json",
            json.dumps({"chapters": [{"num": 2, "file": "lessons/02-split-votes.md"}]}),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        hub_path.write_text(sentinel, encoding="utf-8")
        proc = self.run_cli(
            "render", "--slug", SLUG, "--file", "lessons/02-split-votes.md", "--sync-hub"
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        hub_text = hub_path.read_text(encoding="utf-8")
        self.assertNotEqual(hub_text, sentinel)
        self.assertIn("data-topic-row", hub_text)
        topic_after = json.loads((self.topic_dir / "topic.json").read_text(encoding="utf-8"))
        chapter_two = next(ch for ch in topic_after["chapters"] if ch["num"] == 2)
        self.assertEqual(chapter_two["file"], "lessons/02-split-votes.html")

        # --no-hub compiles the topic but leaves the hub untouched.
        hub_path.write_text(sentinel, encoding="utf-8")
        proc = self.run_cli("render", "--slug", SLUG, "--no-hub")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertTrue(lesson_html.is_file())
        self.assertTrue(ref_html.is_file())
        self.assertEqual(hub_path.read_text(encoding="utf-8"), sentinel)

        # --check exits 2 on validation errors and writes nothing.
        lesson_html.unlink()
        ref_html.unlink()
        broken = self.write_lesson(
            self._long_lesson("Broken lesson", 1600) + "\n:::bogus\nBody.\n:::\n",
            "03-broken.md",
        )
        self.write_lesson(self._long_lesson("Clean lesson", 1600), "01-clean.md")
        proc = self.run_cli("render", "--slug", SLUG, "--check")
        self.assertEqual(proc.returncode, 2, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("error:", proc.stderr.lower())
        self.assertIn("bogus", proc.stderr.lower())
        self.assertFalse(broken.with_suffix(".html").exists())
        self.assertFalse((self.topic_dir / "lessons" / "01-clean.html").exists())

    def test_cli_render_prints_word_count_and_warnings(self) -> None:
        self.write_lesson(LESSON_EXAMPLE.read_text(encoding="utf-8"))
        proc = self.run_cli(
            "render", "--slug", SLUG, "--file", "lessons/02-split-votes.md", "--allow-short"
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertRegex(
            proc.stdout, r"02-split-votes\.html \(\d[\d,]* words\)"
        )

        long_md = self.write_lesson(self._long_lesson("Long timer lesson", 3100), "03-long.md")
        proc = self.run_cli("render", "--slug", SLUG, "--file", "lessons/03-long.md", "--allow-short")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertRegex(proc.stdout, r"03-long\.html \(3,100 words\)")
        self.assertIn("warning:", proc.stderr.lower())
        self.assertTrue(long_md.with_suffix(".html").is_file())

    def _long_lesson(self, title: str, words: int) -> str:
        frontmatter = (
            "---\n"
            "chapter: 3\n"
            f'title: "{title}"\n'
            'description: "A generated lesson for CLI render checks."\n'
            'layer: "3 of 4"\n'
            "read_minutes: 2\n"
            "math: false\n"
            "scripts: []\n"
            "sources: []\n"
            "sidenotes: []\n"
            "---\n\n"
        )
        return frontmatter + " ".join(["timer"] * words) + "\n"

    def test_cli_retire_archives_protects_mastery_and_transfers_into_target(self) -> None:
        # Refuses to archive earned mastery without --into or --force.
        proc = self.run_cli("retire", "--slug", SLUG)
        self.assertNotEqual(proc.returncode, 0, f"stdout={proc.stdout}")
        self.assertIn("--into", proc.stderr)
        self.assertIn("--force", proc.stderr)
        self.assertTrue((self.topic_dir / "topic.json").is_file())

        proc = self.run_cli(
            "init-topic",
            "--title",
            "Raft v2",
            "--slug",
            "raft-v2",
            "--horizon",
            "intensive",
            "--mission",
            "A replacement Raft course",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self.run_cli(
            "upsert-state",
            "--slug",
            "raft-v2",
            "--patch-json",
            json.dumps(
                {
                    "subskills": [
                        {"id": "election", "name": "Leader election", "level": 1, "target_level": 4},
                        {"id": "timing", "name": "Timing budget", "level": 5, "target_level": 4},
                        {"id": "quorum", "name": "Quorum math", "level": 0, "target_level": 4},
                    ]
                }
            ),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # Mark one earned old subskill rusty with notes.
        proc = self.run_cli(
            "upsert-state",
            "--slug",
            SLUG,
            "--patch-json",
            json.dumps(
                {
                    "subskills": [
                        {
                            "id": "election",
                            "name": "Leader election",
                            "level": 2,
                            "target_level": 4,
                            "rusty": True,
                            "notes": "timer drift",
                        }
                    ]
                }
            ),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

        proc = self.run_cli("retire", "--slug", SLUG, "--into", "raft-v2")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("Retired topic", proc.stdout)
        self.assertFalse(self.topic_dir.exists())
        archived = list((self.library / "_archive").glob(f"{SLUG}-*"))
        self.assertEqual(len(archived), 1)
        self.assertTrue((archived[0] / "topic.json").is_file())

        target_topic = json.loads(
            (self.library / "raft-v2" / "topic.json").read_text(encoding="utf-8")
        )
        target_subs = {sub["id"]: sub for sub in target_topic["subskills"]}
        self.assertEqual(target_subs["election"]["level"], 2)
        self.assertTrue(target_subs["election"]["rusty"])
        self.assertEqual(target_subs["election"]["notes"], "timer drift")
        self.assertEqual(target_subs["timing"]["level"], 5)
        self.assertEqual(target_subs["quorum"]["level"], 3)

        hub = (self.library / "index.html").read_text(encoding="utf-8")
        self.assertNotIn(f'data-search-text="raft consensus', hub)
        self.assertIn("raft-v2", hub)
        listing = self.run_cli("list")
        self.assertNotIn(SLUG, listing.stdout)
        self.assertIn("raft-v2", listing.stdout)

        # --force archives without a transfer target.
        proc = self.run_cli(
            "init-topic",
            "--title",
            "Forced Topic",
            "--slug",
            "forced-topic",
            "--horizon",
            "sprint",
            "--mission",
            "Archive with force",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self.run_cli(
            "upsert-state",
            "--slug",
            "forced-topic",
            "--patch-json",
            json.dumps(
                {"subskills": [{"id": "basics", "name": "Basics", "level": 1, "target_level": 2}]}
            ),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self.run_cli("retire", "--slug", "forced-topic", "--force")
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertFalse((self.library / "forced-topic").exists())
        self.assertEqual(
            len(list((self.library / "_archive").glob("forced-topic-*"))), 1
        )


# --- render pipeline regression tests ---


class RenderPipelineRegressionTests(unittest.TestCase):
    """Regression tests for compile API, permalinks, warnings, and sources."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._base_tmp = tempfile.TemporaryDirectory()
        cls.base_library = Path(cls._base_tmp.name) / "library"
        cls.base_library.mkdir(parents=True, exist_ok=True)
        proc = run_library(
            cls.base_library,
            "init-topic",
            "--title",
            "Raft Consensus",
            "--slug",
            SLUG,
            "--horizon",
            "intensive",
            "--mission",
            "Ship a correct Raft implementation",
            "--tags",
            "distributed,consensus",
        )
        if proc.returncode != 0:
            raise RuntimeError(f"init-topic failed: {proc.stdout}\n{proc.stderr}")
        proc = run_library(
            cls.base_library,
            "upsert-state",
            "--slug",
            SLUG,
            "--patch-json",
            json.dumps(PATCH),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"upsert-state failed: {proc.stdout}\n{proc.stderr}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._base_tmp.cleanup()

    def workspace(self) -> tuple[Path, Path, dict]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        library = Path(tmp.name) / "library"
        shutil.copytree(self.base_library, library)
        topic_dir = library / SLUG
        topic = json.loads((topic_dir / "topic.json").read_text(encoding="utf-8"))
        return library, topic_dir, topic

    def write_lesson(self, topic_dir: Path, text: str, name: str = "02-split-votes.md") -> Path:
        path = topic_dir / "lessons" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_reference(self, topic_dir: Path, text: str) -> Path:
        path = topic_dir / "reference" / "index.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _short_lesson(self, title: str, words: int) -> str:
        frontmatter = (
            "---\n"
            "chapter: 3\n"
            f'title: "{title}"\n'
            'description: "A generated lesson for regression checks."\n'
            'layer: "3 of 4"\n'
            "read_minutes: 2\n"
            "math: false\n"
            "scripts: []\n"
            "sources: []\n"
            "sidenotes: []\n"
            "---\n\n"
        )
        return frontmatter + " ".join(["timer"] * words) + "\n"

    def _init_repo(self, root: Path, remote: str) -> None:
        root.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-C", str(root), "init"], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(root), "config", "user.email", "t@example.com"],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(root), "config", "user.name", "Test"],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(root), "remote", "add", "origin", remote],
            check=True,
            capture_output=True,
        )

    def _commit_all(self, root: Path, message: str) -> str:
        subprocess.run(["git", "-C", str(root), "add", "."], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(root), "commit", "-m", message], check=True, capture_output=True
        )
        return subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def test_permalinks_verify_pinned_commit_subdir_roots_and_absolute_paths(self) -> None:
        _, topic_dir, topic = self.workspace()
        with tempfile.TemporaryDirectory() as repo_tmp:
            base = Path(repo_tmp)
            repo1 = base / "repo1"
            self._init_repo(repo1, "git@github.com:org/repo1.git")
            (repo1 / "pkg").mkdir()
            (repo1 / "pkg" / "abs.py").write_text("x = 1\n", encoding="utf-8")
            sha1 = self._commit_all(repo1, "first")
            (repo1 / "pkg" / "second.py").write_text("x = 2\n", encoding="utf-8")
            self._commit_all(repo1, "second")
            (repo1 / "pkg" / "untracked.py").write_text("x = 3\n", encoding="utf-8")

            repo2 = base / "repo2"
            self._init_repo(repo2, "git@github.com:org/repo2.git")
            (repo2 / "pkg").mkdir()
            (repo2 / "pkg" / "untracked.py").write_text("x = 3\n", encoding="utf-8")
            (repo2 / "sources" / "extracts").mkdir(parents=True)
            (repo2 / "sources" / "extracts" / "foo.txt").write_text("repo2 copy\n", encoding="utf-8")
            sha2 = self._commit_all(repo2, "init")

            repo3 = base / "repo3"
            self._init_repo(repo3, "git@github.com:org/repo3.git")
            (repo3 / "sources" / "lib").mkdir(parents=True)
            (repo3 / "sources" / "lib" / "util.py").write_text("u = 1\n", encoding="utf-8")
            sha3 = self._commit_all(repo3, "init")

            topic["repo_path"] = str(repo1)
            topic["repo_commit"] = sha1
            local = topic_dir / "sources" / "extracts" / "foo.txt"
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_text("topic local copy\n", encoding="utf-8")
            (topic_dir / "SOURCES.md").write_text(
                f"- `{repo2}` @ `{sha2}`\n- `{repo3 / 'sources'}` @ `{sha3}`\n",
                encoding="utf-8",
            )
            abs_file = repo1 / "pkg" / "abs.py"
            lesson = (
                "---\n"
                "chapter: 2\n"
                'title: "Permalink lesson"\n'
                'description: "Checks code permalinks."\n'
                "read_minutes: 2\n"
                "math: false\n"
                "scripts: []\n"
                "sources:\n"
                '  - id: "1"\n'
                '    title: "Links"\n'
                f'    body: "Untracked `pkg/untracked.py:4`, subdir `lib/util.py:9`, '
                f"absolute `{abs_file}:12-14`, later `pkg/second.py`, local `sources/extracts/foo.txt`.\"\n"
                "sidenotes: []\n"
                "---\n\n"
                "Short body for permalink checks.\n"
            )
            md_path = self.write_lesson(topic_dir, lesson)
            compiled = render_md.compile_markdown_file(
                md_path, topic, TEMPLATES_DIR, allow_short=True
            )
            html = compiled.html
            self.assertIn(
                f'href="https://github.com/org/repo2/blob/{sha2}/pkg/untracked.py#L4"', html
            )
            self.assertIn(
                f'href="https://github.com/org/repo3/blob/{sha3}/sources/lib/util.py#L9"', html
            )
            self.assertIn(
                f'href="https://github.com/org/repo1/blob/{sha1}/pkg/abs.py#L12-L14"', html
            )
            self.assertIn(f'href="{local.resolve().as_uri()}"', html)
            self.assertNotIn(f"blob/{sha2}/sources/extracts/foo.txt", html)
            self.assertNotIn(f"blob/{sha1}/pkg/second.py", html)
            self.assertIn("<code>pkg/second.py</code>", html)

    def test_quiz_why_renders_inline_markdown_and_validates_roles(self) -> None:
        _, topic_dir, topic = self.workspace()
        quiz = (
            "\n\n:::quiz Which rule keeps term 7 safe?\n"
            "- [x] One vote per term.\n"
            "  why: Yes. `one-vote-per-term` keeps {term}`quorum` overlap honest.\n"
            "- [ ] Two votes per term.\n"
            "  why: No. It breaks safety.\n"
            "- [ ] No votes at all.\n"
            "  why: No. It breaks liveness.\n"
            ":::\n"
        )
        md_path = self.write_lesson(topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8") + quiz)
        compiled = render_md.compile_markdown_file(md_path, topic, TEMPLATES_DIR)
        html = compiled.html
        self.assertIn(
            '<template data-feedback-html>Yes. <code>one-vote-per-term</code> keeps '
            '<span class="term" data-term="Quorum"',
            html,
        )
        self.assertIn(
            'data-feedback="Yes. one-vote-per-term keeps quorum overlap honest."', html
        )

        bad_quiz = (
            "\n\n:::quiz Bad role?\n"
            "- [x] Option one.\n"
            "  why: Uses {term}`nonexistent`.\n"
            "- [ ] Option two.\n"
            "  why: Because two.\n"
            "- [ ] Option three.\n"
            "  why: Because three.\n"
            ":::\n"
        )
        bad_md = self.write_lesson(
            topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8") + bad_quiz
        )
        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.compile_markdown_file(bad_md, topic, TEMPLATES_DIR)
        message = str(ctx.exception)
        self.assertIn("nonexistent", message)
        match = re.search(r"02-split-votes\.md:(\d+):", message)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertGreater(int(match.group(1)), 1)

    def test_reference_renders_sources_section_for_citations(self) -> None:
        _, topic_dir, topic = self.workspace()
        ref_text = (
            "---\n"
            'title: "Manual"\n'
            'description: "Reference manual"\n'
            "sources:\n"
            '  - id: "1"\n'
            '    title: "Raft paper"\n'
            '    body: "Section 5.6 covers *timing*."\n'
            "---\n\n"
            "## Mechanics\n\n"
            "A leader needs a majority[^1].\n"
        )
        ref_md = self.write_reference(topic_dir, ref_text)
        compiled = render_md.compile_markdown_file(ref_md, topic, TEMPLATES_DIR)
        html = compiled.html
        self.assertIn('<section data-ref-section id="sources">', html)
        self.assertIn('<ol class="ref-sources">', html)
        self.assertIn('id="source-1" data-ref-item', html)
        self.assertIn('id="cite-1-1"', html)
        self.assertIn('href="#cite-1-1"', html)
        self.assertIn("Raft paper", html)
        self.assertIn("Section 5.6 covers <em>timing</em>.", html)
        self.assertIn('<li><a href="#sources">Sources</a></li>', html)

        manual_text = ref_text.replace(
            "## Mechanics", "## Sources\n\n- Manual list.\n\n## Mechanics", 1
        )
        manual_md = self.write_reference(topic_dir, manual_text)
        manual_html = render_md.compile_markdown_file(manual_md, topic, TEMPLATES_DIR).html
        self.assertNotIn('class="ref-sources"', manual_html)

    def test_chapter_ready_status_and_reference_back_href(self) -> None:
        _, topic_dir, topic = self.workspace()
        ref_md = self.write_reference(
            topic_dir,
            "---\n"
            'title: "Manual"\n'
            'description: "Reference manual"\n'
            "sources: []\n"
            "---\n\n"
            "## Mechanics\n\n"
            "A quorum is a majority of the whole cluster.\n",
        )

        mismatch = self.write_lesson(
            topic_dir, LESSON_EXAMPLE.read_text(encoding="utf-8"), "02-wrong-name.md"
        )
        mismatch_compiled = render_md.compile_markdown_file(mismatch, topic, TEMPLATES_DIR)
        mismatch_warnings = " ".join(mismatch_compiled.warnings)
        self.assertIn("does not match", mismatch_warnings)
        self.assertIn("02-split-votes.html", mismatch_warnings)
        self.assertIn("marked planned", " ".join(
            render_md.compile_markdown_file(
                self.write_lesson(
                    topic_dir,
                    self._short_lesson("Refresher: timers", 600),
                    "03-refresher-timers.md",
                ),
                topic,
                TEMPLATES_DIR,
            ).warnings
        ))

        def chapter(num: int, slug: str, status: str) -> dict:
            return {
                "num": num,
                "slug": slug,
                "title": slug.title(),
                "file": f"lessons/{num:02d}-{slug}.html",
                "status": status,
                "summary": "x",
                "read_minutes": 3,
            }

        topic["chapters"] = [
            chapter(1, "one", "ready"),
            chapter(2, "two", "ready"),
            chapter(3, "three", "ready"),
        ]
        html = render_md.compile_markdown_file(ref_md, topic, TEMPLATES_DIR).html
        self.assertIn('href="../lessons/01-one.html"', html)
        self.assertNotIn("../lessons/03-three.html", html)
        self.assertIn("Updated after chapter 03", html)

        topic["chapters"] = [
            chapter(1, "one", "in_progress"),
            chapter(2, "two", "ready"),
            chapter(3, "three", "ready"),
        ]
        html = render_md.compile_markdown_file(ref_md, topic, TEMPLATES_DIR).html
        self.assertIn('href="../lessons/01-one.html"', html)
        self.assertNotIn("../lessons/03-three.html", html)
        self.assertIn("Updated after chapter 01", html)

        topic["chapters"] = [
            chapter(1, "one", "completed"),
            chapter(2, "two", "ready"),
            chapter(3, "three", "ready"),
        ]
        html = render_md.compile_markdown_file(ref_md, topic, TEMPLATES_DIR).html
        self.assertIn('href="../lessons/02-two.html"', html)
        self.assertIn("Updated after chapter 01", html)

        topic["chapters"] = [
            chapter(1, "one", "planned"),
            chapter(2, "two", "planned"),
        ]
        html = render_md.compile_markdown_file(ref_md, topic, TEMPLATES_DIR).html
        self.assertIn('href="../index.html"', html)
        self.assertIn("Living reference", html)

    def test_leaked_term_role_in_backticks_rejected_and_glossary_warnings(self) -> None:
        _, topic_dir, topic = self.workspace()
        leak_md = self.write_lesson(
            topic_dir,
            LESSON_EXAMPLE.read_text(encoding="utf-8")
            + "\n\nLiteral `{term}`quorum` typo in a sentence.\n",
        )
        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.compile_markdown_file(leak_md, topic, TEMPLATES_DIR)
        message = str(ctx.exception)
        self.assertIn("literal '{term}'", message)
        self.assertRegex(message, r"02-split-votes\.md:\d+:")

        topic["glossary"] = [
            {"term": "term", "definition": "A logical clock.", "chapter": 1},
            {"term": "quorum", "definition": "A majority.", "chapter": 2},
            {"term": "split vote", "definition": "Divided votes.", "chapter": 3},
        ]
        lesson = self.write_lesson(
            topic_dir,
            self._short_lesson("Chapter one", 100).replace("chapter: 3", "chapter: 1")
            + "\n\nThe {term}`quorum` rule and a {term}`split vote` both matter.\n",
            "01-first.md",
        )
        compiled = render_md.compile_markdown_file(
            lesson, topic, TEMPLATES_DIR, allow_short=True
        )
        warnings = " ".join(compiled.warnings)
        self.assertIn("'Term'", warnings)
        self.assertIn("never referenced", warnings)
        self.assertIn("'Quorum'", warnings)
        self.assertIn("chapter 2", warnings)
        self.assertIn("'Split vote'", warnings)
        self.assertIn("chapter 3", warnings)

    def test_rendered_prose_word_count_excludes_fenced_code_and_prints_count(self) -> None:
        library, topic_dir, topic = self.workspace()
        lesson = (
            self._short_lesson("Code heavy", 200).replace("chapter: 3", "chapter: 2")
            + "\n```go\n"
            + " ".join(["code"] * 1500)
            + "\n```\n"
        )
        md_path = self.write_lesson(topic_dir, lesson)
        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.compile_markdown_file(md_path, topic, TEMPLATES_DIR)
        message = str(ctx.exception)
        self.assertIn("200 words", message)
        self.assertIn("1500", message)

        compiled = render_md.compile_markdown_file(
            md_path, topic, TEMPLATES_DIR, allow_short=True
        )
        self.assertEqual(compiled.word_count, 200)
        self.assertFalse(md_path.with_suffix(".html").exists())

        proc = run_library(
            library, "render", "--slug", SLUG, "--file", f"lessons/{md_path.name}", "--allow-short"
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertRegex(proc.stdout, r"02-split-votes\.html \(200 words\)")

    def test_render_check_no_hub_and_atomic_collect_all_errors(self) -> None:
        _, topic_dir, topic = self.workspace()
        clean = self.write_lesson(
            topic_dir,
            self._short_lesson("Clean", 600).replace("chapter: 3", "chapter: 1"),
            "01-clean.md",
        )
        self.write_lesson(
            topic_dir,
            LESSON_EXAMPLE.read_text(encoding="utf-8") + "\n\nBad {term}`nopea`.\n",
            "02-broken-a.md",
        )
        self.write_lesson(
            topic_dir,
            self._short_lesson("Broken B", 100) + "\n\nMissing[^99].\n",
            "03-broken-b.md",
        )
        compiled = render_md.compile_markdown_file(
            clean, topic, TEMPLATES_DIR, allow_short=True
        )
        self.assertIn("<html", compiled.html)
        self.assertFalse(clean.with_suffix(".html").exists())

        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.render_topic_markdown(topic_dir, topic, TEMPLATES_DIR, allow_short=True)
        message = str(ctx.exception)
        self.assertRegex(message, r"02-broken-a\.md:\d+")
        self.assertRegex(message, r"03-broken-b\.md:\d+")
        self.assertIn("nopea", message)
        self.assertIn("99", message)
        self.assertEqual(list(topic_dir.rglob("*.html")), [])

    def test_resumable_checkpoint_prompt_and_broken_local_lab_link(self) -> None:
        _, topic_dir, topic = self.workspace()
        base_text = LESSON_EXAMPLE.read_text(encoding="utf-8")
        lesson_md = self.write_lesson(topic_dir, base_text)
        compiled = render_md.compile_markdown_file(lesson_md, topic, TEMPLATES_DIR)
        self.assertIn(
            "learn raft-consensus checkpoint ch 02 [election, timing, quorum]: "
            "Explain why two candidates in the same term cannot both win",
            compiled.html,
        )
        self.assertFalse(lesson_md.with_suffix(".html").exists())

        labs = topic_dir / "labs"
        labs.mkdir(parents=True, exist_ok=True)
        (labs / "run.sh").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        ok_md = self.write_lesson(
            topic_dir, base_text + "\n\nRun [the lab](../labs/run.sh).\n"
        )
        render_md.compile_markdown_file(ok_md, topic, TEMPLATES_DIR)

        bad_md = self.write_lesson(
            topic_dir, base_text + "\n\nRun [the lab](../labs/missing.sh).\n"
        )
        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.compile_markdown_file(bad_md, topic, TEMPLATES_DIR)
        message = str(ctx.exception)
        self.assertIn("broken local link", message)
        self.assertIn("missing.sh", message)
        self.assertRegex(message, r"02-split-votes\.md:\d+:")


# --- svg validator regression tests ---


class SvgValidatorRegressionTests(unittest.TestCase):
    FRONTMATTER = (
        "---\n"
        "chapter: 1\n"
        'title: "SVG validator"\n'
        'description: "SVG validator regression checks."\n'
        'layer: "1 of 1"\n'
        "read_minutes: 4\n"
        "math: false\n"
        "scripts: []\n"
        "sources: []\n"
        "sidenotes: []\n"
        "---\n\n"
        "Intro paragraph for the SVG validator checks.\n\n"
    )

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.topic_dir = Path(tmp.name) / "library" / "svg-topic"
        self.lessons_dir = self.topic_dir / "lessons"
        self.lessons_dir.mkdir(parents=True, exist_ok=True)
        self.topic = {
            "slug": "svg-topic",
            "title": "SVG validator",
            "mission": "Catch bad SVG diagrams",
            "horizon": "intensive",
            "subskills": [
                {"id": "election", "name": "Election", "level": 0, "target_level": 4}
            ],
            "glossary": [],
            "chapters": [
                {
                    "num": 1,
                    "slug": "svg-check",
                    "title": "SVG validator",
                    "file": "lessons/01-svg-check.html",
                    "status": "in_progress",
                    "summary": "SVG checks.",
                    "read_minutes": 4,
                }
            ],
        }

    def _lesson_text(self, body: str) -> str:
        return self.FRONTMATTER + body.strip() + "\n"

    def _write_lesson(self, body: str) -> tuple[Path, str]:
        md_text = self._lesson_text(body)
        md_path = self.lessons_dir / "01-svg-check.md"
        md_path.write_text(md_text, encoding="utf-8")
        return md_path, md_text

    def _render_body(self, body: str) -> str:
        md_path, _ = self._write_lesson(body)
        out = render_md.render_markdown_file(
            md_path, self.topic, TEMPLATES_DIR, allow_short=True
        )
        return out.read_text(encoding="utf-8")

    def _assert_svg_error(self, body: str, *needles: str) -> str:
        md_path, _ = self._write_lesson(body)
        with self.assertRaises(render_md.RenderError) as ctx:
            render_md.render_markdown_file(
                md_path, self.topic, TEMPLATES_DIR, allow_short=True
            )
        message = str(ctx.exception)
        self.assertRegex(message, re.escape(md_path.name) + r":\d+:")
        for needle in needles:
            self.assertIn(needle.lower(), message.lower(), message)
        return message

    def test_svg_validator_own_box_tspan_rotate_entities_craft_bans_and_line_numbers(self) -> None:
        # 1. Own-box overflow fails at the actual source line (> 1).
        own_box_svg = (
            '<svg class="diagram" viewBox="0 0 400 120" role="img" aria-labelledby="fig-own">\n'
            '  <title id="fig-own">Own box overflow</title>\n'
            '  <rect class="d-node" x="40" y="20" width="100" height="50"/>\n'
            '  <text x="52" y="50">candidate term 7</text>\n'
            "</svg>"
        )
        md_path, md_text = self._write_lesson(own_box_svg)
        svg_line = next(
            i + 1
            for i, line in enumerate(md_text.splitlines())
            if line.lstrip().startswith("<svg")
        )
        self.assertGreater(svg_line, 1)
        with self.assertRaises(render_md.RenderError) as ctx_own:
            render_md.render_markdown_file(
                md_path, self.topic, TEMPLATES_DIR, allow_short=True
            )
        own_message = str(ctx_own.exception)
        self.assertRegex(own_message, re.escape(md_path.name) + rf":{svg_line}:")
        self.assertIn("overflows its box", own_message)

        # 2. Multi-line <tspan> children are measured separately and pass.
        tspan_svg = (
            '<svg class="diagram" viewBox="0 0 400 160" role="img" aria-labelledby="fig-tspan">\n'
            '  <title id="fig-tspan">Multi-line label</title>\n'
            '  <text x="40" y="40"><tspan x="40" dy="0">First line</tspan>'
            '<tspan x="40" dy="22">Second line</tspan></text>\n'
            "</svg>"
        )
        html = self._render_body(tspan_svg)
        self.assertIn("First line", html)

        # 3. A rotated axis label passes (center inside viewBox, no axis-aligned false positive).
        rotated_svg = (
            '<svg class="diagram" viewBox="0 0 240 240" role="img" aria-labelledby="fig-rot">\n'
            '  <title id="fig-rot">Rotated label</title>\n'
            '  <text class="d-label" x="20" y="120" transform="rotate(-90 20 120)">'
            "latency budget axis</text>\n"
            "</svg>"
        )
        self.assertIn("latency budget axis", self._render_body(rotated_svg))

        # 4. Named HTML entities are decoded before parsing and still bounds-checked.
        entity_ok_svg = (
            '<svg class="diagram" viewBox="0 0 240 80" role="img" aria-labelledby="fig-entity">\n'
            '  <title id="fig-entity">Entity label</title>\n'
            '  <text x="20" y="40">A &rarr; B</text>\n'
            "</svg>"
        )
        self.assertIn("&rarr;", self._render_body(entity_ok_svg))
        entity_overflow_svg = (
            '<svg class="diagram" viewBox="0 0 50 80" role="img" aria-labelledby="fig-entity-ov">\n'
            '  <title id="fig-entity-ov">Entity overflow</title>\n'
            '  <text x="20" y="40">A &rarr; B</text>\n'
            "</svg>"
        )
        self._assert_svg_error(entity_overflow_svg, "overflows viewBox")

        # 5. Malformed SVG XML raises instead of being skipped.
        malformed_svg = (
            '<svg class="diagram" viewBox="0 0 200 80" role="img" aria-labelledby="fig-bad">\n'
            '  <title id="fig-bad">Malformed</title>\n'
            '  <text x="20" y="40">unclosed\n'
            "</svg>"
        )
        self._assert_svg_error(malformed_svg, "malformed SVG XML")

        # 6. Craft bans.
        base_open = '<svg class="diagram" viewBox="0 0 200 100" role="img" aria-labelledby="fig-ban">'
        base_title = '<title id="fig-ban">Craft ban</title>'
        base_rect = '<rect class="d-node" x="20" y="20" width="80" height="40"/>'
        self._assert_svg_error(
            f'{base_open}{base_title}'
            '<rect class="d-node" x="20" y="20" width="80" height="40" fill="#ff0000"/></svg>',
            "inline color",
        )
        self._assert_svg_error(
            '<svg class="diagram" width="720" viewBox="0 0 200 100" role="img" aria-labelledby="fig-ban">'
            f"{base_title}{base_rect}</svg>",
            "fixed width/height",
        )
        self._assert_svg_error(
            f'{base_open}{base_rect}</svg>',
            "title",
        )
        self._assert_svg_error(
            '<svg class="diagram" role="img" aria-labelledby="fig-ban">'
            f"{base_title}{base_rect}</svg>",
            "4-number viewBox",
        )
        self._assert_svg_error(
            '<svg class="diagram" viewBox="0 0 200 100" aria-labelledby="fig-ban">'
            f"{base_title}{base_rect}</svg>",
            'role="img"',
        )
        marker_defs = (
            '<defs><marker id="arrow-dup" viewBox="0 0 10 10" refX="9" refY="5" '
            'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M0 0 10 5 0 10z" fill="context-stroke"/></marker></defs>'
        )
        first_svg = (
            '<svg class="diagram" viewBox="0 0 200 100" role="img" aria-labelledby="fig-dup-1">'
            '<title id="fig-dup-1">First</title>'
            f"{marker_defs}"
            '<line class="d-flow" x1="20" y1="20" x2="80" y2="20" marker-end="url(#arrow-dup)"/></svg>'
        )
        second_svg = first_svg.replace("fig-dup-1", "fig-dup-2")
        self._assert_svg_error(first_svg + "\n\n" + second_svg, "duplicate marker id")


# --- reference/glossary example regression tests ---


class ReferenceGlossaryExampleTests(unittest.TestCase):
    def _render_reference(self, reference_md: str) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        library = Path(tmp.name) / "library"
        proc = run_library(
            library,
            "init-topic",
            "--title",
            "Raft Consensus",
            "--slug",
            SLUG,
            "--horizon",
            "intensive",
            "--mission",
            "Ship a correct Raft implementation",
            "--tags",
            "distributed,consensus",
        )
        self.assertEqual(proc.returncode, 0, f"init-topic failed: {proc.stdout}\n{proc.stderr}")
        proc = run_library(
            library, "upsert-state", "--slug", SLUG, "--patch-json", json.dumps(PATCH)
        )
        self.assertEqual(proc.returncode, 0, f"upsert-state failed: {proc.stdout}\n{proc.stderr}")
        topic_dir = library / SLUG
        topic = json.loads((topic_dir / "topic.json").read_text(encoding="utf-8"))
        md_path = topic_dir / "reference" / "index.md"
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(reference_md, encoding="utf-8")
        out = render_md.render_markdown_file(md_path, topic, TEMPLATES_DIR)
        return out.read_text(encoding="utf-8")

    def test_reference_manual_glossary_overrides_auto_glossary(self) -> None:
        manual = (
            "---\n"
            'title: "Manual Glossary Reference"\n'
            'description: "Override test."\n'
            "math: false\n"
            "scripts: []\n"
            "---\n\n"
            "## Overview\n\n"
            "Raft keeps logs consistent.\n\n"
            "## Glossary\n\n"
            "Custom definitions authored on the page.\n\n"
            '<dl class="glossary">\n'
            "<div data-ref-item>\n"
            '<dt id="g-term">term</dt>\n'
            "<dd>Manual term definition.</dd>\n"
            "</div>\n"
            "</dl>\n"
        )
        html = self._render_reference(manual)
        self.assertIn("Manual term definition.", html)
        self.assertEqual(html.count('<dl class="glossary">'), 1)
        self.assertNotIn("A logical clock number carried by every RPC.", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
