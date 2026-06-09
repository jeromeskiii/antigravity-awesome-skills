#!/usr/bin/env python3
"""
AgentForge rebrand: one-shot brand migration for sickn33/antigravity-awesome-skills.

Strategy:
  - Brand/package/URL/slug references to 'antigravity-awesome-skills' -> 'agentforge-skills'
  - Display name 'Antigravity Awesome Skills' -> 'AgentForge Skills'
  - 'Antigravity' used as the brand -> 'AgentForge' (in headings, titles, badges, social handles,
    package metadata, plugin display names, README hero, etc.)
  - 'AAS' as the brand abbreviation / plugin prefix -> 'AF'
  - 'aas-' file/asset prefix -> 'af-'
  - 'antigravity-bundle-*' slugs -> 'agentforge-bundle-*'
  - 'sickn33/antigravity-awesome-skills' -> 'sickn33/agentforge-skills'
  - '@AASkills_' social -> '@AgentForge_'
  - KEPT: the 'Antigravity' AI IDE/CLI tool name (third-party product), 'agy' CLI, etc.
    The tool name is preserved; we only convert when the word is clearly the project's brand.
  - Version bump 12.2.1 -> 13.0.0
  - Plugin display names 'AAS X' -> 'AF X'
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # tools/scripts/rebrand.py -> project root
SCRIPT_WORKTREE = Path(__file__).resolve().parents[2]  # worktree this script lives in


# --- Replacement rules -------------------------------------------------------

# Order matters: longer / more specific phrases first.

# Compound / phrase replacements (case-sensitive first, then case-insensitive)
# Format: (pattern, replacement). Patterns are raw strings or compiled regex; replacements are raw.
# Each entry is applied in order. Use the `regex:` prefix to mark an entry as a regex with a
# negative lookbehind for context-safe replacement.
PHRASE_REPLACEMENTS: list[tuple[str, str]] = [
    # OUR GitHub URLs (longest first; protects against the bare rule matching other forks)
    ("sickn33/antigravity-awesome-skills", "sickn33/agentforge-skills"),
    # OUR GitHub Pages URL
    ("sickn33.github.io/antigravity-awesome-skills", "sickn33.github.io/agentforge-skills"),
    # Bare package / npm command. Allowed preceding characters: start-of-string, whitespace,
    # quotes, brackets, punctuation, AND `/` (for filename references like
    # `docs/users/antigravity-awesome-skills-...md`). Third-party forks whose GitHub URL
    # contains `/antigravity-awesome-skills` are protected via the sentinel mechanism in
    # `_apply_phrases` (see _THIRD_PARTY_FORKS).
    (
        r"(?<![\w.-])antigravity-awesome-skills",
        "agentforge-skills",
    ),
    # URL-encoded forms (npm badge `npx%20antigravity--awesome--skills`, etc.)
    ("antigravity--awesome--skills", "agentforge--skills"),
    ("antigravity%2Dawesome%2Dskills", "agentforge%2Dskills"),
    # Bundle slugs (our plugin marketplace uses `antigravity-bundle-*`)
    ("antigravity-bundle-", "agentforge-bundle-"),
    # Display name (exact, title case)
    ("Antigravity Awesome Skills", "AgentForge Skills"),
    # Asset file prefix
    ("aas-readme-hero", "af-readme-hero"),
    ("aas-social-card", "af-social-card"),
    ("aas-logo", "af-logo"),
    # Social handle (with and without '@')
    ("@AASkills_", "@AgentForge_"),
    ("AASkills_", "AgentForge_"),
    # Generic lowercase `aas-` prefix — be careful: this is broad. Limit to file/asset contexts
    # (preceded by `/`, ` `, `"`, `(`, `[`, start-of-string).
    (
        r"(?<![\w])aas-",
        "af-",
    ),
]

# Word-boundary regex replacements. Each entry: (pattern, replacement, flags)
# Use re.sub with a compiled pattern. We avoid touching the 'Antigravity' tool name
# by restricting to clearly brand contexts (e.g. preceded by a non-letter and followed by
# a non-letter that is NOT ' ' followed by a tool name like 'CLI', '2.0', 'IDE', etc.).
WORD_BOUNDARY: list[tuple[re.Pattern, str]] = []


def compile_word_boundary() -> list[tuple[re.Pattern, str]]:
    rules: list[tuple[re.Pattern, str]] = []

    # 'AAS' (uppercase) as a brand abbreviation / plugin prefix. Must not be inside a URL
    # path or filename. We match it as a standalone token: word boundary, not preceded/followed
    # by [a-z0-9-].
    # We rely on the PHRASE_REPLACEMENTS above to have already handled lowercase 'aas-' and
    # 'aas-' inside URLs. For uppercase AAS, the contexts are: 'AAS Web App Builder',
    # 'AAS X' in tables, '\"AAS ...\"' etc. Also 'AASkills' (the social handle) was already
    # replaced via PHRASE_REPLACEMENTS.
    rules.append((
        re.compile(r"\bAAS\b"),
        "AF",
    ))

    # 'Antigravity' as the brand, but NOT when it refers to the Antigravity tool/IDE/CLI.
    # The tool is referred to as:
    #   - 'Antigravity' (bare, in install lists / feature lists)
    #   - 'Antigravity CLI' / 'Antigravity 2.0' / 'Antigravity AI IDE' / 'Antigravity IDE'
    #   - 'the Antigravity' / 'for Antigravity' / 'in Antigravity' (when listed among tools)
    # We treat 'Antigravity' as the brand when it appears in clearly branding contexts:
    #   - At the start of a heading or as a title word (preceded by '#', '*', '|', '[', etc.)
    #   - In the package.json 'description' or 'name' fields (handled by PHRASE)
    #   - In a 'name' / 'displayName' / 'title' / 'label' field in JSON/YAML
    #   - Inside the social card / hero asset alt text we already changed
    #   - Inside the README hero title (handled by PHRASE 'Antigravity Awesome Skills')
    #
    # Heuristic: 'Antigravity' is the brand when it is NOT followed by 'CLI', 'IDE',
    # '2.0', '1.0', 'AI', or preceded by 'the ', 'for ', 'in ', 'with ', 'via ',
    # 'your ', 'an ' (tool reference).
    #
    # We do TWO passes:
    #   Pass A: Replace 'Antigravity' in clear brand contexts (titles, headings, package
    #           metadata, display names).
    #   Pass B: Leave everything else alone.
    # Rather than trying to be clever in regex, we will:
    #   - In .md files: replace only in lines that look like a heading (#, ##, ###, etc.) or
    #     that start with '| ' (table row, brand cell) or that match the package description.
    #   - In .json files: replace inside 'name', 'displayName', 'title', 'description' values
    #     when the surrounding key indicates branding ('Antigravity Awesome Skills', 'project',
    #     'AAS', 'antigravity-awesome-skills', 'sickn33/...'). Also inside 'name' values of
    #     marketplace entries.
    #   - Otherwise: skip.

    return rules


# --- File-type-specific handlers --------------------------------------------


def _apply_phrases(text: str) -> str:
    """Apply PHRASE_REPLACEMENTS to text. Each entry is treated as a regex (re.sub)."""
    # Protect third-party forks from the bare `antigravity-awesome-skills` rule by replacing
    # them with a sentinel first, then restoring the sentinel at the end.
    sentinels: list[tuple[str, str]] = []
    for user in _THIRD_PARTY_FORKS:
        sentinel = f"__FORK_{user.upper().replace('-', '_').replace('.', '_')}__"
        original = f"{user}/antigravity-awesome-skills"
        if original in text:
            text = text.replace(original, sentinel)
            sentinels.append((sentinel, original))

    for old, new in PHRASE_REPLACEMENTS:
        text = re.sub(old, new, text)

    for sentinel, original in sentinels:
        text = text.replace(sentinel, original)

    return text


# Third-party forks referenced in docs/credits that must NOT be renamed.
_THIRD_PARTY_FORKS = [
    "iradoweck",
]


def transform_markdown_text(text: str) -> str:
    """Transform Markdown content."""
    text = _apply_phrases(text)
    # Brand 'AAS' as standalone token -> 'AF'.
    text = re.sub(r"\bAAS\b", "AF", text)
    # Version bump in registry-sync header (12.2.1 -> 13.0.0).
    text = re.sub(
        r"(<!--\s*registry-sync:\s*version=)12\.2\.1(\b)",
        r"\g<1>13.0.0\g<2>",
        text,
    )
    # Also bump prose mentions like "Release 12.2.1" / "V12.2.1".
    text = re.sub(r"\bRelease\s+12\.2\.1\b", "Release 13.0.0", text)
    text = re.sub(r"\bV12\.2\.1\b", "V13.0.0", text)

    # 'Antigravity' as brand in headings / table cells.
    lines = text.split("\n")
    out: list[str] = []
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("#") or stripped.startswith("|"):
            def _brand_repl(m: re.Match) -> str:
                after = m.string[m.end():m.start() + 200]  # type: ignore[attr-defined]
                after_segment = after[:30]
                before_segment = line[max(0, m.start() - 10):m.start()]
                if re.match(r"^\s+(CLI|IDE|AI|2\.0|1\.0)\b", after_segment):
                    return m.group(0)
                if re.search(r"\b(the|for|in|with|via|your|an|to|on)\s+$", before_segment, re.IGNORECASE):
                    return m.group(0)
                return "AgentForge"
            new_line = re.sub(r"\bAntigravity\b", _brand_repl, line)
            out.append(new_line)
        else:
            out.append(line)
    return "\n".join(out)


def transform_json_text(text: str) -> str:
    """Transform JSON content. Loads, walks, replaces, dumps."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return _apply_phrases(re.sub(r"\bAAS\b", "AF", text))

    data = _walk_json(data)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _walk_json(node, parent_key: str | None = None, *, is_key: bool = False):
    if isinstance(node, dict):
        return {_transform_brand_string(k, parent_key, is_key=True):
                _walk_json(v, parent_key=k)
                for k, v in node.items()}
    if isinstance(node, list):
        return [_walk_json(x, parent_key=parent_key) for x in node]
    if isinstance(node, str):
        return _transform_brand_string(node, parent_key, is_key=is_key)
    return node


def _transform_brand_string(s: str, parent_key: str | None = None, *, is_key: bool = False) -> str:
    out = _apply_phrases(s)
    out = re.sub(r"\bAAS\b", "AF", out)
    if is_key:
        # For dict keys, only apply phrase + AAS; do NOT replace 'Antigravity' as brand
        # (we can't tell from context whether a key is brand or tool, and keys are usually
        # package names / slugs which the phrase rules already handle).
        return out
    if parent_key in _BRAND_KEYS:
        def _m(m: re.Match) -> str:
            after = out[m.end():m.end() + 30]
            if re.match(r"^\s*(CLI|IDE|AI\s+IDE|2\.0|1\.0|editor|extension|desktop)\b", after, re.IGNORECASE):
                return m.group(0)
            return "AgentForge"
        out = re.sub(r"\bAntigravity\b", _m, out)
    return out


_BRAND_KEYS = {
    "name", "displayName", "display_name", "title", "label", "fullName", "full_name",
    "projectName", "packageName",
}


def transform_yaml_text(text: str) -> str:
    """YAML: be conservative. Apply phrase replacements and standalone AAS only.
    'Antigravity' is left as-is in YAML because YAML frontmatter often references the tool
    platform list. The display name 'Antigravity Awesome Skills' is replaced by phrase.
    """
    out = _apply_phrases(text)
    out = re.sub(r"\bAAS\b", "AF", out)
    return out


def transform_text_file(path: Path) -> str | None:
    """Read file, transform, return new content (or None if no change)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None

    suffix = path.suffix.lower()
    if suffix in {".md", ".markdown"}:
        new_text = transform_markdown_text(text)
    elif suffix == ".json":
        new_text = transform_json_text(text)
        # Version bump (12.2.1 -> 13.0.0) in any JSON file that has a top-level "version" field.
        # We re-parse the TRANSFORMED new_text to apply the version change, so we don't
        # discard the prior brand replacements.
        try:
            data = json.loads(new_text)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and data.get("version") == "12.2.1":
            data["version"] = "13.0.0"
            new_text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    elif suffix in {".yml", ".yaml"}:
        new_text = transform_yaml_text(text)
    elif suffix in {".js", ".cjs", ".mjs", ".ts", ".tsx", ".py", ".sh", ".bat", ".html",
                    ".svg", ".xml", ".txt", ".webmanifest", ".gitignore", ".gitattributes",
                    ".css", ".tmpl"}:
        # Generic text: phrase + AAS only, leave 'Antigravity' for the tool name.
        out = _apply_phrases(text)
        out = re.sub(r"\bAAS\b", "AF", out)
        new_text = out
    else:
        # Unknown: phrase-only.
        out = _apply_phrases(text)
        out = re.sub(r"\bAAS\b", "AF", out)
        new_text = out

    if new_text != text:
        return new_text
    return None


def should_skip(path: Path) -> bool:
    p = Path(path)
    # VCS / build / caches — match exact component, not substring.
    skip_parts = {".git", "node_modules", ".tmp"}
    parts = p.parts
    for part in parts:
        if part in skip_parts:
            return True
    # Peer worktrees (we run inside a worktree; the script's own dir is excluded below).
    for i, part in enumerate(parts):
        if part == ".worktrees" and i + 1 < len(parts):
            wt_dir = str(Path(*parts[: i + 2]))
            if wt_dir != str(SCRIPT_WORKTREE):
                return True
    # Generated artifacts: regenerated by `npm run chain && npm run catalog`.
    rel = p.name
    if rel in {"CATALOG.md", "skills_index.json"}:
        return True
    # This very script
    if p.name == "rebrand.py":
        return True
    return False


SCRIPT_WORKTREE = Path(__file__).resolve().parents[2]  # tools/scripts/rebrand.py -> worktree root


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Write changes (default: dry run)")
    ap.add_argument("--root", default=str(ROOT), help="Root to scan")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    changed: list[Path] = []
    skipped: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if should_skip(path):
            continue
        new = transform_text_file(path)
        if new is None:
            continue
        if args.apply:
            path.write_text(new, encoding="utf-8")
        changed.append(path)

    print(f"[rebrand] {'Applied' if args.apply else 'Would change'} {len(changed)} files")
    for p in changed[:20]:
        print(f"  {p.relative_to(root)}")
    if len(changed) > 20:
        print(f"  ... and {len(changed) - 20} more")
    return 0


if __name__ == "__main__":
    sys.exit(main())
