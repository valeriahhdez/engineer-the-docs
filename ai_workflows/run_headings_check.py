"""
Entry point for the headings check workflow.

ARCHITECTURE:
  Load config → Scan docs → Load markdownlint's MD001 results → Parse
    headings → Detect hierarchy violations → Verify with Groq (batched
    per document) → Format output

Mirrors ai_workflows/run_consistency_checker.py's structure and phase numbering
so the two entry points stay easy to compare.

Note on artifacts: ai-workflows.yaml's `output` block (artifact_name,
severity_threshold, ...) is shared across workflows rather than per-workflow.
This entry point reuses `output.severity_threshold` but writes its own
files under a distinct "headings-check-report" name (hardcoded here) so it
doesn't collide with the consistency checker's "consistency-check-report" files.

Note on markdownlint: heading-skip detection (H2 -> H4, for instance) is
no longer computed from scratch here — it comes from markdownlint-cli2's
own MD001 rule, which already runs in CI (see the "Headings Check Workflow"
job in .github/workflows/ci-cd.yml, using .markdownlint-cli2-headings.yaml's
JSON formatter). ai_workflows/markdownlint_bridge.py reads that JSON output;
ai_workflows/headings_check.py only decides whether this project's config
allows a flagged skip, and still runs its own max_nesting_depth check,
since no markdownlint rule covers that. If the JSON file isn't present
(e.g. a local run without the markdownlint step), skip detection simply
doesn't run this pass — logged clearly below rather than silently.

PHASE ROADMAP:
   Phase 1: scan_docs() - reused from ai_workflows/scan.py ✓
   Phase 2: parse_headings_from_markdown() + detect_hierarchy_violations(),
     cross-referenced with ai_workflows/markdownlint_bridge.py's MD001 results ✓
   Phase 3: verify_headings_with_groq() - batched, one call per document ✓
   Phase 4: format_report() - reused from ai_workflows/output.py's registry ✓
"""

import sys
from pathlib import Path
from typing import List

from dotenv import load_dotenv
load_dotenv()  # Load .env file

# Add parent directory to path so we can import workflows module
sys.path.insert(0, str(Path(__file__).parent.parent))

from ai_workflows.config import load_config
from ai_workflows.scan import scan_docs
from ai_workflows.parsing import parse_headings_from_markdown
from ai_workflows.markdownlint_bridge import load_md001_violations
from ai_workflows.headings_check import detect_hierarchy_violations
from ai_workflows.headings_verifier import verify_headings_with_groq
from ai_workflows.output import format_report
from ai_workflows.documents import HeadingIssue, HeadingReport


# ============================================================================
# Format Output
# ============================================================================


def format_output(
    issues: List[HeadingIssue],
    headings_analyzed: int,
    files_count: int,
) -> HeadingReport:
    """
    Format headings check results into structured report.

    Args:
        issues: List of heading issues found
        headings_analyzed: Count of headings evaluated across all files
        files_count: Count of files scanned

    Returns:
        HeadingReport with status, summary, and detailed findings
    """
    status = "pass" if not issues else "fail"
    summary = (
        f"✓ Headings check passed ({headings_analyzed} headings, {files_count} files)"
        if status == "pass"
        else f"✗ Headings check failed: {len(issues)} issue(s) found"
    )

    return HeadingReport(
        status=status,
        issues_found=len(issues),
        issues=issues,
        headings_analyzed=headings_analyzed,
        files_scanned=files_count,
        summary=summary,
    )


# ============================================================================
# Main Entry Point
# ============================================================================


def main():
    """
    Orchestrate the headings check workflow.

    Workflow:
    1. Load ai-workflows.yaml (discover config and hierarchy rules)
    2. Scan documentation files (reuses ai_workflows/scan.py)
    3. Parse headings and detect hierarchy violations, per document
    4. Verify with Groq, ONE batched call per document
    5. Format and write report

    Exit behavior:
    - 0 if the headings check passes
    - 1 if issues are found or an error occurs
    """
    repo_root = Path(__file__).parent.parent
    config_path = repo_root / "ai-workflows.yaml"
    docs_root = repo_root / "docs"

    print(f"[headings-check] Starting headings check")
    print(f"[headings-check] Repo root: {repo_root}")
    print()

    # ========================================================================
    # Step 1: Load configuration (ai-workflows.yaml)
    # ========================================================================
    print("[config] Loading ai-workflows.yaml...")
    try:
        config = load_config(str(config_path))
        print(f"[config] ✓ Loaded ai-workflows.yaml")
    except FileNotFoundError as e:
        print(f"[config] ✗ {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"[config] ✗ Validation error: {e}", file=sys.stderr)
        sys.exit(1)

    headings_config = config["workflows"]["headings_check"]
    sources = headings_config.get("sources", [])
    inner_config = headings_config.get("config", {})
    exclude_markers = inner_config.get("exclude_markers", [])
    hierarchy_rules = inner_config.get("hierarchy_rules", {})
    clarity_threshold = inner_config.get("clarity_threshold", 40)

    print()

    # ========================================================================
    # Step 2: Scan documentation (Phase 1, reused from ai_workflows/scan.py)
    # ========================================================================
    print("[phase-1] Scanning documentation with glob patterns and markers...")
    try:
        documents = scan_docs(
            str(docs_root),
            sources=sources,
            exclude_markers=exclude_markers,
        )
        print(f"[phase-1] ✓ Scanned {len(documents)} file(s)")
    except FileNotFoundError as e:
        print(f"[phase-1] ✗ {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"[phase-1] ✗ {e}", file=sys.stderr)
        sys.exit(1)

    print()

    # ========================================================================
    # Step 2.5: Load markdownlint's MD001 (heading-increment) results
    # ========================================================================
    md001_json_path = repo_root / "markdownlint-md001-results.json"
    md001_by_file = load_md001_violations(str(md001_json_path), docs_prefix="docs/")
    if md001_by_file is None:
        print(
            f"[phase-2] ⚠ {md001_json_path.name} not found — heading-skip "
            "detection will not run this pass (require_h1 and "
            "max_nesting_depth checks are unaffected)."
        )
        md001_by_file = {}
    else:
        total_md001 = sum(len(lines) for lines in md001_by_file.values())
        print(f"[phase-2] ✓ Loaded {total_md001} MD001 flag(s) from markdownlint")

    print()

    # ========================================================================
    # Step 3 & 4: Parse headings, detect violations, verify with Groq
    # (Phase 2 + batched Phase 3, one Groq call per document)
    # ========================================================================
    print("[phase-2] Parsing headings and detecting hierarchy violations...")
    all_issues: List[HeadingIssue] = []
    headings_analyzed = 0

    for doc in documents:
        headings = parse_headings_from_markdown(doc.content)
        headings_analyzed += len(headings)

        md001_lines = md001_by_file.get(doc.file_path, set())
        violations = detect_hierarchy_violations(headings, hierarchy_rules, md001_lines)
        print(
            f"[phase-2]   {doc.file_path}: {len(headings)} heading(s), "
            f"{len(violations)} violation(s)"
        )

        doc_issues = verify_headings_with_groq(
            doc.file_path, headings, violations, clarity_threshold
        )
        all_issues.extend(doc_issues)

    print(f"[phase-2] ✓ Analyzed {headings_analyzed} heading(s) across {len(documents)} file(s)")
    print()

    # ========================================================================
    # Step 5: Format report
    # ========================================================================
    report = format_output(all_issues, headings_analyzed, len(documents))

    output_config = config.get("output", {})
    severity_threshold = output_config.get("severity_threshold", "info")
    artifact_name = "headings-check-report"
    rendered = format_report(
        report, formats=["headings_json", "headings_markdown"], severity_threshold=severity_threshold
    )

    print("[report]")
    print(f"Status: {report.status.upper()}")
    print(f"Summary: {report.summary}")

    print()
    print("[markdown]")
    print(rendered["headings_markdown"])

    print()
    print("[json]")
    print(rendered["headings_json"])

    Path(f"{artifact_name}.md").write_text(rendered["headings_markdown"] + "\n", encoding="utf-8")
    Path(f"{artifact_name}.json").write_text(rendered["headings_json"] + "\n", encoding="utf-8")
    print(f"\n[output] Wrote {artifact_name}.md and {artifact_name}.json")

    # Return appropriate exit code
    sys.exit(0 if report.status == "pass" else 1)


if __name__ == "__main__":
    main()
