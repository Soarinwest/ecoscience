"""Command-line interface: `ecoscience list` and `ecoscience validate-packages`.

Exit codes (docs/decisions/0003-result-statuses.md and its 2026-12-19 addendum):
  0 no blocking findings within the checked scope; for `list`, also a registry with no packages
  1 failed mandatory requirement / invalid package
  2 usage or invocation error: bad arguments, or a --root that does not exist, is not a
    directory or is not a valid path (no checks run, nothing on stdout)
  3 check execution or internal error, including a report, help or version text that could
    not be produced or written (any stdout output is then incomplete)
  4 mandatory requirement unresolved, such as an access failure; for `validate-packages`,
    also a registry with no packages, because nothing was validated

Output never repeats command-line values or exception messages, and repeats manifest
content only as listed in docs/decisions/0002-manifest-format.md. Every write, argparse's
included, is flushed at once and checked. A stream whose write fails is never written to
again, so the exit code survives Python's final flush.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from pathlib import Path

from ecoscience import __version__
from ecoscience.registry import validate_registry
from ecoscience.results import EXIT_ERROR, EXIT_USAGE, Outcome, Report, Requirement, Status, safe_text

DEFAULT_ROOT = "methods"
EXIT_CODES = """exit codes:
  0  no blocking findings (list: also a registry with no packages)
  1  a mandatory requirement failed
  2  invocation error: bad arguments, or --root does not exist, is not a directory
     or is not a valid path
  3  a check or internal operation failed, or the output could not be written
  4  a mandatory requirement is unresolved, for example something could not be read
     (validate-packages: also a registry with no packages, so nothing was validated)
"""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's message can repeat the offending values. Print fixed words instead,
        # naming the argument when argparse names one of ours.
        names = [n for a in self._actions for n in (a.option_strings or [a.metavar]) if n]
        name = next((n for n in names if message.startswith(f"argument {n}")), None)
        problem = f"invalid or missing value for {name}" if name else "missing, unrecognized or ambiguous arguments"
        _write(sys.stderr, self.format_usage() + f"{self.prog}: error: {problem}. The values given are not "
                                                 f"repeated. See '{self.prog} --help'.\n")
        sys.exit(EXIT_USAGE)

    def _print_message(self, message, file=None):
        # argparse ignores a failed write. Only help and version text comes this way (error()
        # writes its own message), so report the failure and exit 3 instead.
        if message and (failure := _write(file, message)) is not None:
            _error(f"the output could not be written to standard output ({type(failure).__name__}). "
                   "Any output is incomplete and must not be used.")
            sys.exit(EXIT_ERROR)


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", help=f"registry root directory, which must exist (default: ./{DEFAULT_ROOT})")
    common.add_argument("--format", choices=("text", "json"), default="text", help="output format (default: text)")
    layout = {"epilog": EXIT_CODES, "formatter_class": argparse.RawDescriptionHelpFormatter}
    parser = _Parser(
        prog="ecoscience",
        description="EcoScience method registry tools. Structural validation only; not a scientific review.",
        **layout,
    )
    parser.add_argument("--version", action="version", version=f"ecoscience {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    sub.add_parser("list", parents=[common], help="list the method packages in a registry root", **layout)
    sub.add_parser("validate-packages", parents=[common], help="validate every method package in a registry root",
                   **layout)
    return parser


def _outcome_lines(report: Report) -> list[str]:
    lines = [f"Outcome: {report.outcome} (exit {report.exit_code})"]
    if report.outcome is Outcome.NO_PACKAGES and report.command == "list":
        lines.append("No method packages were found under the registry root. Nothing was validated.")
    elif report.outcome is Outcome.NO_PACKAGES:
        lines.append("No method packages were found under the registry root, so nothing was validated. "
                     "This is reported as unresolved (exit 4), not as a pass.")
    elif report.outcome is Outcome.NO_BLOCKING_FINDINGS:
        lines.append("No blocking findings within the checked scope. This is not evidence of scientific validity or review.")
    return lines


def _text(lines: list[str]) -> str:
    """Join report lines, escaping control characters that file names or manifests may contain."""
    return "".join(safe_text(line, limit=None) + "\n" for line in lines)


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
    return _text(lines)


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
    return _text(lines)


def _root_problem(path: str) -> str | None:
    """Why `path` cannot be a registry root (an invocation error), or None.

    A path that exists but cannot be inspected is not an invocation error: discovery then
    reports the root as unreadable (INCONCLUSIVE, exit 4).
    """
    try:
        mode = os.stat(path).st_mode
    except (FileNotFoundError, NotADirectoryError):
        return "does not exist"
    except ValueError:
        return "is not a valid path"
    except OSError as exc:
        return "is not a valid path" if getattr(exc, "winerror", None) == 123 else None  # ERROR_INVALID_NAME
    return None if stat.S_ISDIR(mode) else "is not a directory"


def _discard(stream) -> None:
    """After a failed write, point the stream's file descriptor at the null device, so that
    Python's final flush can neither write to the failed stream again nor change the exit
    code (it would otherwise become 120)."""
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(null, stream.fileno())
        finally:
            os.close(null)
    except Exception:  # not backed by a file descriptor: nothing is flushed at exit
        pass


def _write(stream, text: str) -> Exception | None:
    """Write and flush. If that fails, discard the stream, which is never written to again,
    and return the exception."""
    try:
        stream.write(text)
        stream.flush()
    except Exception as exc:
        _discard(stream)
        return exc
    return None


def _error(message: str) -> None:
    _write(sys.stderr, f"ecoscience: error: {message}\n")  # if stderr has failed, the exit code still tells


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:  # --help/--version exit 0 (3 if unwritten, see _Parser), usage errors 2
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE

    root = DEFAULT_ROOT if args.root is None else args.root
    problem = _root_problem(root)
    if problem:  # command-line values are not repeated: they can name private locations
        if args.root is None:
            _error(f"registry root '{DEFAULT_ROOT}' {problem} (it is the default; use --root to choose another)")
        else:
            _error(f"the registry root given with --root {problem}")
        return EXIT_USAGE
    try:
        report = validate_registry(Path(root), args.command)
        if args.format == "json":
            text = json.dumps(report.to_dict(), indent=2, ensure_ascii=True) + "\n"
        else:
            text = (_render_list if args.command == "list" else _render_validation)(report)
    except Exception as exc:
        _error(f"internal error ({type(exc).__name__}); no report was produced. This is a defect in ecoscience.")
        return EXIT_ERROR
    failure = _write(sys.stdout, text)
    if failure is not None:
        _error(f"the report could not be written to standard output ({type(failure).__name__}). "
               "Any output is incomplete and must not be used.")
        return EXIT_ERROR
    return report.exit_code
