"""
Bridge between markdownlint-cli2's own MD001 (heading-increment) rule and
this project's heading hierarchy detector.

markdownlint already walks consecutive heading levels and flags a skip
(e.g. H2 straight to H4) via MD001 — and, via its `front_matter_title`
default, already treats this project's frontmatter `title:` as a virtual
H1, which is the same convention ai-workflows.yaml's `require_h1: false`
comment describes. Re-implementing that level-to-level comparison in
Python duplicated a check already running in CI, so ai_workflows/headings_check.py
no longer does it: this module reads markdownlint-cli2's own JSON output
(written by a dedicated run with the JSON formatter, see
.markdownlint-cli2-headings.yaml and the "Headings Check Workflow" CI job) instead.

What stays in Python (ai_workflows/headings_check.py): deciding whether a flagged
skip is actually allowed per this project's allow_h{n}_skip config
(MD001 is a blanket "never skip" rule with no per-level exceptions), and
max_nesting_depth (MD001 has no "too deep" concept at all, only
"don't skip a level").
"""

import json
from pathlib import Path
from typing import Dict, Optional, Set


def load_md001_violations(
    json_path: str, docs_prefix: str = "docs/"
) -> Optional[Dict[str, Set[int]]]:
    """
    Load markdownlint-cli2-formatter-json output and return the line
    numbers it flagged under MD001 (heading-increment), keyed by file
    path relative to docs_prefix (matching DocumentInput.file_path).

    Args:
        json_path: Path to the JSON file written by markdownlint-cli2's
            JSON formatter (see .markdownlint-cli2-headings.yaml's
            outputFormatters)
        docs_prefix: Prefix to strip from markdownlint's fileName (which
            is relative to the repo root the CLI was invoked from) to
            match the docs-root-relative paths ai_workflows/scan.py produces

    Returns:
        {file_path: {line_number, ...}} for files with at least one MD001
        hit. None if json_path doesn't exist or can't be parsed — callers
        should treat that as "skip detection didn't run this pass" and
        say so, rather than silently reporting zero issues as if the
        check succeeded.
    """
    path = Path(json_path)
    if not path.exists():
        return None

    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None

    result: Dict[str, Set[int]] = {}

    for entry in entries:
        if "MD001" not in entry.get("ruleNames", []):
            continue

        file_name = entry["fileName"].replace("\\", "/")
        rel_path = file_name[len(docs_prefix):] if file_name.startswith(docs_prefix) else file_name

        result.setdefault(rel_path, set()).add(entry["lineNumber"])

    return result
