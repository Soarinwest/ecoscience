"""Command line for the multidisciplinary forest review pilot (ECO-AG-001).

Run it with the project interpreter, for example from the repository root:

    .\\.venv\\Scripts\\python.exe pilots\\forest-review\\review.py demo --out pilots\\forest-review\\runs\\demo

Exit codes are EcoScience's (ADR 0003): 0 done, 1 a submitted response or input was rejected,
2 usage problem, 3 internal error or a check that could not run, 4 the review is unresolved or incomplete.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # a pilot script, not an installed package

from ecoscience.results import EXIT_ERROR, EXIT_FAIL, EXIT_OK, EXIT_USAGE, safe_text  # noqa: E402
from forest_review import HOME, pipeline, responses, synthesis  # noqa: E402

DEMO_CASE = HOME / "cases" / "seedling-network.yaml"
DEMO_DOUBLES = HOME / "doubles" / "seedling-network.yaml"


def _print_collected(entries) -> int:
    for e in entries:
        print(f"{e['submitted_as']}: {e['status']} (claimed reviewer {e['reviewer_id']}, {e['round']}; kept as {e['file']})")
        print("".join(f"  {e['status']}: {r}\n" for r in e["reasons"] + e["resolution"])
              + "".join(f"  warning: {w}\n" for w in e["warnings"]), end="")
    return EXIT_FAIL if any(e["status"] != "accepted" for e in entries) else EXIT_OK


def cmd_prepare(a) -> int:
    m = pipeline.prepare(a.case, a.out, a.mode)
    print(f"Prepared {m['case_id']} {m['case_version']} in mode {m['mode']} at {a.out}")
    for reviewer, p in m["packets"].items():
        print(f"  {reviewer}: claims {', '.join(p['assigned_claims']) or 'none'}; instructions {Path(a.out) / p['prompt']}")
    print(f"Routing, with reasons for each reviewer selected or not: {Path(a.out) / 'routing.md'}")
    return EXIT_OK


def cmd_route(a) -> int:
    case, _ = pipeline.load_case(a.case)
    profiles = pipeline.load_profiles()
    print(pipeline.render_routing(case, pipeline.route(case, profiles), profiles), end="")
    return EXIT_OK


def cmd_show(a) -> int:
    run = pipeline.Run.load(a.run)
    if a.reviewer is None:
        print((run.path / "routing.md").read_text(encoding="utf-8"))
        print("Packets:")
        for reviewer, p in run.manifest["packets"].items():
            print(f"  {reviewer} ({p['profile_id']} {p['profile_version']}): {run.path / p['prompt']}")
        for reviewer, r in (run.followup or {}).get("requests", {}).items():
            print(f"  {reviewer}, follow-up on {', '.join(r['claims'])}: {run.path / r['prompt']}")
        return EXIT_OK
    folder = "followup" if a.round == "follow-up" else "packets"
    path = run.path / folder / a.reviewer / "prompt.md"
    if a.reviewer not in run.manifest["packets"] or not path.is_file():
        raise pipeline.InputError(f"no {a.round} instructions for reviewer {safe_text(a.reviewer, 40)} in this run", EXIT_USAGE)
    print(path.read_text(encoding="utf-8"), end="")
    return EXIT_OK


def cmd_collect(a) -> int:
    return _print_collected(responses.collect(a.run, a.files))


def cmd_followup(a) -> int:
    m = synthesis.followup(a.run)
    if m["missing_first_pass"]:
        print(f"No first-pass response from: {', '.join(m['missing_first_pass'])}")
    if not m["requests"]:
        print("No follow-up needed: no documented assessments differ and no records disagree. Nothing was written.")
        return EXIT_OK
    for reviewer, r in m["requests"].items():
        print(f"{reviewer}: re-examine {', '.join(r['claims'])}; instructions {Path(a.run) / r['prompt']}")
    return EXIT_OK


def cmd_report(a) -> int:
    report, code = synthesis.write_report(a.run)
    if report["demonstration"]:
        print(report["demonstration"])
    print("Supported within scope: " + (", ".join(s["claim_id"] for s in report["supports"]) or "none"))
    print("Unresolved or not supported: " + (", ".join(f"{u['claim_id']} ({u['state']})" for u in report["unresolved"]) or "none"))
    print("Missing first-pass responses: " + (", ".join(report["reviewers"]["missing"]) or "none"))
    print(f"Report: {Path(a.run) / 'report.md'} and {Path(a.run) / 'report.json'}")
    return code


def cmd_score(a) -> int:
    run = pipeline.Run.load(a.run)
    path = run.path / "report.json"
    if not path.is_file():
        raise pipeline.InputError("no report.json in this run; run the report command first", EXIT_USAGE)
    report = json.loads(path.read_text(encoding="utf-8"))
    answers = pipeline.parse_yaml(pipeline.read_bytes(a.answers), Path(a.answers).name)
    print(synthesis.render_score(synthesis.score(report, answers)), end="")
    return EXIT_OK


def _double_files(doubles: dict, round_: str, run: pipeline.Run, issued: dict, folder: Path) -> list:
    """Write the scripted responses for one round as response files. Reviewers without a packet are skipped."""
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for i, s in enumerate(doubles["submissions"], 1):
        if s["round"] != round_ or s["reviewer"] not in issued:
            continue
        first = run.manifest["packets"][s["reviewer"]]
        doc = {"format": "forest-review-response/1", "case_id": run.manifest["case_id"],
               "case_version": run.manifest["case_version"], "packet_id": issued[s["reviewer"]]["packet_id"],
               "round": round_, "reviewer_id": s["reviewer"], "profile_id": first["profile_id"],
               "profile_version": first["profile_version"], "origin": doubles["origin"],
               "tools_executed": s.get("tools_executed", []), "recommended_checks": s.get("recommended_checks", []),
               "findings": [{"calculation": None, "method_reference": None, "missing_evidence": [],
                             "suggested_action": "", **f} for f in s["findings"]]}
        path = folder / f"{i:02d}-{s['reviewer']}.json"
        pipeline.write_json(path, doc)
        files.append(path)
    return files


def cmd_demo(a) -> int:
    """Prepare all three modes and complete the specialist run with labeled test doubles. No live reviewer."""
    out = pipeline.fresh_directory(a.out)
    for mode in pipeline.MODES:
        pipeline.prepare(DEMO_CASE, out / mode, mode)
    # The test doubles are read only after every packet has been written.
    doubles = pipeline.parse_yaml(pipeline.read_bytes(DEMO_DOUBLES), DEMO_DOUBLES.name)
    print(doubles["label"])
    run_path = out / "specialists"
    run = pipeline.Run.load(run_path)
    inbox = out / "test-double-responses"
    print("First pass:")
    _print_collected(responses.collect(run_path, _double_files(doubles, "first-pass", run, run.manifest["packets"],
                                                                 inbox / "first-pass")))
    requests = synthesis.followup(run_path)["requests"]
    print("Follow-up requested from: " + (", ".join(requests) or "nobody"))
    run = pipeline.Run.load(run_path)
    _print_collected(responses.collect(run_path, _double_files(doubles, "follow-up", run, requests, inbox / "follow-up")))
    report, code = synthesis.write_report(run_path)
    print(f"Report (exit status {code} means {'unresolved items remain' if code == 4 else 'see the report'}): "
          f"{run_path / 'report.md'}")
    print(f"Specialist packets: {run_path / 'packets'}")
    print(f"Generalist packet: {out / 'generalist' / 'packets' / 'generalist' / 'prompt.md'}")
    print(f"Generalist-with-checklists packet: {out / 'generalist-checklists' / 'packets' / 'generalist' / 'prompt.md'}")
    print("The generalist runs are prepared but not completed: no test double stands in for a generalist.")
    print(synthesis.TEST_DOUBLE_LABEL)
    return EXIT_OK


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="review.py", description="Multidisciplinary forest review pilot (ECO-AG-001).")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="validate a case and write reviewer packets into a fresh directory")
    p.add_argument("case")
    p.add_argument("--out", required=True)
    p.add_argument("--mode", choices=pipeline.MODES, default="specialists")
    p.set_defaults(func=cmd_prepare)
    p = sub.add_parser("route", help="show which reviewers a case would get, and why")
    p.add_argument("case")
    p.set_defaults(func=cmd_route)
    p = sub.add_parser("show", help="list a run's reviewers, or print one reviewer's instructions")
    p.add_argument("run")
    p.add_argument("reviewer", nargs="?")
    p.add_argument("--round", choices=("first-pass", "follow-up"), default="first-pass")
    p.set_defaults(func=cmd_show)
    p = sub.add_parser("collect", help="validate and keep returned response files")
    p.add_argument("run")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_collect)
    p = sub.add_parser("followup", help="issue the single follow-up round, if any claim needs clarification")
    p.add_argument("run")
    p.set_defaults(func=cmd_followup)
    p = sub.add_parser("report", help="reconcile findings and write report.md and report.json")
    p.add_argument("run")
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("demo", help="offline demonstration with labeled test doubles, into a fresh directory")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_demo)
    p = sub.add_parser("score", help="evaluation only: compare a report with an answer key")
    p.add_argument("run")
    p.add_argument("answers")
    p.set_defaults(func=cmd_score)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE
    try:
        return args.func(args)
    except pipeline.InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code
    except Exception as exc:  # report the class only: messages can carry file content
        print(f"internal error ({type(exc).__name__})", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    sys.exit(main())
