"""
Phase 2 (Headings check): Detect heading hierarchy violations using Python + config
rules, cross-referenced against markdownlint-cli2's own MD001
(heading-increment) results.

Skip detection (an H2 followed directly by an H4, for instance) used to
be hand-rolled here by comparing each heading's level to the previous
one. That duplicated a check this project's CI already runs: markdownlint's
MD001 rule does the same walk, and its `front_matter_title` default
already matches this project's convention of treating the frontmatter
`title` as a virtual H1 (see ai-workflows.yaml's `require_h1: false` comment).
So the walk itself is now markdownlint's job — this module reads its
result (via ai_workflows.markdownlint_bridge) instead of recomputing it, and
only keeps the parts no linter rule covers:
  - max_nesting_depth: markdownlint has no "too deep" rule, only
    "don't skip a level."
  - the allow_h{n}_skip policy: MD001 is a blanket "never skip" rule
    with no per-level exceptions, so honoring this project's per-level
    configuration still has to happen here.

Design principles (mirrors ai_workflows/candidate_finder.py):
- Deterministic: exact line numbers, no LLM guessing
- Transparent: classify violation type for understanding
- Pragmatic: let Groq decide severity (we just flag); let markdownlint
  decide whether a heading skips a level (we just decide whether this
  project's config allows it)
"""

from typing import Dict, List, Set

from ai_workflows.documents import HeadingNode, HeadingHierarchyIssue


def detect_hierarchy_violations(
    headings: List[HeadingNode],
    hierarchy_rules: Dict,
    md001_lines: Set[int] = frozenset(),
) -> List[HeadingHierarchyIssue]:
    """
    Detect heading hierarchy violations for a single document.

    Args:
        headings: Headings for one document, in document order (from
            ai_workflows.parsing.parse_headings_from_markdown)
        hierarchy_rules: From ai-workflows.yaml's
            workflows.headings_check.config.hierarchy_rules, e.g.:
            {
                "require_h1": True,
                "allow_h1_skip": False,
                "allow_h2_skip": False,
                "max_nesting_depth": 4,
            }
            A level's skip is permitted via "allow_h{level}_skip"; any
            level not listed defaults to disallowed — opt-in, like every
            other discovery rule in this project.
        md001_lines: Line numbers markdownlint-cli2 flagged under MD001
            for this document, from
            ai_workflows.markdownlint_bridge.load_md001_violations(). This is
            markdownlint's detection, not this function's — if it's
            empty (markdownlint didn't run this pass, or ran clean), no
            skip violations are produced, even if the heading levels
            jump. require_h1 and max_nesting_depth are unaffected either
            way, since no linter rule covers them.

    Returns:
        List of HeadingHierarchyIssue, in document order. Severity is not
        assigned here.
    """
    violations: List[HeadingHierarchyIssue] = []

    require_h1 = hierarchy_rules.get("require_h1", True)
    max_nesting_depth = hierarchy_rules.get("max_nesting_depth", 6)

    if require_h1 and not any(h.level == 1 for h in headings):
        violations.append(
            HeadingHierarchyIssue(
                issue_type="missing_h1",
                heading_level=1,
                expected_level=1,
                heading_text="(missing)",
                line_number=headings[0].line_number if headings else 1,
                reasoning=(
                    "Document has no H1 heading, but hierarchy_rules.require_h1 "
                    "is enabled."
                ),
            )
        )

    for heading in headings:
        if heading.level > max_nesting_depth:
            violations.append(
                HeadingHierarchyIssue(
                    issue_type="max_depth_exceeded",
                    heading_level=heading.level,
                    expected_level=max_nesting_depth,
                    heading_text=heading.text,
                    line_number=heading.line_number,
                    reasoning=(
                        f"H{heading.level} exceeds the configured "
                        f"max_nesting_depth of {max_nesting_depth}."
                    ),
                )
            )

    for index, heading in enumerate(headings):
        if index == 0 or heading.line_number not in md001_lines:
            # index == 0: markdownlint would flag the first real heading
            # against its virtual frontmatter-title H1, not against a
            # previous real heading — that's require_h1's concern above.
            continue

        previous_level = headings[index - 1].level
        allow_key = f"allow_h{previous_level}_skip"
        if hierarchy_rules.get(allow_key, False):
            continue

        violations.append(
            HeadingHierarchyIssue(
                issue_type=f"h{previous_level}_skip",
                heading_level=heading.level,
                expected_level=previous_level + 1,
                heading_text=heading.text,
                line_number=heading.line_number,
                reasoning=(
                    f"H{previous_level} is followed by H{heading.level}; "
                    f"expected H{previous_level + 1} "
                    f"(flagged by markdownlint's MD001 rule)."
                ),
            )
        )

    return violations
