"""Command-line interface: `ecoscience list` and `ecoscience validate-packages`.

Exit codes (docs/decisions/0003-result-statuses.md):
  0 no blocking findings within the checked scope (including an empty registry)
  1 failed mandatory requirement / invalid package
  2 usage or invocation error (no checks run, no JSON on stdout)
  3 check execution or internal error
  4 mandatory requirement unresolved
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ecoscience import __version__
from ecoscience.registry import validate_registry
from ecoscience.results import EXIT_ERROR, EXIT_USAGE, Outcome, Report, Requirement, Status, safe_text


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default="methods", help="registry root directory (default: ./methods)")
    common.add_argument("--format", choices=("text", "json"), default="text", help="output format (default: text)")
    parser = argparse.ArgumentParser(
        prog="ecoscience",
        description="EcoScience method registry tools. Structural validation only; not a scientific review.",
    )
    parser.add_argument("--version", action="version", version=f"ecoscience {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    sub.add_parser("list", parents=[common], help="list the method packages in a registry root")
    sub.add_parser("validate-packages", parents=[common], help="validate every method package in a registry root")
    return parser


def _outcome_lines(report: Report) -> list[str]:
    lines = [f"Outcome: {report.outcome} (exit {report.exit_code})"]
    if report.outcome is Outcome.NO_PACKAGES:
        lines.append("No method packages were found under the registry root. Nothing was validated.")
    elif report.outcome is Outcome.NO_BLOCKING_FINDINGS:
        lines.append("No blocking findings within the checked scope. This is not evidence of scientific validity or review.")
    return lines


def _render_validation(report: Report) -> str:
    lines = ["EcoScience package validation (structural checks only; not a scientific review)",
             f"Packages: {len(report.packages)}", ""]
    shown = [r for r in report.results
             if r.status not in (Status.PASS, Status.NOT_APPLICABLE) or r.requires_human_review]
    if not shown:
        lines.append("No findings to show. PASS and NOT_APPLICABLE results are counted below.")
    for r in shown:
        label = "WARNING (advisory FAIL)" if r.status is Status.FAIL and r.requirement is Requirement.ADVISORY else str(r.status)
        subject = r.subject.path + (f" [{r.subject.method_id}]" if r.subject.method_id else "")
        lines.append(f"{label}  {r.check_id}  {subject}")
        lines.append(f"    {r.rationale}")
        lines += [f"    - {e}" for e in r.evidence]
        if r.remediation:
            lines.append(f"    fix: {r.remediation}")
        if r.requires_human_review:
            lines.append("    human review required")
    counts = report.to_dict()["counts"]
    lines += ["", "Results: " + ", ".join(f"{s} {n}" for s, n in counts.items()), *_outcome_lines(report)]
    return "\n".join(lines) + "\n"


def _render_list(report: Report) -> str:
    lines = ["EcoScience method registry (structural listing; not a scientific review)", ""]
    if report.packages:
        rows = [("PATH", "METHOD ID", "VERSION", "REVIEW STATE", "STATUS")]
        for p in report.packages:
            rows.append((p["path"], p["method_id"] or "-", p["method_version"] or "-", p["review_state"] or "-",
                         "blocking findings" if p["has_blocking_findings"] else "no blocking findings"))
        widths = [max(len(row[i]) for row in rows) for i in range(4)]
        lines += ["  ".join(c.ljust(w) for c, w in zip(row, widths)) + "  " + row[4] for row in rows]
        lines.append("")
    for r in report.results:
        if r.subject.kind == "registry" and r.status is not Status.PASS:
            lines.append(f"Registry: {r.status} {r.check_id}")
    lines += _outcome_lines(report)
    if report.exit_code:
        lines.append("Run 'ecoscience validate-packages' for details.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:  # argparse: --help/--version exit 0, usage errors exit 2
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE

    root = Path(args.root)
    if not root.is_dir():
        problem = "is not a directory" if root.exists() else "does not exist"
        print(f"ecoscience: error: registry root '{safe_text(args.root)}' {problem}", file=sys.stderr)
        return EXIT_USAGE
    try:
        report = validate_registry(root, args.command)
    except Exception as exc:
        print(f"ecoscience: internal error ({type(exc).__name__}); no results were produced. "
              "This is a defect in ecoscience.", file=sys.stderr)
        return EXIT_ERROR

    if args.format == "json":
        sys.stdout.write(json.dumps(report.to_dict(), indent=2, ensure_ascii=True) + "\n")
    elif args.command == "list":
        sys.stdout.write(_render_list(report))
    else:
        sys.stdout.write(_render_validation(report))
    return report.exit_code
