"""In-memory audit of remeasurement pairs: forest-inventory.remeasurement-pairing 0.1.0 (DRAFT).

`audit(contract, visits)` takes the analysis contract and the visit CSV as bytes and returns typed results for
the 19 checks of the method specification, with five in-memory ledgers. It reads no data file and writes no
file (it loads only its packaged contract schema), uses synthetic-teaching-protocol 0.1 only, and is not
registered as a method. A completed audit is not scientific review; a retained pair is not a finding that two
visits are comparable.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace

from ecoscience import safe_yaml
from ecoscience.pairing import decide, parse, reconcile
from ecoscience.pairing.decide import Ledgers
from ecoscience.results import EXIT_ERROR, EXIT_OK, Outcome, Requirement, Status, blocking_outcome, cap

METHOD_ID, METHOD_VERSION = parse.METHOD_ID, parse.METHOD_VERSION
CHECK_PREFIX, CHECK_VERSION = "remeasurement-pairing.", "1"
CONTRACT_CHECKS = ("contract-load", "contract-schema", "contract-method", "contract-purpose", "contract-consistency")
DATA_CHECKS = ("row-structure", "row-identity", "row-date", "row-status", "key-unique", "plot-identifier-variants",
               "plot-adjacency", "pair-interval-range", "pair-comparability")
_M, _A = Requirement.MANDATORY, Requirement.ADVISORY
# (name, requirement, run-level prerequisites), in matrix order (spec section 7.1). Fixed in the core.
CHECKS = (
    ("contract-load", _M, ()),
    ("contract-schema", _M, ("contract-load",)),
    ("contract-method", _M, ("contract-schema",)),
    ("contract-purpose", _M, ("contract-method",)),
    ("contract-consistency", _M, ("contract-method",)),
    ("file-readable", _M, CONTRACT_CHECKS),
    ("file-hash", _M, ("file-readable",)),
    ("file-parse", _M, ("file-hash",)),
    ("file-rows-present", _M, ("file-parse",)),
    *((name, _A if name == "pair-interval-range" else _M, ("file-rows-present",)) for name in DATA_CHECKS),
    ("ledger-reconciliation", _M, ("file-rows-present",)),
)
# What each data check computes from: an ERROR leaves its dependants NOT_RUN (unit-level dependencies, section 7).
NEEDS = {
    "row-identity": ("row-structure",), "row-date": ("row-structure",), "row-status": ("row-structure",),
    "key-unique": ("row-identity", "row-date", "row-status"), "plot-identifier-variants": ("row-identity",),
    "plot-adjacency": ("row-identity", "row-date"), "pair-interval-range": ("key-unique", "plot-identifier-variants"),
    "pair-comparability": ("key-unique", "plot-identifier-variants"), "ledger-reconciliation": DATA_CHECKS,
}
SCOPE = {
    "row-structure": "Each data row must have the header's field count.",
    "row-identity": "Each row needs a valid plot_id and namespace.",
    "row-date": "Each row needs a strict, real visit_date.",
    "row-status": "Each visit_status must be measured, not_measured or excluded.",
    "key-unique": "One row per namespace, plot and calendar day; this protocol does not support same-day visits.",
    "plot-identifier-variants": "Plot IDs whose normal forms are equal are flagged for review, never merged.",
    "plot-adjacency": "An undated row in a plot, or an unattributable row in the file, leaves visit order unresolved.",
    "pair-interval-range": "Advisory: elapsed days against the declared range; it never changes pair membership.",
    "pair-comparability": "A pair needs complete evidence and an admissible determination that applies; a PASS is "
                          "not a finding that the visits are comparable.",
}
ORDER = (Status.ERROR, Status.FAIL, Status.INCONCLUSIVE, Status.NOT_RUN, Status.PASS, Status.NOT_APPLICABLE)
HIDDEN = "Not shown: a software defect ended the run (exit 3), so no data figures are given."


@dataclass(frozen=True)
class Check:
    check_id: str
    check_version: str
    requirement: Requirement
    status: Status
    units: dict           # Status -> number of units
    rationale: str
    evidence: tuple = ()  # example references or value-free diagnostics, at most MAX_EVIDENCE
    requires_human_review: bool = False
    details: tuple = ()   # unmet prerequisites after the first


@dataclass(frozen=True)
class Audit:
    checks: tuple
    outcome: Outcome
    exit_code: int
    ledgers: Ledgers | None    # None when the row checks did not run, and at exit 3
    export: tuple | None       # RETAINED edge references for the retained-pairs table: exit 0 only, may be empty
    # The three counts are None ("not computed") whenever ledgers is None: at exit 3 no data figure is given.
    pending_edges: int | None      # V: unresolved edges with an evaluated requirement awaiting review
    review_only_edges: int | None  # edges whose only outstanding issue is a determination awaiting review
    exploratory_edges: int | None  # E: RETAINED edges in a completed exit-1 or exit-4 run
    zero_pairs_reason: str | None = None

    def check(self, name: str) -> Check:
        return next(c for c in self.checks if c.check_id == CHECK_PREFIX + name)


@dataclass
class _State:
    contract: bytes
    visits: bytes
    doc: dict | None = None
    run: decide.Run | None = None
    ledgers: Ledgers | None = None


@dataclass
class _Result:
    status: Status
    rationale: str
    evidence: tuple = ()
    units: dict | None = None  # None: a contract, file or run check, with one unit
    review: bool = False
    details: tuple = ()


def _load(s):
    try:
        s.doc = safe_yaml.load(s.contract)
    except safe_yaml.ManifestError as exc:
        return _Result(Status.FAIL, f"The contract could not be loaded by the restricted YAML loader: {exc}")
    return _Result(Status.PASS, "The contract was loaded by the restricted YAML loader.")


def _schema(s):
    problems = parse.schema_problems(s.doc)
    if problems:
        return _Result(Status.FAIL, f"The contract does not conform to its schema ({len(problems)} problems).",
                       cap(problems))
    return _Result(Status.PASS, "The contract conforms to remeasurement-pairing-contract schema version 1.")


def _method(s):
    if (s.doc["method"]["id"], s.doc["method"]["version"]) != (METHOD_ID, METHOD_VERSION):
        return _Result(Status.FAIL, f"The contract is not for {METHOD_ID} {METHOD_VERSION}.")
    return _Result(Status.PASS, f"The contract is for {METHOD_ID} {METHOD_VERSION}.")


def _purpose(s):
    if s.doc["purpose"] != parse.PURPOSE:
        return _Result(Status.FAIL, f"The only supported purpose is {parse.PURPOSE}; the visit bytes are neither "
                                    "hashed nor parsed for any other.")
    return _Result(Status.PASS, f"The purpose is {parse.PURPOSE}.")


def _consistency(s):
    problems = parse.consistency_problems(s.doc)
    if problems:
        return _Result(Status.FAIL, problems[0], cap(problems))
    return _Result(Status.PASS, "The contract's cross-field rules hold.")


def _readable(s):
    return _Result(Status.PASS, "The visit bytes were supplied in memory; no data file was read.")


def _hash(s):
    expected = s.doc.get("data", {}).get("expected_sha256")
    if expected is None:
        return _Result(Status.NOT_APPLICABLE, "The contract gives no expected SHA-256.")
    if parse.sha256(s.visits) != expected:
        return _Result(Status.FAIL, "The SHA-256 of the visit bytes differs from the contract's expected value.")
    return _Result(Status.PASS, "The SHA-256 of the visit bytes equals the contract's expected value.")


def _parse(s):
    try:
        header, records = parse.read_visits(s.visits, s.doc["inventory"]["namespace_source"] == "column")
    except parse.ParseFailure as failure:
        return _Result(Status.FAIL, failure.problems[0], cap(failure.problems))
    s.run = decide.Run(s.doc, header, records)
    return _Result(Status.PASS, "The visit file was parsed under the teaching-protocol CSV profile.")


def _rows_present(s):
    if not s.run.records:
        return _Result(Status.INCONCLUSIVE, "The file has a header but no data rows, so nothing was audited.")
    return _Result(Status.PASS, "The file has data rows.")


def _data(name):
    def step(s):
        units, review = getattr(decide, name.replace("-", "_"))(s.run)
        counts = Counter(units.values())
        status = next((x for x in ORDER if counts[x]), Status.NOT_APPLICABLE)
        summary = ", ".join(f"{x} {counts[x]}" for x in ORDER if counts[x])
        return _Result(status, f"{SCOPE[name]} Units: {summary}." if units else f"{SCOPE[name]} No units to check.",
                       cap(label for label, x in units.items() if x is status), counts, review)
    return step


def _reconcile(s):
    s.ledgers = decide.assemble(s.run)
    found = reconcile.failures(s.ledgers)
    if found:
        return _Result(Status.ERROR, "The ledgers do not reconcile; this is a software defect.", tuple(found))
    return _Result(Status.PASS, "Identities R1-R11 and the structural checks hold.")


STEPS = {"contract-load": _load, "contract-schema": _schema, "contract-method": _method, "contract-purpose": _purpose,
         "contract-consistency": _consistency, "file-readable": _readable, "file-hash": _hash, "file-parse": _parse,
         "file-rows-present": _rows_present, **{name: _data(name) for name in DATA_CHECKS},
         "ledger-reconciliation": _reconcile}


def audit(contract: bytes, visits: bytes) -> Audit:
    """Run the 19 checks on a contract and a visit file given as bytes."""
    if not isinstance(contract, bytes) or not isinstance(visits, bytes):
        raise TypeError("audit() takes the contract and the visit file as bytes")
    state, results, broken = _State(contract, visits), {}, {}
    for name, requirement, prerequisites in CHECKS:
        unmet = [p for p in prerequisites if results[p].status not in (Status.PASS, Status.NOT_APPLICABLE)]
        roots = [broken[n] for n in NEEDS.get(name, ()) if n in broken]
        empty = {} if name in DATA_CHECKS else None
        if unmet:
            result = _Result(Status.NOT_RUN, f"Not run because prerequisite check {unmet[0]} reported "
                                             f"{results[unmet[0]].status}.", units=empty,
                             details=tuple(f"{p} reported {results[p].status}" for p in unmet[1:]))
        elif roots:
            broken[name] = roots[0]
            result = _Result(Status.NOT_RUN, f"Not run because check {roots[0]} reported ERROR.", units=empty)
        else:
            try:
                result = STEPS[name](state)
                if not (isinstance(result, _Result) and isinstance(result.status, Status) and result.rationale
                        and all(isinstance(x, Status) for x in result.units or ())):
                    raise TypeError("invalid check result")  # never read as NOT_APPLICABLE or PASS (section 7)
            except Exception as exc:  # fixed text and the class name only: a message can quote data
                result = _Result(Status.ERROR, f"The check raised {type(exc).__name__} or returned an invalid result; "
                                               "this is a software defect. Its message is not shown because it can "
                                               "quote data.", (f"{type(exc).__name__} (message not shown)",),
                                 units=empty)
            if result.status is Status.ERROR:
                broken[name] = name
        units = {result.status: 1} if result.units is None else dict(result.units)
        results[name] = Check(CHECK_PREFIX + name, CHECK_VERSION, requirement, result.status, units,
                              result.rationale, result.evidence, result.review, result.details)
    checks = tuple(results[name] for name, _, _ in CHECKS)
    outcome, exit_code = blocking_outcome(checks) or (Outcome.NO_BLOCKING_FINDINGS, EXIT_OK)
    if exit_code == EXIT_ERROR:  # the shortened result: no unit counts, references, review flags or data figures
        return Audit(tuple(_shortened(c) for c in checks), outcome, exit_code, None, None, None, None, None)
    ledgers = state.ledgers
    if ledgers is None:  # stopped before the row checks: nothing about the data was computed
        return Audit(checks, outcome, exit_code, None, None, None, None, None)
    if exit_code != EXIT_OK:
        ledgers = replace(ledgers, edges=tuple(replace(e, exploratory=e.decision == "RETAINED") for e in ledgers.edges),
                          visits=tuple(replace(v, exploratory=v.participation == "RETAINED_PARTICIPANT")
                                       for v in ledgers.visits))
    return Audit(checks, outcome, exit_code, ledgers, ledgers.prepared if exit_code == EXIT_OK else None,
                 sum(bool(e.pending) for e in ledgers.edges), sum(e.review_only for e in ledgers.edges),
                 sum(e.exploratory for e in ledgers.edges), _zero_pairs(ledgers) if exit_code == EXIT_OK else None)


def _zero_pairs(ledgers) -> str | None:
    if ledgers.prepared:
        return None
    if not ledgers.edges:
        return "No candidate edges: no plot has two non-missed positions. This shows an absence of usable " \
               "pairs, not an absence of change."
    counts = Counter(e.decision for e in ledgers.edges)
    return "No retained pairs: every candidate edge is excluded (" + ", ".join(
        f"{d} {counts[d]}" for d in decide.DECISIONS.values() if counts[d]) + \
        "). This shows an absence of usable pairs, not an absence of change."


def _shortened(c: Check) -> Check:
    keep = c.status is Status.ERROR or c.rationale.startswith("Not run because")
    return replace(c, units={}, evidence=c.evidence if c.status is Status.ERROR else (), requires_human_review=False,
                   rationale=c.rationale if keep else HIDDEN)
