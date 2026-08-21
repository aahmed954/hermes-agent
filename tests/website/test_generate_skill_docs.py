"""Tests for website/scripts/generate-skill-docs.py.

The generator turns every `skills/**/SKILL.md` into a Docusaurus page before
the `docs-site-checks` CI workflow runs `ascii-guard lint` on the result. If
a SKILL.md contains ASCII diagrams (box-drawing chars in a fenced code block)
without its own `<!-- ascii-guard-ignore -->` markers, the generator must
add them defensively — otherwise every PR touching `website/**` fails lint
on unrelated skill content.

Regression for issue #15305.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = REPO_ROOT / "website" / "scripts" / "generate-skill-docs.py"


@pytest.fixture(scope="module")
def gen_module():
    """Load generate-skill-docs.py as a module (hyphenated filename, not importable via normal import)."""
    spec = importlib.util.spec_from_file_location("generate_skill_docs", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_code_block_without_box_chars_is_not_wrapped(gen_module):
    """Plain bash/python code blocks should stay uncluttered."""
    body = "Intro.\n\n```bash\npip install foo\nfoo --run\n```\n\nOutro."
    result = gen_module.mdx_escape_body(body)
    assert "ascii-guard-ignore" not in result
    assert "pip install foo" in result


def test_code_block_with_box_chars_gets_wrapped(gen_module):
    """A code fence containing Unicode box-drawing chars must be wrapped in
    ascii-guard-ignore comments so the docs-site-checks lint can't fail on
    a skill's own diagram (issue #15305)."""
    body = (
        "Some text.\n\n"
        "```\n"
        "┌─────────┐\n"
        "│ diagram │\n"
        "└─────────┘\n"
        "```\n\n"
        "More text."
    )
    result = gen_module.mdx_escape_body(body)
    assert "<!-- ascii-guard-ignore -->" in result
    assert "<!-- ascii-guard-ignore-end -->" in result
    # The wrapper must sit OUTSIDE the fence, not inside.
    wrap_open = result.index("<!-- ascii-guard-ignore -->")
    fence_open = result.index("```\n┌")
    assert wrap_open < fence_open


def test_multiple_code_blocks_only_box_ones_wrapped(gen_module):
    """Mixed body: plain code stays plain, box code gets wrapped."""
    body = (
        "```bash\necho hi\n```\n\n"
        "```\n┌──┐\n│  │\n└──┘\n```\n\n"
        "```python\nprint('ok')\n```"
    )
    result = gen_module.mdx_escape_body(body)
    # exactly one wrap pair
    assert result.count("<!-- ascii-guard-ignore -->") == 1
    assert result.count("<!-- ascii-guard-ignore-end -->") == 1
    # plain blocks untouched
    assert "echo hi" in result
    assert "print('ok')" in result


def test_tilde_fenced_box_is_wrapped(gen_module):
    """The generator supports both ``` and ~~~ fences — both must be covered."""
    body = "~~~\n│ box │\n~~~"
    result = gen_module.mdx_escape_body(body)
    assert "<!-- ascii-guard-ignore -->" in result


def test_already_wrapped_source_double_wraps_harmlessly(gen_module):
    """If the SKILL.md already has ascii-guard-ignore markers, the generator's
    extra wrap is harmless (ascii-guard tolerates adjacent duplicate markers).
    The test just verifies we don't crash and the content survives."""
    body = (
        "<!-- ascii-guard-ignore -->\n"
        "```\n┌─┐\n└─┘\n```\n"
        "<!-- ascii-guard-ignore-end -->"
    )
    result = gen_module.mdx_escape_body(body)
    assert "┌─┐" in result
    # At least one marker pair survives
    assert "<!-- ascii-guard-ignore -->" in result
    assert "<!-- ascii-guard-ignore-end -->" in result


def test_box_drawing_detection_covers_common_chars(gen_module):
    """Smoke-test that the char set covers box-drawing ranges actually used
    in skill diagrams."""
    # Sample from real SKILL.md diagrams (segment-anything, research-paper-writing, etc.)
    for ch in "┌┐└┘─│├┤┬┴┼═║╔╗╚╝╭╮╯╰▶◀▲▼":
        assert ch in gen_module._BOX_DRAWING_CHARS, f"missing: {ch!r}"


def test_bundled_catalog_explains_missing_local_skills(gen_module):
    """The bundled catalog should explain how to restore a listed skill that
    was removed from the local profile's skills tree."""
    result = gen_module.build_catalog_md_bundled([])
    assert "respects local deletions and user edits" in result
    assert "hermes skills reset <name> --restore" in result


def _skill_meta(
    *, source_kind: str, category: str, slug: str, sub: str | None = None
) -> dict[str, str | None]:
    return {
        "source_kind": source_kind,
        "category": category,
        "slug": slug,
        "sub": sub,
        "rel_path": f"{category}/{slug}",
    }


def test_related_skill_links_are_portable_relative_file_links(gen_module):
    """Generated cross-links must survive a non-root base URL and localization."""
    source = _skill_meta(source_kind="bundled", category="research", slug="paper")
    target = _skill_meta(
        source_kind="optional",
        category="software-development",
        slug="subagent-driven-development",
    )
    rendered = gen_module.render_skill_page(
        source,
        {"name": "paper", "metadata": {"hermes": {"related_skills": ["worker"]}}},
        "Body",
        skill_index={"worker": target},
    )

    assert (
        "[`worker`](../../optional/software-development/"
        "software-development-subagent-driven-development.md)" in rendered
    )
    assert "/docs/user-guide/skills/" not in rendered


def test_stale_generated_pages_are_removed_without_touching_handwritten_files(
    gen_module, monkeypatch, tmp_path
):
    skills_pages = tmp_path / "user-guide" / "skills"
    keep = skills_pages / "bundled" / "research" / "research-current.md"
    stale = skills_pages / "optional" / "research" / "research-removed.md"
    handwritten = skills_pages / "optional" / "research" / "notes.md"
    for path in (keep, stale, handwritten):
        path.parent.mkdir(parents=True, exist_ok=True)
    marker = gen_module.GENERATED_PAGE_MARKER
    keep.write_text(f"{marker}\ncurrent\n", encoding="utf-8")
    stale.write_text(f"{marker}\nstale\n", encoding="utf-8")
    handwritten.write_text("# Human-authored notes\n", encoding="utf-8")
    monkeypatch.setattr(gen_module, "SKILLS_PAGES", skills_pages)

    removed = gen_module.remove_stale_generated_pages({keep})

    assert removed == [stale]
    assert keep.exists()
    assert not stale.exists()
    assert handwritten.exists()


def test_localized_skill_links_follow_current_source_and_drop_removed_targets(gen_module):
    worker = _skill_meta(
        source_kind="optional",
        category="software-development",
        slug="subagent-driven-development",
    )
    content = (
        "| 相关 skill | "
        "[`worker`](/user-guide/skills/bundled/software-development/old-worker), "
        "[`writing-plans`](/user-guide/skills/bundled/software-development/"
        "software-development-writing-plans) |\n"
    )

    refreshed = gen_module.refresh_localized_skill_links(
        content, {"worker": worker}
    )

    assert (
        "[`worker`](/user-guide/skills/optional/software-development/"
        "software-development-subagent-driven-development)" in refreshed
    )
    assert "[`writing-plans`](" not in refreshed
    assert "`writing-plans`" in refreshed


def test_localized_catalog_removes_rows_for_skills_no_longer_shipped(gen_module):
    worker = _skill_meta(
        source_kind="optional",
        category="software-development",
        slug="subagent-driven-development",
    )
    content = (
        "| 技能 | 描述 | 路径 |\n"
        "|---|---|---|\n"
        "| [`worker`](/user-guide/skills/bundled/software-development/old-worker) "
        "| 当前技能 | `worker` |\n"
        "| [`removed`](/user-guide/skills/bundled/apple/removed) "
        "| 已删除技能 | `removed` |\n"
    )

    refreshed = gen_module.refresh_localized_catalog(content, {"worker": worker})

    assert "old-worker" not in refreshed
    assert "software-development-subagent-driven-development" in refreshed
    assert "[`removed`]" not in refreshed
    assert "已删除技能" not in refreshed
