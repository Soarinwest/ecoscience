"""Synthetic benchmark tests for the in-memory remeasurement pair audit (ECO-P2-001).

Every expected value below was derived by hand from the method's rules and calendar
arithmetic, never by running the audit. Plots, codes and dates are synthetic. A passing
test shows that the code follows the stated v0.1 rules; it is not scientific review.
"""

import csv
import hashlib
import io
import json
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from ecoscience import pairing
from ecoscience.pairing import audit, decide, reconcile

REPO = Path(__file__).resolve().parent.parent
NS = "SYN-INV-1"
SYN = "synthetic example; no human determination"
A, B, C, D = "2019-03-01", "2020-03-01", "2021-03-01", "2022-03-01"
E1 = ("SYN-D1", "STP-0.1", "SYN-L1")
E2 = ("SYN-D1", "STP-0.2", "SYN-L1")
HEADER = "plot_id,visit_date,visit_status,design_version,protocol_version,plot_layout"
COLUMN_HEADER = HEADER + ",inventory_id"
NAMES = [name for name, _, _ in pairing.CHECKS]


# --- input builders ----------------------------------------------------------

def ev(codes):
    return dict(zip(("design_version", "protocol_version", "plot_layout"), codes))


def comp(frm=E1, to=E1, determination="compatible", *, pending=False, measurements=("SYN-M1",),
         namespaces=(NS,), plots="all", period="all"):
    """A comparability determination: a synthetic assumption unless pending (awaiting review)."""
    d = {"from": ev(frm), "to": ev(to), "determination": determination,
         "applies_to": {"measurements": list(measurements), "namespaces": list(namespaces),
                        "plots": plots if isinstance(plots, str) else list(plots), "period": period},
         "rationale": "Synthetic test determination.", "recorded_by": SYN, "review": {"status": "not-reviewed"}}
    if not pending:
        d["synthetic_assumption"] = True
    return d


def ident(plot_ids, determination="distinct", *, pending=False, namespace=NS):
    d = {"namespace": namespace, "plot_ids": list(plot_ids), "determination": determination,
         "rationale": "Synthetic test determination.", "recorded_by": SYN, "review": {"status": "not-reviewed"}}
    if not pending:
        d["synthetic_assumption"] = True
    return d


def contract(dets=None, idets=(), *, policy="break", namespaces=None, interval=None, purpose="pair-audit",
             sha=None, **top):
    """Contract bytes. JSON is valid input for the restricted YAML loader (flow style)."""
    c = {"schema_version": 1,
         "method": {"id": "forest-inventory.remeasurement-pairing", "version": "0.1.0"},
         "purpose": purpose,
         "measurement": "SYN-M1",
         "protocol": {"id": "synthetic-teaching-protocol", "version": "0.1", "synthetic": True},
         "inventory": ({"namespace_source": "declared", "namespace": NS} if namespaces is None
                       else {"namespace_source": "column", "namespaces": list(namespaces)}),
         "pairing_policy": {"rule": "consecutive-observed-visits", "same_day_visits": "unsupported",
                            "documented_missed_occasions": policy},
         "comparability": {"determinations": [comp()] if dets is None else list(dets)}}
    if idets:
        c["identity_determinations"] = list(idets)
    if interval:
        lo, hi, lo_inc, hi_inc = interval
        c["interval_range"] = {"unit": "days", "min": lo, "max": hi, "min_inclusive": lo_inc,
                               "max_inclusive": hi_inc, "purpose": "Synthetic teaching range.", "consequence": "warn"}
    if sha:
        c["data"] = {"expected_sha256": sha}
    c.update(top)
    return json.dumps(c).encode()


COLUMN = dict(namespaces=("INV-A", "INV-B"), dets=[comp(namespaces=("INV-A", "INV-B"))])


def pref(plot, ns=NS):
    """A plot reference by the spec's formula (section 7.3), computed here rather than by the code under test."""
    return "P-" + hashlib.sha256(f"{ns}\u001f{plot}".encode()).hexdigest()[:16]


def row(plot, day, status="measured", codes=E1, ns=None):
    return ",".join([plot, day, status, *codes] + ([ns] if ns else []))


def csv_(*rows, header=HEADER):
    return "".join(f"{line}\n" for line in (header, *rows)).encode()


B01_ROWS = (row("S1", A), row("S1", B), row("S1", C))
B02_ROWS = (row("S1", A), row("S1", B), row("S1", C, codes=E2))
B10_ROWS = (row("S1", A), row("S1", ""), row("S1", C), row("S2", A), row("S2", B))
B12_ROWS = (row("0012", A), row("0012", C), row("12", B))
B13_ROWS = (row("7", A, ns="INV-A"), row("7", C, ns="INV-A"), row("7", B, ns="INV-B"), row("7", D, ns="INV-B"))
B15_ROWS = (row("S1", A), row("S1", B, codes=E2))
B20_ROWS = (row("S1", A), row("S1", B), row("S2", A), row("S2", B, codes=E2))


# --- expectation helpers -----------------------------------------------------

def expect(**changes):
    """All 19 statuses: PASS, except file-hash and pair-interval-range NOT_APPLICABLE (no hash, no range)."""
    statuses = dict.fromkeys(NAMES, "PASS")
    statuses["file-hash"] = statuses["pair-interval-range"] = "NOT_APPLICABLE"
    statuses.update({k.replace("_", "-"): v for k, v in changes.items()})
    return statuses


def halted(name, status, **changes):
    """Checks before `name` PASS (file-hash NOT_APPLICABLE), `name` has `status`, every later one NOT_RUN."""
    i = NAMES.index(name)
    statuses = {**dict.fromkeys(NAMES[:i], "PASS"), name: status, **dict.fromkeys(NAMES[i + 1:], "NOT_RUN")}
    if statuses["file-hash"] == "PASS":
        statuses["file-hash"] = "NOT_APPLICABLE"
    statuses.update({k.replace("_", "-"): v for k, v in changes.items()})
    return statuses


def edge(plot, n, earlier, later, days, decision, *flags, missed=0, ns=NS):
    """An expected candidate edge. The brief separates "no recorded intermediate occasion" from "history made
    uncertain by an undated or unattributable record": in a plot whose adjacency is unresolved every edge is
    history-uncertain; otherwise an edge with no MISSED position between its endpoints is history-not-recorded."""
    uncertain = decision == "UNRESOLVED_ADJACENCY" or "history-uncertain" in flags
    flags = set(flags) | ({"history-uncertain"} if uncertain else {"history-not-recorded"} if missed == 0 else set())
    return (ns, plot, n, earlier, later, days, missed, decision, tuple(sorted(flags)))


def statuses(a):
    return {c.check_id.removeprefix("remeasurement-pairing."): str(c.status) for c in a.checks}


def units(a, name):
    return {str(k): v for k, v in a.check(name).units.items() if v}


def observed_edges(a):
    return sorted((e.namespace, e.plot_id, e.ordinal, e.earlier, e.later, e.days, e.missed, e.decision,
                   tuple(sorted(e.flags))) for e in a.ledgers.edges)


def participation(a):
    return dict(Counter(v.participation for v in a.ledgers.visits if v.position == "ENDPOINT"))


def assert_case(a, exp):
    assert a.exit_code == exp["exit"]
    assert statuses(a) == exp["checks"]
    for name, counts in exp.get("units", {}).items():
        assert units(a, name) == counts, name
    if "disp" not in exp:  # stopped before the row checks: no data examined, no ledgers, nothing counted
        assert a.ledgers is None and a.export is None
        assert a.pending_edges is None and a.review_only_edges is None and a.exploratory_edges is None
        return
    ledgers = a.ledgers
    assert Counter(r.disposition for r in ledgers.rows) == Counter(exp["disp"])
    assert [r.number for r in ledgers.rows] == list(range(1, len(ledgers.rows) + 1))  # each row exactly once
    if "visits" in exp:  # hand-derived visit keys: (plot, date, position type, source rows)
        assert sorted((v.plot_id, v.date, v.position, v.rows) for v in ledgers.visits) == sorted(exp["visits"])
    assert observed_edges(a) == sorted(exp.get("edges", []))
    assert participation(a) == exp.get("part", {})
    assert a.pending_edges == exp.get("V", 0)
    assert a.review_only_edges == exp.get("review_only", 0)
    assert a.exploratory_edges == exp.get("E", 0)
    retained = tuple(e.ref for e in ledgers.edges if e.decision == "RETAINED")
    assert ledgers.prepared == retained
    assert a.export == (retained if a.exit_code == 0 else None)
    assert all(e.exploratory == (e.decision == "RETAINED" and a.exit_code != 0) for e in ledgers.edges)
    assert all(v.exploratory == (v.participation == "RETAINED_PARTICIPANT" and a.exit_code != 0)  # CP-14
               for v in ledgers.visits)


PARSE_FAIL = dict(exit=1, checks=halted("file-parse", "FAIL"))

# Hand-derived benchmark expectations. Base: declared namespace SYN-INV-1, policy break, no range, no
# expected hash, measurement SYN-M1, comparability 1 = E1 -> E1 compatible as a synthetic assumption.
CASES = {
    "B01": (contract(), csv_(*B01_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
        units={"row-structure": {"PASS": 3}, "row-date": {"PASS": 3}, "key-unique": {"PASS": 3},
               "plot-identifier-variants": {"PASS": 1}, "plot-adjacency": {"PASS": 1},
               "pair-interval-range": {"NOT_APPLICABLE": 2}, "pair-comparability": {"PASS": 2}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 3})),
    "B02": (contract(), csv_(*B02_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-comparability": {"INCONCLUSIVE": 1, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY")],
        part={"RETAINED_PARTICIPANT": 2, "UNRESOLVED_PARTICIPANT": 1}, E=1)),
    "B03": (contract(), csv_(row("S1", A), row("S1", B, "excluded"), row("S1", C)), dict(
        exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 2, "EXCLUDED_BY_STATUS": 1},
        units={"pair-comparability": {"NOT_APPLICABLE": 2}},
        edges=[edge("S1", 1, A, B, 366, "EXCLUDED_ENDPOINT"), edge("S1", 2, B, C, 365, "EXCLUDED_ENDPOINT")],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", B, "EXCLUDED", (2,)), ("S1", C, "ENDPOINT", (3,))],
        part={"EXCLUDED_PARTICIPANT": 2})),
    "B04-break": (contract(), csv_(row("S1", "2015-06-01"), row("S1", "2020-06-01"), row("S2", "2015-06-01"),
                                   row("S2", "2017-06-01", "not_measured"), row("S2", "2020-06-01")), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 4, "MISSED_OCCASION": 1},
        units={"pair-comparability": {"PASS": 1, "NOT_APPLICABLE": 1}},
        edges=[edge("S1", 1, "2015-06-01", "2020-06-01", 1827, "RETAINED"),
               edge("S2", 1, "2015-06-01", "2020-06-01", 1827, "EXCLUDED_MISSED_OCCASION", missed=1)],
        visits=[("S1", "2015-06-01", "ENDPOINT", (1,)), ("S1", "2020-06-01", "ENDPOINT", (2,)),
                ("S2", "2015-06-01", "ENDPOINT", (3,)), ("S2", "2017-06-01", "MISSED", (4,)),
                ("S2", "2020-06-01", "ENDPOINT", (5,))],
        part={"RETAINED_PARTICIPANT": 2, "EXCLUDED_PARTICIPANT": 2})),
    "B04-bridge": (contract(policy="bridge-and-flag"),
                   csv_(row("S1", "2015-06-01"), row("S1", "2020-06-01"), row("S2", "2015-06-01"),
                        row("S2", "2017-06-01", "not_measured"), row("S2", "2020-06-01")), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 4, "MISSED_OCCASION": 1},
        units={"pair-comparability": {"PASS": 2}},
        edges=[edge("S1", 1, "2015-06-01", "2020-06-01", 1827, "RETAINED"),
               edge("S2", 1, "2015-06-01", "2020-06-01", 1827, "RETAINED", "bridged-missed-occasion", missed=1)],
        part={"RETAINED_PARTICIPANT": 4})),
    "B05": (contract(), csv_(row("S1", A)), dict(
        exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"), disp={"ACCEPTED_VISIT": 1},
        part={"NO_EDGE": 1})),
    "B06": (contract(), csv_(row("S1", A), row("S1", A), row("S1", B)), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="NOT_RUN"),
        disp={"DUPLICATE_EXACT": 2, "ACCEPTED_VISIT": 1},
        units={"key-unique": {"FAIL": 1, "PASS": 1}, "pair-comparability": {"NOT_RUN": 1}},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT")],
        visits=[("S1", A, "BLOCKED", (1, 2)), ("S1", B, "ENDPOINT", (3,))], part={"BLOCKED_PARTICIPANT": 1})),
    "B07": (contract(), csv_(row("S1", A), row("S1", A, codes=("SYN-D2", "STP-0.1", "SYN-L1")), row("S1", B)), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="NOT_RUN"),
        disp={"KEY_CONFLICT": 2, "ACCEPTED_VISIT": 1},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT")],
        visits=[("S1", A, "BLOCKED", (1, 2)), ("S1", B, "ENDPOINT", (3,))], part={"BLOCKED_PARTICIPANT": 1})),
    "B08": (contract(), csv_(row("S1", A), row("S1", "2025-02-29"), row("S1", C)), dict(
        exit=1, checks=expect(row_date="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 2, "DATE_INVALID": 1},
        units={"row-date": {"FAIL": 1, "PASS": 2}, "key-unique": {"PASS": 2}, "plot-adjacency": {"INCONCLUSIVE": 1},
               "pair-comparability": {"PASS": 1}},
        edges=[edge("S1", 1, A, C, 731, "UNRESOLVED_ADJACENCY")], part={"UNRESOLVED_PARTICIPANT": 2})),
    "B09": (contract(), csv_(row("S1", A), row("S1", C), row("S2", A), row("S2", C), row("", B)), dict(
        exit=1, checks=expect(row_identity="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 4, "IDENTITY_INVALID": 1},
        units={"row-identity": {"FAIL": 1, "PASS": 4}, "row-date": {"PASS": 5}, "plot-adjacency": {"INCONCLUSIVE": 2},
               "pair-comparability": {"PASS": 2}},
        edges=[edge("S1", 1, A, C, 731, "UNRESOLVED_ADJACENCY"), edge("S2", 1, A, C, 731, "UNRESOLVED_ADJACENCY")],
        part={"UNRESOLVED_PARTICIPANT": 4})),
    "B10": (contract(), csv_(*B10_ROWS), dict(
        exit=1, checks=expect(row_date="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 4, "DATE_MISSING": 1},
        units={"row-date": {"FAIL": 1, "PASS": 4}, "plot-adjacency": {"INCONCLUSIVE": 1, "PASS": 1}},
        edges=[edge("S1", 1, A, C, 731, "UNRESOLVED_ADJACENCY"), edge("S2", 1, A, B, 366, "RETAINED")],
        part={"UNRESOLVED_PARTICIPANT": 2, "RETAINED_PARTICIPANT": 2}, E=1)),
    "B11": (contract(), csv_(), dict(exit=4, checks=halted("file-rows-present", "INCONCLUSIVE"))),
    "B12a": (contract(), csv_(*B12_ROWS), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"plot-identifier-variants": {"INCONCLUSIVE": 1}, "plot-adjacency": {"PASS": 2},
               "pair-comparability": {"PASS": 1}},
        edges=[edge("0012", 1, A, C, 731, "UNRESOLVED_IDENTITY")],
        part={"UNRESOLVED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "B12b": (contract(idets=[ident(["0012", "12"])]), csv_(*B12_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("0012", 1, A, C, 731, "RETAINED")], part={"RETAINED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "B12b-pending": (contract(idets=[ident(["0012", "12"], pending=True)]), csv_(*B12_ROWS), dict(  # = NB22
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-comparability": {"PASS": 1}},
        edges=[edge("0012", 1, A, C, 731, "UNRESOLVED_IDENTITY")],
        part={"UNRESOLVED_PARTICIPANT": 2, "NO_EDGE": 1}, review_only=1, V=1)),
    "B12c": (contract(idets=[ident(["0012", "12"], "same-plot")]), csv_(*B12_ROWS), dict(
        exit=1, checks=expect(plot_identifier_variants="FAIL", pair_comparability="NOT_RUN"),
        disp={"ACCEPTED_VISIT": 3},
        edges=[edge("0012", 1, A, C, 731, "BLOCKED_IDENTITY")], part={"BLOCKED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "B12c-pending": (contract(idets=[ident(["0012", "12"], "same-plot", pending=True)]), csv_(*B12_ROWS), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("0012", 1, A, C, 731, "UNRESOLVED_IDENTITY")],
        part={"UNRESOLVED_PARTICIPANT": 2, "NO_EDGE": 1}, V=1)),
    "B12d": (contract(idets=[ident(["0012", "12", "012"])]), csv_(*B12_ROWS), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("0012", 1, A, C, 731, "UNRESOLVED_IDENTITY")],
        part={"UNRESOLVED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "B13a": (contract(**COLUMN), csv_(*B13_ROWS, header=COLUMN_HEADER), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 4},
        units={"plot-identifier-variants": {"PASS": 2}, "plot-adjacency": {"PASS": 2}},
        edges=[edge("7", 1, A, C, 731, "RETAINED", ns="INV-A"), edge("7", 1, B, D, 730, "RETAINED", ns="INV-B")],
        part={"RETAINED_PARTICIPANT": 4})),
    "B13b": (contract(idets=[ident(["A7", "B12"], "same-plot", namespace="INV-A")], **COLUMN),
             csv_(row("A7", A, ns="INV-A"), row("A7", C, ns="INV-A"), row("B12", B, ns="INV-B"),
                  header=COLUMN_HEADER), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("A7", 1, A, C, 731, "RETAINED", ns="INV-A")], part={"RETAINED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "B14": (contract(), csv_(row("S1", A), row("S1", B, codes=("", "STP-0.1", "SYN-L1"))), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")], part={"UNRESOLVED_PARTICIPANT": 2})),
    "B15": (contract(), csv_(*B15_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")], part={"UNRESOLVED_PARTICIPANT": 2})),
    "B16": (contract([comp(), comp(E1, E2)]), csv_(*B15_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "RETAINED")], part={"RETAINED_PARTICIPANT": 2})),
    "B16-pending": (contract([comp(), comp(E1, E2, pending=True)]), csv_(*B15_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")], part={"UNRESOLVED_PARTICIPANT": 2},
        review_only=1, V=1)),
    "B17": (contract([comp(), comp(E1, E2, "incompatible")]), csv_(*B15_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "EXCLUDED_INCOMPATIBLE")], part={"EXCLUDED_PARTICIPANT": 2})),
    "B17-pending": (contract([comp(), comp(E1, E2, "incompatible", pending=True)]), csv_(*B15_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")], part={"UNRESOLVED_PARTICIPANT": 2},
        review_only=1, V=1)),
    "B18a-warn": (contract(interval=(300, 400, True, True)), csv_(row("S1", A), row("S1", C)), dict(
        exit=0, checks=expect(pair_interval_range="FAIL"), disp={"ACCEPTED_VISIT": 2},
        units={"pair-interval-range": {"FAIL": 1}},
        edges=[edge("S1", 1, A, C, 731, "RETAINED", "out-of-range")], part={"RETAINED_PARTICIPANT": 2})),
    "B18a-exclude": (contract(interval_range={"unit": "days", "min": 300, "max": 400, "min_inclusive": True,
                                              "max_inclusive": True, "purpose": "Synthetic teaching range.",
                                              "consequence": "exclude"}),
                     csv_(row("S1", A), row("S1", C)), dict(exit=1, checks=halted("contract-schema", "FAIL"))),
    "B18b": (contract(interval=(365, 366, False, True)), csv_(*B01_ROWS), dict(
        exit=0, checks=expect(pair_interval_range="FAIL"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-interval-range": {"FAIL": 1, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED", "out-of-range")],
        part={"RETAINED_PARTICIPANT": 3})),
    "B19-i": (contract(), csv_(*reversed(B01_ROWS)), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 3})),
    "B19-ii": (contract(), csv_(*(f"S1,{d},SYN-D1,STP-0.1,SYN-L1,measured" for d in (A, B, C)),
                                header="plot_id,visit_date,design_version,protocol_version,plot_layout,visit_status"),
               dict(exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
                    edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED")],
                    part={"RETAINED_PARTICIPANT": 3})),
    "B19-iii": (contract(), csv_(row("S1", A), row("S2", "2018-06-15"), row("S2", "2023-06-15"), row("S1", B),
                                 row("S1", C)), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 5},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED"),
               edge("S2", 1, "2018-06-15", "2023-06-15", 1826, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 5})),
    "B20": (contract(), csv_(row("S1", A), row("S1", A), row("S1", B), row("S2", A), row("S2", B, codes=E2)), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="INCONCLUSIVE"),
        disp={"DUPLICATE_EXACT": 2, "ACCEPTED_VISIT": 3},
        units={"key-unique": {"FAIL": 1, "PASS": 3}, "pair-comparability": {"INCONCLUSIVE": 1, "NOT_RUN": 1}},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT"), edge("S2", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")],
        part={"BLOCKED_PARTICIPANT": 1, "UNRESOLVED_PARTICIPANT": 2})),
    "B20-dup-removed": (contract(), csv_(*B20_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 4},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S2", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")],
        part={"RETAINED_PARTICIPANT": 2, "UNRESOLVED_PARTICIPANT": 2}, E=1)),
    "B20-dup-removed-syn": (contract([comp(), comp(E1, E2)]), csv_(*B20_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 4},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S2", 1, A, B, 366, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 4})),
    "B20-dup-removed-pending": (contract([comp(), comp(E1, E2, pending=True)]), csv_(*B20_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 4},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S2", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")],
        part={"RETAINED_PARTICIPANT": 2, "UNRESOLVED_PARTICIPANT": 2}, review_only=1, V=1, E=1)),
    "B21": (contract(purpose="change-estimation"), csv_(row("S1", A), row("S1", B, "excluded"), row("S1", C)),
            dict(exit=1, checks=halted("contract-purpose", "FAIL", contract_consistency="PASS"))),
    "B22": (contract(), csv_(*(row(f"P{i}", d) for i, pair in enumerate(
        [("2019-02-28", "2019-03-01"), ("2020-02-28", "2020-03-01"), (A, B), (B, C),
         ("2024-02-29", "2025-02-28"), ("2024-02-29", "2025-03-01")], 1) for d in pair)), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 12},
        edges=[edge("P1", 1, "2019-02-28", "2019-03-01", 1, "RETAINED"),
               edge("P2", 1, "2020-02-28", "2020-03-01", 2, "RETAINED"),
               edge("P3", 1, A, B, 366, "RETAINED"), edge("P4", 1, B, C, 365, "RETAINED"),
               edge("P5", 1, "2024-02-29", "2025-02-28", 365, "RETAINED"),
               edge("P6", 1, "2024-02-29", "2025-03-01", 366, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 12})),
    "B23": (contract(), csv_(row("S1", "2000-02-29"), row("S1", "2020-02-29"), row("S1", "2024-02-29"),
                             *(row("S1", d) for d in ("2025-02-29", "1900-02-29", "2019-04-31", "2019-13-01",
                                                      "0000-01-01", "2019-3-1", "2019/03/01", "20190301",
                                                      "2019-03-01T00:00", " 2019-03-01", "", " "))), dict(
        exit=1, checks=expect(row_date="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 3, "DATE_INVALID": 10, "DATE_MISSING": 2},
        units={"row-date": {"FAIL": 12, "PASS": 3}, "key-unique": {"PASS": 3}},
        edges=[edge("S1", 1, "2000-02-29", "2020-02-29", 7305, "UNRESOLVED_ADJACENCY"),
               edge("S1", 2, "2020-02-29", "2024-02-29", 1461, "UNRESOLVED_ADJACENCY")],
        part={"UNRESOLVED_PARTICIPANT": 3})),
    "B24": (contract([comp(namespaces=("INV-A",))], namespaces=("INV-A",)),
            csv_(row("7", A, ns="INV-A"), row("7", C, ns="INV-A"), row("7", B, ns="INV-a"), header=COLUMN_HEADER),
            dict(exit=1, checks=expect(row_identity="FAIL", plot_adjacency="INCONCLUSIVE"),
                 disp={"ACCEPTED_VISIT": 2, "IDENTITY_INVALID": 1},
                 edges=[edge("7", 1, A, C, 731, "UNRESOLVED_ADJACENCY", ns="INV-A")],
                 part={"UNRESOLVED_PARTICIPANT": 2})),
    "B25": (contract(idets=[ident(["A7", "B12"], "same-plot")]), csv_(row("A7", A), row("A7", C), row("B12", B)),
            dict(exit=1, checks=expect(plot_identifier_variants="FAIL", pair_comparability="NOT_RUN"),
                 disp={"ACCEPTED_VISIT": 3},
                 edges=[edge("A7", 1, A, C, 731, "BLOCKED_IDENTITY")],
                 part={"BLOCKED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "B25-pending": (contract(idets=[ident(["A7", "B12"], "same-plot", pending=True)]),
                    csv_(row("A7", A), row("A7", C), row("B12", B)),
                    dict(exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
                         edges=[edge("A7", 1, A, C, 731, "UNRESOLVED_IDENTITY")],
                         part={"UNRESOLVED_PARTICIPANT": 2, "NO_EDGE": 1}, review_only=1, V=1)),
    # --- proposed benchmarks prioritized by the ECO-P2-001 brief ---
    "NB01-break": (contract(), csv_(row("S1", A), row("S1", B), row("S1", "2020-09-01", "not_measured"),
                                    row("S1", C)), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3, "MISSED_OCCASION": 1},
        units={"pair-comparability": {"PASS": 1, "NOT_APPLICABLE": 1}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "EXCLUDED_MISSED_OCCASION", missed=1)],
        part={"RETAINED_PARTICIPANT": 2, "EXCLUDED_PARTICIPANT": 1})),
    "NB01-bridge": (contract(policy="bridge-and-flag"),
                    csv_(row("S1", A), row("S1", B), row("S1", "2020-09-01", "not_measured"), row("S1", C)), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3, "MISSED_OCCASION": 1},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"),
               edge("S1", 2, B, C, 365, "RETAINED", "bridged-missed-occasion", missed=1)],
        part={"RETAINED_PARTICIPANT": 3})),
    "NB03-break": (contract(), csv_(row("S1", A), row("S1", B, "not_measured"), row("S1", C), row("S1", "")), dict(
        exit=1, checks=expect(row_date="FAIL", plot_adjacency="INCONCLUSIVE", pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 2, "MISSED_OCCASION": 1, "DATE_MISSING": 1},
        edges=[edge("S1", 1, A, C, 731, "EXCLUDED_MISSED_OCCASION", "history-uncertain", missed=1)],
        part={"EXCLUDED_PARTICIPANT": 2})),
    "NB06-warn": (contract(interval=(366, 366, True, True)), csv_(*B02_ROWS), dict(
        exit=4, checks=expect(pair_interval_range="FAIL", pair_comparability="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 3}, units={"pair-interval-range": {"FAIL": 1, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"),
               edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY", "out-of-range")],
        part={"RETAINED_PARTICIPANT": 2, "UNRESOLVED_PARTICIPANT": 1}, E=1)),
    "NB08-warn": (contract(interval=(300, 400, True, True)),
                  csv_(*(row("S1", d) for d in ("2019-03-01", "2019-06-01", "2020-06-01", "2021-06-01",
                                                "2023-06-01"))), dict(
        exit=0, checks=expect(pair_interval_range="FAIL"), disp={"ACCEPTED_VISIT": 5},
        units={"pair-interval-range": {"FAIL": 2, "PASS": 2}},
        edges=[edge("S1", 1, "2019-03-01", "2019-06-01", 92, "RETAINED", "out-of-range"),
               edge("S1", 2, "2019-06-01", "2020-06-01", 366, "RETAINED"),
               edge("S1", 3, "2020-06-01", "2021-06-01", 365, "RETAINED"),
               edge("S1", 4, "2021-06-01", "2023-06-01", 730, "RETAINED", "out-of-range")],
        part={"RETAINED_PARTICIPANT": 5})),
    "NB12-i": (contract(), csv_(row("S1", A), row("S1", B), row("S1", B), row("S1", C), row("S2", A),
                                row("S2", B)), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="NOT_RUN"),
        disp={"ACCEPTED_VISIT": 4, "DUPLICATE_EXACT": 2},
        units={"key-unique": {"FAIL": 1, "PASS": 4}, "pair-comparability": {"NOT_RUN": 2, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT"), edge("S1", 2, B, C, 365, "BLOCKED_ENDPOINT"),
               edge("S2", 1, A, B, 366, "RETAINED")],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", B, "BLOCKED", (2, 3)), ("S1", C, "ENDPOINT", (4,)),
                ("S2", A, "ENDPOINT", (5,)), ("S2", B, "ENDPOINT", (6,))],
        part={"BLOCKED_PARTICIPANT": 2, "RETAINED_PARTICIPANT": 2}, E=1)),
    "NB12-ii": (contract(), csv_(row("S1", A), row("S1", B, "Measured"), row("S1", C), row("S2", A),
                                 row("S2", B)), dict(
        exit=1, checks=expect(row_status="FAIL", pair_comparability="NOT_RUN"),
        disp={"ACCEPTED_VISIT": 4, "STATUS_INVALID": 1},
        units={"row-status": {"FAIL": 1, "PASS": 4}, "key-unique": {"PASS": 5},
               "pair-comparability": {"NOT_RUN": 2, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT"), edge("S1", 2, B, C, 365, "BLOCKED_ENDPOINT"),
               edge("S2", 1, A, B, 366, "RETAINED")],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", B, "BLOCKED", (2,)), ("S1", C, "ENDPOINT", (3,)),
                ("S2", A, "ENDPOINT", (4,)), ("S2", B, "ENDPOINT", (5,))],
        part={"BLOCKED_PARTICIPANT": 2, "RETAINED_PARTICIPANT": 2}, E=1)),
    "NB16-i": (contract([comp(measurements=("SYN-M2",))]), csv_(*B01_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-comparability": {"INCONCLUSIVE": 2}},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY"),
               edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY")],
        part={"UNRESOLVED_PARTICIPANT": 3})),
    "NB16-ii": (contract([comp(measurements=("SYN-M2",)), comp()]), csv_(*B01_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 3})),
    "NB17-i": (contract([comp(), comp(determination="incompatible", measurements=("SYN-M1", "SYN-M2"),
                                      plots=["S1"])]), csv_(*B01_ROWS),
               dict(exit=1, checks=halted("contract-consistency", "FAIL"))),
    "NB17-ii": (contract([comp(), comp(measurements=("SYN-M1", "SYN-M2"), plots=["S1"])]), csv_(*B01_ROWS),
                dict(exit=1, checks=halted("contract-consistency", "FAIL"))),
    "NB17-boundary": (contract([comp(period={"start": A, "end": B}), comp(period={"start": B, "end": C})]),
                      csv_(*B01_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 3})),
    "NB17-oneday": (contract([comp(period={"start": B, "end": B})]), csv_(*B01_ROWS),
                    dict(exit=1, checks=halted("contract-consistency", "FAIL"))),
    "NB18": (contract([comp(period={"start": A, "end": "2020-12-31"})]), csv_(*B01_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-comparability": {"INCONCLUSIVE": 1, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY")],
        part={"RETAINED_PARTICIPANT": 2, "UNRESOLVED_PARTICIPANT": 1}, E=1)),
    "NB19": (contract([comp(namespaces=("INV-A",))], namespaces=("INV-A", "INV-B")),
             csv_(*B13_ROWS, header=COLUMN_HEADER), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 4},
        units={"pair-comparability": {"INCONCLUSIVE": 1, "PASS": 1}},
        edges=[edge("7", 1, A, C, 731, "RETAINED", ns="INV-A"),
               edge("7", 1, B, D, 730, "UNRESOLVED_COMPARABILITY", ns="INV-B")],
        part={"RETAINED_PARTICIPANT": 2, "UNRESOLVED_PARTICIPANT": 2}, E=1)),
    "NB20": (contract([comp(pending=True)]), csv_(*B01_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-comparability": {"INCONCLUSIVE": 2}},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY"),
               edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY")],
        part={"UNRESOLVED_PARTICIPANT": 3}, review_only=2, V=2)),
    "NB21": (contract([comp(), comp(E1, E2, pending=True)]), csv_(*B02_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY")],
        part={"RETAINED_PARTICIPANT": 2, "UNRESOLVED_PARTICIPANT": 1}, review_only=1, V=1, E=1)),
    "NB23": (contract([comp(pending=True)]), csv_(*B10_ROWS), dict(
        exit=1, checks=expect(row_date="FAIL", plot_adjacency="INCONCLUSIVE", pair_comparability="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 4, "DATE_MISSING": 1},
        units={"pair-comparability": {"INCONCLUSIVE": 2}},
        edges=[edge("S1", 1, A, C, 731, "UNRESOLVED_ADJACENCY"), edge("S2", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")],
        part={"UNRESOLVED_PARTICIPANT": 4}, review_only=1, V=2)),
    # Review finding PIC-1: an admissible incompatible determination settles 0012#1 / A7#1 under rule 6, so the
    # pending identity claim cannot change it. V counts edges left unresolved, as with rules 3 and 4; the open
    # identity question stays visible as plot-identifier-variants INCONCLUSIVE.
    "RULE6-PENDING-DISTINCT": (contract([comp(), comp(E1, E2, "incompatible")], [ident(["0012", "12"], pending=True)]),
                               csv_(row("0012", A), row("0012", C, codes=E2), row("12", B)), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"plot-identifier-variants": {"INCONCLUSIVE": 1}, "pair-comparability": {"PASS": 1}},
        edges=[edge("0012", 1, A, C, 731, "EXCLUDED_INCOMPATIBLE")], part={"EXCLUDED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "RULE6-PENDING-SAME-PLOT": (contract([comp(), comp(E1, E2, "incompatible")],
                                         [ident(["A7", "B12"], "same-plot", pending=True)]),
                                csv_(row("A7", A), row("A7", C, codes=E2), row("B12", B)), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"plot-identifier-variants": {"INCONCLUSIVE": 1}, "pair-comparability": {"PASS": 1}},
        edges=[edge("A7", 1, A, C, 731, "EXCLUDED_INCOMPATIBLE")], part={"EXCLUDED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "NB29": (contract(**COLUMN), csv_(*B13_ROWS, row("", B, ns="INV-A"), header=COLUMN_HEADER), dict(
        exit=1, checks=expect(row_identity="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 4, "IDENTITY_INVALID": 1},
        units={"row-identity": {"FAIL": 1, "PASS": 4}, "plot-adjacency": {"INCONCLUSIVE": 2}},
        edges=[edge("7", 1, A, C, 731, "UNRESOLVED_ADJACENCY", ns="INV-A"),
               edge("7", 1, B, D, 730, "UNRESOLVED_ADJACENCY", ns="INV-B")],
        part={"UNRESOLVED_PARTICIPANT": 4})),
    "NB32": (contract(), csv_(row("S1", A, "not_measured"), row("S1", B, "not_measured")), dict(
        exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"), disp={"MISSED_OCCASION": 2},
        units={"key-unique": {"PASS": 2}, "plot-adjacency": {"PASS": 1}})),
    "NB35-i": (contract(), csv_(*(f'{row("S1", d)},"QZX note {n}"' for d, n in ((A, "one"), (B, ", two"),
                                                                                    (C, "three"))),
                                header=HEADER + ",crew_notes"), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 3},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 3})),
    "NB35-ii": (contract(), csv_(*(row("S1", d) + ",x,x" for d in (A, B, C)), header=HEADER + ",crew_notes,crew_notes"),
                PARSE_FAIL),
    "NB37-i": (contract(), csv_(row("S1", A) + ",ok", row("S1", B) + ",lean, north", row("S1", C) + ",ok",
                                header=HEADER + ",notes"), dict(
        exit=1, checks=expect(row_structure="FAIL", row_identity="NOT_RUN", row_date="NOT_RUN", row_status="NOT_RUN",
                              plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 2, "MALFORMED_ROW": 1},
        units={"row-structure": {"FAIL": 1, "PASS": 2}, "row-identity": {"NOT_RUN": 1, "PASS": 2},
               "pair-comparability": {"PASS": 1}},
        edges=[edge("S1", 1, A, C, 731, "UNRESOLVED_ADJACENCY")], part={"UNRESOLVED_PARTICIPANT": 2})),
    "NB37-ii": (contract(), csv_(row("S1", A) + ",ok", row("S1", B) + ',"lean" north', row("S1", C) + ",ok",
                                 header=HEADER + ",notes"), PARSE_FAIL),
    "NB37-iii": (contract(), csv_(row("S1", A) + ',"lean north', row("S1", B) + ',fine"', row("S1", C) + ",ok",
                                  header=HEADER + ",notes"), PARSE_FAIL),
    "NB37-iv": (contract(), csv_(row("S1", A) + ",ok", row("S1", B) + ',"lean\nnorth"', row("S1", C) + ",ok",
                                 header=HEADER + ",notes"), PARSE_FAIL),
    "NB38": (contract(), csv_(*B01_ROWS, header=HEADER.replace("design_version", "Design_Version")), PARSE_FAIL),
    "INVENTORY_ID": (contract(), csv_(*(row("S1", d) + f",{ns}" for d, ns in ((A, "INV-A"), (B, "INV-B"), (C, "INV-A"))),
                                      header=HEADER + ",Inventory_ID"), PARSE_FAIL),
    "TRAILING-SPACE": (contract(), csv_(*(row("S1", d) + f",{NS}" for d in (A, B, C)), header=HEADER + ",inventory_id "),
                       PARSE_FAIL),
    "NEAR-MATCH": (contract(), csv_(*(row("S1", d) + ",SYN-D1" for d in (A, B, C)), header=HEADER + ",Design_Version"),
                   PARSE_FAIL),
    "UNSUPPORTED-DATA-CODE": (contract(), csv_(row("S1", A), row("S1", B, codes=("SYN-D9", "STP-0.1", "SYN-L1"))), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")], part={"UNRESOLVED_PARTICIPANT": 2})),
    "BLANK-EVIDENCE": (contract(), csv_(row("S1", A), row("S1", B, codes=("SYN-D1", "STP-0.1", " "))), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 2},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY")], part={"UNRESOLVED_PARTICIPANT": 2})),
}
CASES["NB22"] = CASES["B12b-pending"]

# NB36: B06 plus a notes column (column 7). Duplicate versus conflict compares every column as parsed text.
_NB36_A = row("S1", A)
for _name, (_first, _second, _differing) in {
    "NB36-i": (f"{_NB36_A},same", f"{_NB36_A},same", ()),
    "NB36-ii": (f"{_NB36_A},one", f"{_NB36_A},two", ("column 7",)),
    "NB36-iii": (f"{_NB36_A},one", f"{_NB36_A},one ", ("column 7",)),
    "NB36-iv": (f"{_NB36_A},one", row("S1", A, codes=("SYN-D2", "STP-0.1", "SYN-L1")) + ",two",
                ("design_version", "column 7")),
    "NB36-v": (f"{_NB36_A},same", '"S1","2019-03-01","measured","SYN-D1","STP-0.1","SYN-L1","same"', ()),
}.items():
    CASES[_name] = (contract(), csv_(_first, _second, row("S1", B) + ",b", header=HEADER + ",crew_notes"), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="NOT_RUN"),
        disp={"KEY_CONFLICT" if _differing else "DUPLICATE_EXACT": 2, "ACCEPTED_VISIT": 1},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT")], part={"BLOCKED_PARTICIPANT": 1}, differing=_differing))

# Cases for test gaps found in review (finding IDs in brackets). Same base as above; every expectation is again
# derived by hand from the method's rules and calendar arithmetic.
TWO_MISSED_ROWS = (row("S1", A), row("S1", B, "not_measured"), row("S1", C, "not_measured"), row("S1", D))
_RULE4_ROWS = (row("0012", A), row("0012", B, "not_measured"), row("0012", C), row("12", B))
_NB02_ROWS = (row("S1", A), row("S1", "2019-09-01", "not_measured"), row("S1", B, "excluded"), row("S1", C))
_RANGE = dict(interval=(300, 400, True, True))
CASES.update({
    # [FX-2] two MISSED positions inside one edge: 2019-03-01 to 2022-03-01 is 366 + 365 + 365 days
    "TWO-MISSED-break": (contract(), csv_(*TWO_MISSED_ROWS), dict(
        exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"), disp={"ACCEPTED_VISIT": 2, "MISSED_OCCASION": 2},
        units={"pair-comparability": {"NOT_APPLICABLE": 1}},
        edges=[edge("S1", 1, A, D, 1096, "EXCLUDED_MISSED_OCCASION", missed=2)],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", B, "MISSED", (2,)), ("S1", C, "MISSED", (3,)),
                ("S1", D, "ENDPOINT", (4,))],
        part={"EXCLUDED_PARTICIPANT": 2})),
    # [FX-3, CP-3] a pending identity claim on the plot of an edge decided by rule 1, 3 or 4. The claim keeps the
    # namespace INCONCLUSIVE but is no pending requirement of the edge, so V is 0. In the bridge-and-flag control
    # the edge is evaluated and left unresolved by the claim alone: V 1, review-only 1.
    "RULE1-PENDING-DISTINCT": (contract(idets=[ident(["0012", "12"], pending=True)]),
                               csv_(row("0012", A), row("0012", C), row("0012", C), row("12", B)), dict(
        exit=1, checks=expect(key_unique="FAIL", plot_identifier_variants="INCONCLUSIVE", pair_comparability="NOT_RUN"),
        disp={"ACCEPTED_VISIT": 2, "DUPLICATE_EXACT": 2},
        units={"key-unique": {"FAIL": 1, "PASS": 2}, "pair-comparability": {"NOT_RUN": 1}},
        edges=[edge("0012", 1, A, C, 731, "BLOCKED_ENDPOINT")],
        visits=[("0012", A, "ENDPOINT", (1,)), ("0012", C, "BLOCKED", (2, 3)), ("12", B, "ENDPOINT", (4,))],
        part={"BLOCKED_PARTICIPANT": 1, "NO_EDGE": 1})),
    "RULE3-PENDING-DISTINCT": (contract(idets=[ident(["0012", "12"], pending=True)]),
                               csv_(row("0012", A), row("0012", C, "excluded"), row("12", B)), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE", pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 2, "EXCLUDED_BY_STATUS": 1},
        edges=[edge("0012", 1, A, C, 731, "EXCLUDED_ENDPOINT")],
        visits=[("0012", A, "ENDPOINT", (1,)), ("0012", C, "EXCLUDED", (2,)), ("12", B, "ENDPOINT", (3,))],
        part={"EXCLUDED_PARTICIPANT": 1, "NO_EDGE": 1})),
    "RULE4-PENDING-DISTINCT": (contract(idets=[ident(["0012", "12"], pending=True)]), csv_(*_RULE4_ROWS), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE", pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 3, "MISSED_OCCASION": 1},
        edges=[edge("0012", 1, A, C, 731, "EXCLUDED_MISSED_OCCASION", missed=1)],
        part={"EXCLUDED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "RULE3-PENDING-SAME-PLOT": (contract(idets=[ident(["A7", "B12"], "same-plot", pending=True)]),
                                csv_(row("A7", A), row("A7", C, "excluded"), row("B12", B)), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE", pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 2, "EXCLUDED_BY_STATUS": 1},
        edges=[edge("A7", 1, A, C, 731, "EXCLUDED_ENDPOINT")], part={"EXCLUDED_PARTICIPANT": 1, "NO_EDGE": 1})),
    "RULE4-PENDING-SAME-PLOT": (contract(idets=[ident(["A7", "B12"], "same-plot", pending=True)]),
                                csv_(row("A7", A), row("A7", B, "not_measured"), row("A7", C), row("B12", B)), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE", pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 3, "MISSED_OCCASION": 1},
        edges=[edge("A7", 1, A, C, 731, "EXCLUDED_MISSED_OCCASION", missed=1)],
        part={"EXCLUDED_PARTICIPANT": 2, "NO_EDGE": 1})),
    "RULE4-BRIDGE-PENDING-DISTINCT": (contract(idets=[ident(["0012", "12"], pending=True)], policy="bridge-and-flag"),
                                      csv_(*_RULE4_ROWS), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 3, "MISSED_OCCASION": 1}, units={"pair-comparability": {"PASS": 1}},
        edges=[edge("0012", 1, A, C, 731, "UNRESOLVED_IDENTITY", "bridged-missed-occasion", missed=1)],
        part={"UNRESOLVED_PARTICIPANT": 2, "NO_EDGE": 1}, review_only=1, V=1)),
    # [FX-4] variant groups {0012, 12} and {A7, a07}; a pending same-plot claim names 0012 and A7, both known plots
    "CROSS-GROUP-PENDING-SAME-PLOT": (contract(idets=[ident(["0012", "A7"], "same-plot", pending=True)]),
                                      csv_(*B12_ROWS, row("A7", A), row("A7", C), row("a07", B)), dict(
        exit=4, checks=expect(plot_identifier_variants="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 6},
        units={"plot-identifier-variants": {"INCONCLUSIVE": 1}, "plot-adjacency": {"PASS": 4},
               "pair-comparability": {"PASS": 2}},
        edges=[edge("0012", 1, A, C, 731, "UNRESOLVED_IDENTITY"), edge("A7", 1, A, C, 731, "UNRESOLVED_IDENTITY")],
        part={"UNRESOLVED_PARTICIPANT": 4, "NO_EDGE": 2}, V=2)),
    # [CP-1] the only determination is scoped to plot S2, so it cannot decide S1's edges; scoped to S1, it does
    "SCOPE-PLOT-OTHER": (contract([comp(plots=["S2"])]), csv_(*B01_ROWS), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-comparability": {"INCONCLUSIVE": 2}},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY"),
               edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY")],
        part={"UNRESOLVED_PARTICIPANT": 3})),
    "SCOPE-PLOT-SAME": (contract([comp(plots=["S1"])]), csv_(*B01_ROWS), CASES["B01"][2]),
    # [CP-7] S1 retained under comparability 1 while S2 is excluded by the incompatible comparability 2
    "RETAINED-AND-INCOMPATIBLE": (contract([comp(), comp(E1, E2, "incompatible")]), csv_(*B20_ROWS), dict(
        exit=0, checks=expect(), disp={"ACCEPTED_VISIT": 4}, units={"pair-comparability": {"PASS": 2}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S2", 1, A, B, 366, "EXCLUDED_INCOMPATIBLE")],
        part={"RETAINED_PARTICIPANT": 2, "EXCLUDED_PARTICIPANT": 2})),
    # [CP-9] proposed NB02: the excluded visit B ends both edges under either policy, so A-C is never formed;
    # under bridge-and-flag the edge across the missed occasion keeps its flag although it is excluded
    "NB02-break": (contract(), csv_(*_NB02_ROWS), dict(
        exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 2, "MISSED_OCCASION": 1, "EXCLUDED_BY_STATUS": 1},
        units={"pair-comparability": {"NOT_APPLICABLE": 2}},
        edges=[edge("S1", 1, A, B, 366, "EXCLUDED_ENDPOINT", missed=1), edge("S1", 2, B, C, 365, "EXCLUDED_ENDPOINT")],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", "2019-09-01", "MISSED", (2,)), ("S1", B, "EXCLUDED", (3,)),
                ("S1", C, "ENDPOINT", (4,))],
        part={"EXCLUDED_PARTICIPANT": 2})),
    "NB02-bridge": (contract(policy="bridge-and-flag"), csv_(*_NB02_ROWS), dict(
        exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"),
        disp={"ACCEPTED_VISIT": 2, "MISSED_OCCASION": 1, "EXCLUDED_BY_STATUS": 1},
        units={"pair-comparability": {"NOT_APPLICABLE": 2}},
        edges=[edge("S1", 1, A, B, 366, "EXCLUDED_ENDPOINT", "bridged-missed-occasion", missed=1),
               edge("S1", 2, B, C, 365, "EXCLUDED_ENDPOINT")],
        part={"EXCLUDED_PARTICIPANT": 2})),
    # [CP-10] with a declared range, the interval check follows the pair-check column: rules 3-4 NOT_APPLICABLE
    # (no flag, even for 1827 days), rule 1 NOT_RUN; the advisory FAIL on S1#1 leaves the exit at 0
    "B03-range": (contract(**_RANGE), csv_(row("S1", A), row("S1", B, "excluded"), row("S1", C)), dict(
        exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"), disp={"ACCEPTED_VISIT": 2, "EXCLUDED_BY_STATUS": 1},
        units={"pair-interval-range": {"NOT_APPLICABLE": 2}, "pair-comparability": {"NOT_APPLICABLE": 2}},
        edges=[edge("S1", 1, A, B, 366, "EXCLUDED_ENDPOINT"), edge("S1", 2, B, C, 365, "EXCLUDED_ENDPOINT")],
        part={"EXCLUDED_PARTICIPANT": 2})),
    "B04-break-range": (contract(**_RANGE), CASES["B04-break"][1], dict(
        exit=0, checks=expect(pair_interval_range="FAIL"), disp={"ACCEPTED_VISIT": 4, "MISSED_OCCASION": 1},
        units={"pair-interval-range": {"FAIL": 1, "NOT_APPLICABLE": 1},
               "pair-comparability": {"PASS": 1, "NOT_APPLICABLE": 1}},
        edges=[edge("S1", 1, "2015-06-01", "2020-06-01", 1827, "RETAINED", "out-of-range"),
               edge("S2", 1, "2015-06-01", "2020-06-01", 1827, "EXCLUDED_MISSED_OCCASION", missed=1)],
        part={"RETAINED_PARTICIPANT": 2, "EXCLUDED_PARTICIPANT": 2})),
    "B06-range": (contract(**_RANGE), CASES["B06"][1], dict(
        exit=1, checks=expect(key_unique="FAIL", pair_interval_range="NOT_RUN", pair_comparability="NOT_RUN"),
        disp={"DUPLICATE_EXACT": 2, "ACCEPTED_VISIT": 1},
        units={"pair-interval-range": {"NOT_RUN": 1}, "pair-comparability": {"NOT_RUN": 1}},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT")], part={"BLOCKED_PARTICIPANT": 1})),
    # [CP-11] proposed NB07: 366 is the exclusive maximum of [365, 366), so S1#1 lies above the range
    "NB07-warn": (contract(interval=(365, 366, True, False)), csv_(*B01_ROWS), dict(
        exit=0, checks=expect(pair_interval_range="FAIL"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-interval-range": {"FAIL": 1, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED", "out-of-range"), edge("S1", 2, B, C, 365, "RETAINED")],
        part={"RETAINED_PARTICIPANT": 3})),
    # [CP-13] proposed NB41 and NB42: a visit in edges of different kinds takes the best decision's class
    "NB41-i": (contract(), csv_(row("S1", A), row("S1", B), row("S1", C), row("S1", C)), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="NOT_RUN"),
        disp={"ACCEPTED_VISIT": 2, "DUPLICATE_EXACT": 2},
        units={"key-unique": {"FAIL": 1, "PASS": 2}, "pair-comparability": {"NOT_RUN": 1, "PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "RETAINED"), edge("S1", 2, B, C, 365, "BLOCKED_ENDPOINT")],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", B, "ENDPOINT", (2,)), ("S1", C, "BLOCKED", (3, 4))],
        part={"RETAINED_PARTICIPANT": 2}, E=1)),
    "NB41-ii": (contract(), csv_(row("S1", A, codes=E2), row("S1", B), row("S1", C), row("S1", C)), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 2, "DUPLICATE_EXACT": 2},
        units={"pair-comparability": {"INCONCLUSIVE": 1, "NOT_RUN": 1}},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY"), edge("S1", 2, B, C, 365, "BLOCKED_ENDPOINT")],
        part={"UNRESOLVED_PARTICIPANT": 2})),
    "NB42": (contract(), csv_(row("S1", A, codes=E2), row("S1", B), row("S1", "2020-09-01", "not_measured"),
                              row("S1", C), row("S1", D), row("S1", D)), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 3, "MISSED_OCCASION": 1, "DUPLICATE_EXACT": 2},
        units={"key-unique": {"FAIL": 1, "PASS": 4},
               "pair-comparability": {"INCONCLUSIVE": 1, "NOT_RUN": 1, "NOT_APPLICABLE": 1}},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY"),
               edge("S1", 2, B, C, 365, "EXCLUDED_MISSED_OCCASION", missed=1),
               edge("S1", 3, C, D, 365, "BLOCKED_ENDPOINT")],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", B, "ENDPOINT", (2,)), ("S1", "2020-09-01", "MISSED", (3,)),
                ("S1", C, "ENDPOINT", (4,)), ("S1", D, "BLOCKED", (5, 6))],
        part={"UNRESOLVED_PARTICIPANT": 2, "EXCLUDED_PARTICIPANT": 1})),
    # [CP-4] proposed NB28: B10 plus an unattributable row, so S1 has both adjacency reasons and S2 one
    "NB28": (contract(), csv_(*B10_ROWS, row("", B)), dict(
        exit=1, checks=expect(row_identity="FAIL", row_date="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 4, "DATE_MISSING": 1, "IDENTITY_INVALID": 1},
        units={"row-identity": {"FAIL": 1, "PASS": 5}, "row-date": {"FAIL": 1, "PASS": 5}, "key-unique": {"PASS": 4},
               "plot-adjacency": {"INCONCLUSIVE": 2}, "pair-comparability": {"PASS": 2}},
        edges=[edge("S1", 1, A, C, 731, "UNRESOLVED_ADJACENCY"), edge("S2", 1, A, B, 366, "UNRESOLVED_ADJACENCY")],
        part={"UNRESOLVED_PARTICIPANT": 4})),
    # [CP-4] identical rows that also carry an invalid status; row-status counts both flagged rows
    "DUP-STATUS-INVALID": (contract(), csv_(row("S1", A, "Measured"), row("S1", A, "Measured"), row("S1", B)), dict(
        exit=1, checks=expect(row_status="FAIL", key_unique="FAIL", pair_comparability="NOT_RUN"),
        disp={"DUPLICATE_EXACT": 2, "ACCEPTED_VISIT": 1},
        units={"row-status": {"FAIL": 2, "PASS": 1}, "key-unique": {"FAIL": 1, "PASS": 1},
               "pair-comparability": {"NOT_RUN": 1}},
        edges=[edge("S1", 1, A, B, 366, "BLOCKED_ENDPOINT")],
        visits=[("S1", A, "BLOCKED", (1, 2)), ("S1", B, "ENDPOINT", (3,))], part={"BLOCKED_PARTICIPANT": 1})),
    # [CP-4] one row with a whitespace-only plot_id, an unreal date and an unknown status
    "ROW-FLAGS": (contract(), csv_(row("S1", A), row("S1", B), row(" ", "2019-13-01", "measured ")), dict(
        exit=1, checks=expect(row_identity="FAIL", row_date="FAIL", row_status="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 2, "IDENTITY_INVALID": 1},
        units={"row-identity": {"FAIL": 1, "PASS": 2}, "row-date": {"FAIL": 1, "PASS": 2},
               "row-status": {"FAIL": 1, "PASS": 2}, "key-unique": {"PASS": 2}, "plot-adjacency": {"INCONCLUSIVE": 1},
               "pair-comparability": {"PASS": 1}},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_ADJACENCY")], part={"UNRESOLVED_PARTICIPANT": 2})),
    # [CP-15] no plot_layout column at all: missing evidence, as an empty cell would be
    "ABSENT-EVIDENCE-COLUMN": (contract(), csv_(*(f"S1,{d},measured,SYN-D1,STP-0.1" for d in (A, B, C)),
                                                header=HEADER.removesuffix(",plot_layout")), dict(
        exit=4, checks=expect(pair_comparability="INCONCLUSIVE"), disp={"ACCEPTED_VISIT": 3},
        units={"pair-comparability": {"INCONCLUSIVE": 2}},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_COMPARABILITY"), edge("S1", 2, B, C, 365, "UNRESOLVED_COMPARABILITY")],
        part={"UNRESOLVED_PARTICIPANT": 3})),
    # [RG-5] declared mode with an exact inventory_id column. Proposed NB30: every value is a case variant of the
    # declared namespace, so no row has a known plot. Mixed: only the INV-B row is IDENTITY_INVALID, and as an
    # unattributable row it leaves S1's order unresolved instead of forming a plot of its own.
    "NB30": (contract(), csv_(*(row("S1", d, ns="syn-inv-1") for d in (A, B, C)), header=COLUMN_HEADER), dict(
        exit=1, checks=expect(row_identity="FAIL", key_unique="NOT_APPLICABLE",
                              plot_identifier_variants="NOT_APPLICABLE", plot_adjacency="NOT_APPLICABLE",
                              pair_comparability="NOT_APPLICABLE"),
        disp={"IDENTITY_INVALID": 3}, units={"row-identity": {"FAIL": 3}, "row-date": {"PASS": 3}}, visits=[])),
    "DECLARED-INVENTORY-COLUMN": (contract(), csv_(row("S1", A, ns=NS), row("S1", B, ns="INV-B"), row("S1", C, ns=NS),
                                                   header=COLUMN_HEADER), dict(
        exit=1, checks=expect(row_identity="FAIL", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 2, "IDENTITY_INVALID": 1},
        units={"row-identity": {"FAIL": 1, "PASS": 2}, "plot-adjacency": {"INCONCLUSIVE": 1},
               "pair-comparability": {"PASS": 1}},
        edges=[edge("S1", 1, A, C, 731, "UNRESOLVED_ADJACENCY")],
        visits=[("S1", A, "ENDPOINT", (1,)), ("S1", C, "ENDPOINT", (3,))], part={"UNRESOLVED_PARTICIPANT": 2})),
    # [RG-4] plot 7 on one date in both namespaces: two visit keys of two plots, not a duplicate
    "B13-same-day": (contract(**COLUMN), csv_(row("7", A, ns="INV-A"), row("7", A, ns="INV-B"), header=COLUMN_HEADER),
                     dict(exit=0, checks=expect(pair_comparability="NOT_APPLICABLE"), disp={"ACCEPTED_VISIT": 2},
                          units={"key-unique": {"PASS": 2}, "plot-identifier-variants": {"PASS": 2},
                                 "plot-adjacency": {"PASS": 2}},
                          visits=[("7", A, "ENDPOINT", (1,)), ("7", A, "ENDPOINT", (2,))], part={"NO_EDGE": 2})),
})
# [CP-9] proposed NB14: the duplicated not_measured row is a BLOCKED position, never bridged, under either policy:
# 2015-06-01 to 2017-06-01 is 366 + 365 days, 2017-06-01 to 2020-06-01 is 365 + 365 + 366
for _policy in ("break", "bridge-and-flag"):
    CASES[f"NB14-{_policy}"] = (contract(policy=_policy), csv_(
        row("S2", "2015-06-01"), row("S2", "2017-06-01", "not_measured"), row("S2", "2017-06-01", "not_measured"),
        row("S2", "2020-06-01")), dict(
        exit=1, checks=expect(key_unique="FAIL", pair_comparability="NOT_RUN"),
        disp={"ACCEPTED_VISIT": 2, "DUPLICATE_EXACT": 2},
        units={"key-unique": {"FAIL": 1, "PASS": 2}, "pair-comparability": {"NOT_RUN": 2}},
        edges=[edge("S2", 1, "2015-06-01", "2017-06-01", 731, "BLOCKED_ENDPOINT"),
               edge("S2", 2, "2017-06-01", "2020-06-01", 1096, "BLOCKED_ENDPOINT")],
        visits=[("S2", "2015-06-01", "ENDPOINT", (1,)), ("S2", "2017-06-01", "BLOCKED", (2, 3)),
                ("S2", "2020-06-01", "ENDPOINT", (4,))],
        part={"BLOCKED_PARTICIPANT": 2}))


@pytest.mark.parametrize("name", CASES)
def test_benchmark(name):
    contract_bytes, visit_bytes, exp = CASES[name]
    a = audit(contract_bytes, visit_bytes)
    assert_case(a, exp)
    if "differing" in exp:
        assert {r.differing for r in a.ledgers.rows if r.disposition != "ACCEPTED_VISIT"} == {exp["differing"]}


def totals(a):
    return dict(Counter(statuses(a).values()))


def test_brief_check_totals():
    """The check totals the ECO-P2-001 brief states for its revised cases."""
    run = lambda name: audit(*CASES[name][:2])  # noqa: E731
    assert totals(run("B01")) == {"PASS": 17, "NOT_APPLICABLE": 2}
    for name in ("B02", "NB20"):
        assert totals(run(name)) == {"PASS": 16, "INCONCLUSIVE": 1, "NOT_APPLICABLE": 2}
    for name in ("NB37-iii", "NB37-iv", "NB38", "INVENTORY_ID"):
        assert totals(run(name)) == {"PASS": 6, "NOT_APPLICABLE": 1, "FAIL": 1, "NOT_RUN": 11}
    assert totals(run("B18a-exclude")) == {"PASS": 1, "FAIL": 1, "NOT_RUN": 17}


def test_shared_visit_tallies_b02():
    """B02: two visits in each tally and one shared; the shared visit is counted once in the partition."""
    a = audit(*CASES["B02"][:2])
    retained = {k for e in a.ledgers.edges if e.decision == "RETAINED" for k in (e.earlier, e.later)}
    unresolved = {k for e in a.ledgers.edges if e.decision.startswith("UNRESOLVED") for k in (e.earlier, e.later)}
    assert (len(retained), len(unresolved), len(retained & unresolved)) == (2, 2, 1)
    assert [e.ref for e in a.ledgers.edges if e.exploratory] == [a.ledgers.edges[0].ref]


def test_b19_rows_reversed_keeps_references_and_moves_row_numbers():
    base, reversed_ = audit(*CASES["B01"][:2]), audit(*CASES["B19-i"][:2])
    assert [e.ref for e in base.ledgers.edges] == [e.ref for e in reversed_.ledgers.edges]
    assert [(e.earlier_rows, e.later_rows) for e in base.ledgers.edges] == [((1,), (2,)), ((2,), (3,))]
    assert [(e.earlier_rows, e.later_rows) for e in reversed_.ledgers.edges] == [((3,), (2,)), ((2,), (1,))]


def test_inserting_an_unrelated_plot_leaves_earlier_decisions_intact():
    """B19 (iii): map local labels to keys, then compare S1's visits and edges with B01's."""
    def by_key(a):
        visits = {(v.namespace, v.plot_id, v.date): (v.position, v.participation)
                  for v in a.ledgers.visits if v.plot_id == "S1"}
        edges = {(e.namespace, e.plot_id, e.earlier, e.later): (e.ref, e.days, e.missed, e.decision, e.flags,
                                                                e.relies_on, e.pending)
                 for e in a.ledgers.edges if e.plot_id == "S1"}
        return visits, edges
    assert by_key(audit(*CASES["B01"][:2])) == by_key(audit(*CASES["B19-iii"][:2]))


def test_references_follow_the_formula_and_resolve():
    """NB26: references are hash-derived; every reference in a check resolves to one ledger record."""
    a = audit(*CASES["B01"][:2])
    plot_ref = "P-" + hashlib.sha256(f"{NS}\u001fS1".encode()).hexdigest()[:16]
    ns_ref = "N-" + hashlib.sha256(NS.encode()).hexdigest()[:16]
    assert [p.ref for p in a.ledgers.plots] == [plot_ref]
    assert [n.ref for n in a.ledgers.namespaces] == [ns_ref]
    assert [e.ref for e in a.ledgers.edges] == [f"{plot_ref}#1", f"{plot_ref}#2"]
    assert a.check("pair-comparability").evidence == (f"{plot_ref}#1", f"{plot_ref}#2")
    assert a.check("plot-identifier-variants").evidence == (ns_ref,)
    public = repr([(c.rationale, c.evidence, c.details) for c in a.checks])
    for raw in (NS, "S1", A, B, C, "SYN-D1", "STP-0.1", "SYN-L1"):
        assert raw not in public


def test_extra_column_names_and_values_reach_no_output_or_ledger():
    """NB35: an extra column appears only by position; its name and values appear nowhere."""
    a = audit(*CASES["NB35-i"][:2])
    assert "QZX" not in repr(a) and "crew_notes" not in repr(a)
    assert {r.other_columns for r in a.ledgers.rows} == {("column 7",)}
    assert [e.ref for e in a.ledgers.edges] == [e.ref for e in audit(*CASES["B01"][:2]).ledgers.edges]
    parse = audit(*CASES["NB35-ii"][:2]).check("file-parse")
    text = repr((parse.rationale, parse.evidence))
    assert "7" in text and "8" in text and "crew_notes" not in text


def test_determination_reliance_pending_and_review_basis():
    b01 = audit(*CASES["B01"][:2])
    [det] = b01.ledgers.determinations
    assert (det.kind, det.index, det.basis, det.applies, det.consulted, det.pending, det.unused) == \
        ("comparability", 1, "synthetic assumption", 2, 2, 0, False)
    assert det.relied_on == {"RETAINED": 2}
    assert all(e.relies_on == ("comparability 1",) and e.pending == () for e in b01.ledgers.edges)
    assert b01.check("pair-comparability").requires_human_review

    nb20 = audit(*CASES["NB20"][:2])
    [det] = nb20.ledgers.determinations
    assert (det.basis, det.applies, det.consulted, det.pending, det.relied_on) == ("awaiting review", 2, 2, 2, {})
    assert all(e.relies_on == () and e.pending == ("comparability 1",) for e in nb20.ledgers.edges)

    b17 = audit(*CASES["B17"][:2])
    assert [d.unused for d in b17.ledgers.determinations] == [True, False]
    assert b17.ledgers.edges[0].relies_on == ("comparability 2",)

    b12b = audit(*CASES["B12b"][:2])
    assert b12b.ledgers.edges[0].relies_on == ("comparability 1", "identity 1")
    assert b12b.check("plot-identifier-variants").requires_human_review

    nb16 = audit(*CASES["NB16-i"][:2])  # out of scope: never relied on, never flags human review
    assert nb16.ledgers.determinations[0].unused
    assert not any(c.requires_human_review for c in nb16.checks)
    assert all("measurement" in " ".join(t for _, t in e.conditions) for e in nb16.ledgers.edges)

    # Spec section 10: "the determination is unused" in B12d (a superset of the group) and B13b (one known plot)
    b12d = audit(*CASES["B12d"][:2])
    assert [(d.kind, d.applies, d.unused) for d in b12d.ledgers.determinations] == \
        [("comparability", 1, False), ("identity", 0, True)]
    b13b = audit(*CASES["B13b"][:2])
    assert [(d.kind, d.unused) for d in b13b.ledgers.determinations] == [("comparability", False), ("identity", True)]


@pytest.mark.parametrize("name", ["RULE6-PENDING-DISTINCT", "RULE6-PENDING-SAME-PLOT"])
def test_a_definitive_exclusion_records_no_pending_requirement(name):
    """PIC-1: the rule-6 edge relies on comparability 2; the pending identity claim is not needed by it."""
    a = audit(*CASES[name][:2])
    [e] = a.ledgers.edges
    assert (e.relies_on, e.pending, e.review_only) == (("comparability 2",), (), False)
    assert [(d.kind, d.index, d.pending) for d in a.ledgers.determinations] == \
        [("comparability", 1, 0), ("comparability", 2, 0), ("identity", 1, 0)]
    assert a.ledgers.determinations[1].relied_on == {"EXCLUDED_INCOMPATIBLE": 1}


def test_missed_and_incompatible_conditions_name_their_units():
    """Spec section 6, edge ledger: rule 4 names each MISSED position's visit key (plot reference and row);
    rule 6 names the edge with its own pair-check status."""
    b04 = audit(*CASES["B04-break"][:2])
    s2 = next(e for e in b04.ledgers.edges if e.plot_id == "S2")
    assert s2.conditions == ((4, f"MISSED position {pref('S2')} row 4 lies between the endpoints, policy break"),)
    b17 = audit(*CASES["B17"][:2])
    assert b17.ledgers.edges[0].conditions == \
        ((6, f"edge {pref('S1')}#1: pair-comparability PASS (comparability 2 records incompatible)"),)


def test_row_ledger_records_the_visit_key_group_and_differing_columns():
    """Spec section 6, row ledger: the visit-key group for multi-row keys, and differing columns (B06, B07)."""
    b06 = audit(*CASES["B06"][:2])
    assert [(r.number, r.group, r.differing) for r in b06.ledgers.rows] == [(1, (1, 2), ()), (2, (1, 2), ()),
                                                                         (3, (), ())]
    b07 = audit(*CASES["B07"][:2])
    assert [(r.number, r.group, r.differing) for r in b07.ledgers.rows] == \
        [(1, (1, 2), ("design_version",)), (2, (1, 2), ("design_version",)), (3, (), ())]


def test_plot_ledger_keeps_the_variant_group_and_the_same_plot_claim_apart():
    """Spec section 6, plot record: its variant group (members' references, state) and, separately, the
    applicable same-plot determination; then its positions and edges."""
    group = tuple(sorted((pref("0012"), pref("12"))))
    b12c = audit(*CASES["B12c"][:2])
    assert {p.plot_id: (p.group, p.same_plot, p.positions, p.edges) for p in b12c.ledgers.plots} == {
        "0012": ((group, "undetermined"), "identity 1", 2, 1), "12": ((group, "undetermined"), "identity 1", 1, 0)}
    b12b = audit(*CASES["B12b"][:2])
    assert {p.plot_id: (p.group, p.same_plot) for p in b12b.ledgers.plots} == {
        "0012": ((group, "distinct"), None), "12": ((group, "distinct"), None)}
    b01 = audit(*CASES["B01"][:2])
    assert [(p.group, p.same_plot, p.positions, p.edges) for p in b01.ledgers.plots] == [(None, None, 3, 2)]


def test_review_structure_with_labelled_test_doubles():
    """A structurally complete review record is admissible evidence of an assertion. The values below are
    labelled test doubles, not a review: no reviewer, date or record is claimed."""
    reviewed = comp()
    del reviewed["synthetic_assumption"]
    reviewed["recorded_by"] = "TEST DOUBLE recorder; not a person"
    reviewed["review"] = {"status": "reviewed", "reviewer": "TEST DOUBLE reviewer; not a person",
                          "date": "2026-12-21", "evidence": "TEST DOUBLE reference; no review record exists"}
    a = audit(contract([reviewed]), csv_(*B01_ROWS))
    assert a.exit_code == 0
    assert a.ledgers.determinations[0].basis == "reviewed"


@pytest.mark.parametrize("change", [
    pytest.param(lambda d: d.update(synthetic_assumption=True, review={
        "status": "reviewed", "reviewer": "TEST DOUBLE", "date": "2026-12-21", "evidence": "TEST DOUBLE"}),
        id="synthetic-assumption-with-review"),
    pytest.param(lambda d: d.update(recorded_by="TEST DOUBLE recorder"), id="synthetic-assumption-other-author"),
    pytest.param(lambda d: d.update(synthetic_assumption=False), id="synthetic-assumption-false"),
    pytest.param(lambda d: d["review"].update(reviewer="TEST DOUBLE"), id="reviewer-without-review"),
    pytest.param(lambda d: d.update(rationale="   "), id="blank-rationale"),
    pytest.param(lambda d: (d.pop("synthetic_assumption"), d.update(recorded_by=" ")), id="blank-recorded-by"),
    pytest.param(lambda d: d["from"].update(design_version="SYN-D9"), id="unsupported-contract-code"),
    pytest.param(lambda d: d["applies_to"].update(plots=[" "]), id="blank-scope-plot"),
    pytest.param(lambda d: d["applies_to"].update(plots=[]), id="empty-scope-plots"),
    pytest.param(lambda d: d["applies_to"].update(measurements=["SYN-M1", "SYN-M1"]), id="repeated-scope-code"),
    pytest.param(lambda d: d["applies_to"].update(measurements=["SYN-M9"]), id="unsupported-scope-code"),
    pytest.param(lambda d: d["applies_to"].update(period={"start": A}), id="period-without-end"),
    pytest.param(lambda d: d["applies_to"].update(period={"start": A, "end": "2019-02-30"}), id="unreal-period-date"),
    pytest.param(lambda d: d["applies_to"].pop("plots"), id="implicit-scope-key"),
    pytest.param(lambda d: d.update(review={"status": "reviewed", "reviewer": "TEST DOUBLE", "date": "2026-12-21",
                                            "evidence": "  "}) or d.pop("synthetic_assumption"),
                 id="blank-review-evidence"),
    pytest.param(lambda d: d.update(review={"status": "reviewed", "reviewer": " ", "date": "2026-12-21",
                                            "evidence": "TEST DOUBLE"}) or d.pop("synthetic_assumption"),
                 id="blank-reviewer"),  # CP-18
])
def test_determination_schema_rules(change):
    det = comp()
    change(det)
    a = audit(contract([det]), csv_(*B01_ROWS))
    assert statuses(a) == halted("contract-schema", "FAIL") and a.exit_code == 1
    assert len(a.check("contract-schema").evidence) == 1  # each case breaks exactly the rule it names


def test_blank_recorded_by_is_rejected_by_the_text_rule_alone():
    """Both kinds pending, so the synthetic author marker cannot mask the blank-text rule (IGO-4)."""
    for text in (contract([{**comp(pending=True), "recorded_by": " "}]),
                 contract(idets=[{**ident(["0012", "12"], pending=True), "recorded_by": " "}])):
        a = audit(text, csv_(*B01_ROWS))
        assert statuses(a) == halted("contract-schema", "FAIL")
        assert len(a.check("contract-schema").evidence) == 1


def test_empty_optional_mappings_are_allowed():
    """Spec 4.2: comparability.determinations and data.expected_sha256 are optional fields (IGO-6)."""
    empty = audit(contract(comparability={}), csv_(*B01_ROWS))  # as with no determinations: nothing retainable
    assert statuses(empty) == expect(pair_comparability="INCONCLUSIVE") and empty.exit_code == 4
    no_hash = audit(contract(data={}), csv_(*B01_ROWS))
    assert statuses(no_hash) == expect() and no_hash.exit_code == 0


@pytest.mark.parametrize("text", [
    pytest.param(contract().replace(b'"schema_version": 1', b'"schema_version": 1.0'), id="integral-float"),
    pytest.param(contract().replace(b'"schema_version": 1', b'"schema_version": true'), id="boolean-integer"),
    pytest.param(contract(interval=(300, 400, True, True)).replace(b'"min": 300', b'"min": 3.65e2'),
                 id="exponent-float"),
    pytest.param(contract(interval=(300, 400, True, True)).replace(b'"max": 400', b'"max": true'),
                 id="boolean-bound"),
    pytest.param(contract(measurement="SYN-M9"), id="unsupported-measurement"),
    pytest.param(contract(inventory={"namespace_source": "declared", "namespace": "  "}), id="blank-namespace"),
    pytest.param(contract(idets=[ident([" ", "12"])]), id="blank-plot-id"),
    pytest.param(contract(idets=[ident(["12"])]), id="one-plot-id"),
    pytest.param(contract(method={"id": " ", "version": "0.1.0"}), id="blank-method-id"),
    pytest.param(contract(purpose=" "), id="blank-purpose"),
    pytest.param(contract(QZXFIELD="x"), id="unknown-field"),
    pytest.param(contract(data={"expected_sha256": "A" * 64}), id="uppercase-hash"),
    pytest.param(contract(inventory={"namespace_source": "declared", "namespace": "SYN\u0007INV"}),
                 id="control-in-namespace"),
    pytest.param(contract(inventory={"namespace_source": "declared", "namespace": "SYN\ud800"}),
                 id="surrogate-in-namespace"),
])
def test_contract_schema_rejects(text):
    a = audit(text, csv_(*B01_ROWS))
    assert statuses(a) == halted("contract-schema", "FAIL") and a.exit_code == 1
    assert "QZXFIELD" not in repr(a.checks)


@pytest.mark.parametrize("text", [
    pytest.param(contract(inventory={"namespace_source": "declared", "namespace": NS, "namespaces": [NS]}),
                 id="namespace-mode"),
    pytest.param(contract([comp(namespaces=("INV-A", "inv-a"))], namespaces=("INV-A", "inv-a")),
                 id="variant-namespaces"),
    pytest.param(contract(idets=[ident(["0012", "12"], namespace="OTHER")]), id="undeclared-identity-namespace"),
    pytest.param(contract(idets=[ident(["0012", "12"]), ident(["12", "A7"], "same-plot")]), id="plot-in-two"),
    pytest.param(contract(interval=(365, 365, True, False)), id="empty-range"),
    pytest.param(contract(interval=(365, 366, False, False)), id="empty-open-range"),
    pytest.param(contract(interval=(0, 0, True, True)), id="zero-range"),
    pytest.param(contract([comp(namespaces=("OTHER",))]), id="undeclared-scope-namespace"),
    pytest.param(contract([comp(namespaces=("INV-A", "INV-B"), plots=["7"])], namespaces=("INV-A", "INV-B")),
                 id="plot-list-two-namespaces"),
    pytest.param(contract([comp(period={"start": C, "end": A})]), id="reversed-period"),
])
def test_contract_consistency_rejects(text):
    a = audit(text, csv_(*B01_ROWS))
    assert statuses(a) == halted("contract-consistency", "FAIL") and a.exit_code == 1
    assert len(a.check("contract-consistency").evidence) == 1  # each case breaks exactly the rule it names


def test_block_style_contract_from_the_worked_example():
    text = b"""\
schema_version: 1
method:
  id: "forest-inventory.remeasurement-pairing"
  version: "0.1.0"
purpose: "pair-audit"
measurement: "SYN-M1"
protocol:
  id: "synthetic-teaching-protocol"
  version: "0.1"
  synthetic: true
inventory:
  namespace_source: "declared"
  namespace: "SYN-INV-1"
pairing_policy:
  rule: "consecutive-observed-visits"
  same_day_visits: "unsupported"
  documented_missed_occasions: "break"
comparability:
  determinations:
    - from: {design_version: "SYN-D1", protocol_version: "STP-0.1", plot_layout: "SYN-L1"}
      to: {design_version: "SYN-D1", protocol_version: "STP-0.1", plot_layout: "SYN-L1"}
      determination: "compatible"
      applies_to:
        measurements: ["SYN-M1"]
        namespaces: ["SYN-INV-1"]
        plots: "all"
        period: "all"
      rationale: "Synthetic teaching protocol 0.1 defines this code combination as one fixed procedure."
      recorded_by: "synthetic example; no human determination"
      synthetic_assumption: true
      review:
        status: "not-reviewed"
"""
    assert_case(audit(text, csv_(*B01_ROWS)), CASES["B01"][2])


@pytest.mark.parametrize("text, at", [
    pytest.param(b"schema_version: 1\nplot_ids: [0012, 12]\n", "line 2", id="unquoted-identifier"),
    pytest.param(b"schema_version: 1\nreview:\n  date: 2026-12-21\n", "line 3", id="unquoted-date"),
])
def test_contract_load_diagnostics_quote_nothing(text, at):
    a = audit(text, csv_(*B01_ROWS))
    assert statuses(a) == halted("contract-load", "FAIL")
    load = a.check("contract-load")
    assert at in load.rationale
    assert "0012" not in repr(a.checks) and "2026-12-21" not in repr(a.checks)


def test_schema_diagnostics_use_one_based_paths_and_no_values():
    a = audit(contract(idets=[ident(["QZX-0012"])]), csv_(*B01_ROWS))
    schema = a.check("contract-schema")
    assert any("identity_determinations[1].plot_ids" in line for line in schema.evidence)
    assert "QZX" not in repr(a.checks)


def test_expected_hash_pass_and_fail():
    data = csv_(*B01_ROWS)
    good = audit(contract(sha=hashlib.sha256(data).hexdigest()), data)
    assert statuses(good) == expect(file_hash="PASS") and good.exit_code == 0
    bad = audit(contract(sha="0" * 64), data)
    assert statuses(bad) == halted("file-hash", "FAIL") and bad.exit_code == 1


def test_refused_purpose_never_hashes_or_parses_the_visit_bytes(monkeypatch):
    """B21: a change-estimation request stops before the visit bytes are hashed or parsed."""
    from ecoscience.pairing import parse

    # Two separate targets, or one patch would replace the other: the private reader that read_visits uses (RG-1)
    # and the process-wide csv.reader that any other code would reach.
    assert parse._CSV is not csv and parse._CSV.reader is not csv.reader
    calls = []

    def forbidden(name):
        def spy(*_args, **_kwargs):
            calls.append(name)  # recorded before raising, so a call is seen even if the audit swallows the error
            raise AssertionError("visit bytes were touched")
        return spy
    monkeypatch.setattr(parse.hashlib, "sha256", forbidden("hashlib.sha256"))
    monkeypatch.setattr(parse._CSV, "reader", forbidden("private csv reader"))
    monkeypatch.setattr(csv, "reader", forbidden("process-wide csv reader"))
    monkeypatch.setattr(parse, "read_visits", forbidden("read_visits"))
    # valid UTF-8 CSV, so a parse attempt would reach a csv reader rather than stop at decoding (IGO-5)
    a = audit(contract(purpose="change-estimation", sha="0" * 64), csv_(*B01_ROWS))
    assert statuses(a) == halted("contract-purpose", "FAIL", contract_consistency="PASS")
    assert a.check("contract-purpose").rationale == ("The only supported purpose is pair-audit; the visit bytes are "
                                                     "neither hashed nor parsed for any other.")
    assert a.check("file-readable").rationale == "Not run because prerequisite check contract-purpose reported FAIL."
    assert calls == []


def test_first_unmet_prerequisite_is_named_and_the_others_kept():
    a = audit(contract(QZXFIELD="x"), csv_(*B01_ROWS))  # NB39: contract-schema FAIL
    readable = a.check("file-readable")
    assert readable.rationale == "Not run because prerequisite check contract-schema reported FAIL."
    assert readable.details == ("contract-method reported NOT_RUN", "contract-purpose reported NOT_RUN",
                                "contract-consistency reported NOT_RUN")
    assert a.check("contract-method").rationale == "Not run because prerequisite check contract-schema reported FAIL."


def test_file_readable_reports_bytes_supplied_not_a_file_read():
    a = audit(*CASES["B01"][:2])
    assert "supplied" in a.check("file-readable").rationale


@pytest.mark.parametrize("data", [
    pytest.param(b"", id="empty"),
    pytest.param(b"\xef\xbb\xbf", id="bom-only"),
    pytest.param(b"plot_id,visit_date\nS1,2019-03-01\n", id="missing-required-column"),
    pytest.param(csv_(*B01_ROWS).replace(b"SYN-L1", b"SYN-\xffL1", 1), id="not-utf8"),
    pytest.param(csv_(*B01_ROWS).replace(b"SYN-L1", b"SYN-\x00L1", 1), id="nul"),
    pytest.param(csv_(row("S1", A) + "," + "x" * 131_073, header=HEADER + ",notes"), id="field-too-long"),
    pytest.param(csv_(*B01_ROWS, header=HEADER + ", "), id="blank-header-name"),
    pytest.param(csv_(*B01_ROWS, header=HEADER + ",a\u0007b"), id="control-in-header"),
    pytest.param(csv_(*(row("S1", d, ns="INV-A") for d in (A, B, C))), id="column-mode-without-column"),
])
def test_file_parse_failures(data):
    text = contract(**COLUMN) if "INV-A" in data.decode("utf-8", "replace") else contract()
    a = audit(text, data)
    assert statuses(a) == halted("file-parse", "FAIL") and a.exit_code == 1


def test_multiline_message_names_the_profile_rule():
    parse = audit(*CASES["NB37-iv"][:2]).check("file-parse")
    assert "one physical line per record" in parse.rationale
    assert "lean" not in repr(parse) and "north" not in repr(parse)


NOTES_HEADER = HEADER + ",notes"


@pytest.mark.parametrize("data, where", [
    pytest.param(csv_(row("S1", A) + ",ok", row("S1", B) + ',"lean\rnorth"', row("S1", C) + ",ok",
                      header=NOTES_HEADER), "Data row 2", id="cr-in-data"),
    pytest.param(csv_(*B01_ROWS, header=HEADER + ',"no\rtes"'), "The header", id="cr-in-header"),
    pytest.param(csv_(*B01_ROWS, header=HEADER + ',"no\ntes"'), "The header", id="lf-in-header"),
])
def test_any_line_break_inside_a_field_fails_with_the_profile_message(data, where):
    a = audit(contract(), data)
    assert statuses(a) == halted("file-parse", "FAIL") and a.exit_code == 1
    assert a.check("file-parse").rationale.startswith(f"{where} has a line break inside a field.")


def test_quoted_commas_and_doubled_quotes_remain_valid():
    data = csv_(row("S1", A) + ',"lean, north"', row("S1", B) + ',"he said ""lean"""', row("S1", C) + ",ok",
                header=NOTES_HEADER)
    assert_case(audit(contract(), data), CASES["B01"][2])


@pytest.mark.parametrize("limit, length, status", [(10_000_000, 131_073, "FAIL"), (100, 131_072, "PASS")])
def test_field_limit_is_fixed_whatever_the_process_setting(limit, length, status):
    """Spec 4.1: a field longer than 131,072 characters fails file-parse, whatever csv.field_size_limit says
    in the calling process, and the caller's setting is left as it was (IGO-1)."""
    data = csv_(row("S1", A) + ",ok", row("S1", B) + "," + "x" * length, row("S1", C) + ",ok", header=NOTES_HEADER)
    previous = csv.field_size_limit(limit)
    try:
        a = audit(contract(), data)
        assert csv.field_size_limit() == limit
    finally:
        csv.field_size_limit(previous)
    assert a.check("file-parse").status == status


@pytest.mark.parametrize("other, length, expected", [
    pytest.param(50, 100, CASES["B01"][2], id="lowered-to-50"),
    pytest.param(10**9, 131_073, PARSE_FAIL, id="raised-to-1e9"),
])
def test_field_limit_holds_while_another_component_changes_the_process_setting(monkeypatch, other, length,
                                                                                expected):
    """RG-1: csv.field_size_limit is process-wide. Another component changes it while the audit parses (here from
    inside the line source the reader consumes, as a concurrent thread could). The 131,072 limit still decides
    file-parse, and the other component's setting is still in force afterwards."""
    from ecoscience.pairing import parse
    acted = []

    class Lines(io.StringIO):
        def __next__(self):
            if not acted:  # the reader's first request for a line
                acted.append(True)
                csv.field_size_limit(other)
            return super().__next__()
    monkeypatch.setattr(parse, "io", SimpleNamespace(StringIO=Lines))
    data = csv_(row("S1", A) + ",ok", row("S1", B) + "," + "x" * length, row("S1", C) + ",ok", header=NOTES_HEADER)
    previous = csv.field_size_limit(1000)
    try:
        a = audit(contract(), data)
        after = csv.field_size_limit()
    finally:
        csv.field_size_limit(previous)
    assert acted  # the change was made during the parse
    assert_case(a, expected)
    assert after == other  # and the audit did not undo it


@pytest.mark.parametrize("ending", ["\n", "\r", "\r\n"])
def test_nul_diagnostic_counts_every_line_ending(ending):
    """The NUL is on physical line 4 (header, then data rows 1-3) whatever the record terminator (IGO-7)."""
    rows = (row("S1", A), row("S1", B), row("S1", C).replace("SYN-L1", "SYN-\x00L1"))
    data = csv_(*rows).decode().replace("\n", ending).encode()
    assert audit(contract(), data).check("file-parse").rationale == "The file contains a NUL character (line 4)."


def test_collision_diagnostic_gives_position_and_canonical_name_only():
    parse = audit(*CASES["INVENTORY_ID"][:2]).check("file-parse")
    text = repr((parse.rationale, parse.evidence))
    assert "column 7" in text and "inventory_id" in text and "Inventory_ID" not in text


def test_byte_order_mark_and_final_terminator():
    data = csv_(*B01_ROWS)
    for variant in (b"\xef\xbb\xbf" + data, data.rstrip(b"\n"), data.replace(b"\n", b"\r\n")):
        assert_case(audit(contract(), variant), CASES["B01"][2])


def test_blank_record_is_a_malformed_row():
    """NB27 (ii): a blank line is data row 3 with 0 fields; it leaves every plot's adjacency unresolved."""
    a = audit(contract(), csv_(row("S1", A), row("S1", B), "", row("S1", C)))
    assert_case(a, dict(
        exit=1, checks=expect(row_structure="FAIL", row_identity="NOT_RUN", row_date="NOT_RUN",
                              row_status="NOT_RUN", plot_adjacency="INCONCLUSIVE"),
        disp={"ACCEPTED_VISIT": 3, "MALFORMED_ROW": 1},
        edges=[edge("S1", 1, A, B, 366, "UNRESOLVED_ADJACENCY"), edge("S1", 2, B, C, 365, "UNRESOLVED_ADJACENCY")],
        part={"UNRESOLVED_PARTICIPANT": 3}))
    assert a.ledgers.rows[2].field_count == 0 and a.ledgers.rows[2].values == {}


def test_four_visit_counterexample_passes_counts_but_fails_reconciliation():
    """Swapping the middle visits gives A-C, B-C, B-D: same edge count and endpoint degrees as
    A-B, B-C, C-D. Counts cannot tell them apart; exact endpoint checks can."""
    a = audit(contract(), csv_(row("S1", A), row("S1", B), row("S1", C), row("S1", D)))
    good = a.ledgers
    assert [(e.earlier, e.later, e.days) for e in good.edges] == [(A, B, 366), (B, C, 365), (C, D, 365)]
    assert reconcile.failures(good) == []
    e1, e2, e3 = good.edges
    # A-C 2019-03-01 to 2021-03-01 is 366 + 365 = 731 days; B-D 2020-03-01 to 2022-03-01 is 365 + 365 = 730
    swapped = (replace(e1, later=C, later_rows=(3,), days=731), e2,
               replace(e3, earlier=B, earlier_rows=(2,), days=730))
    assert reconcile.failures(replace(good, edges=swapped)) == [  # only adjacency is wrong; R1-R11 all hold
        "Structure: an edge skips a non-missed position.",
        "Structure: the edges are not exactly the consecutive non-missed positions of each plot."]


def _tamper_rows(l):
    return replace(l, rows=(l.rows[0], replace(l.rows[1], number=1), *l.rows[2:]))


def _tamper_edge(l, i, **changes):
    edges = list(l.edges)
    edges[i] = replace(edges[i], **changes)
    return replace(l, edges=tuple(edges))


def _tamper_visit(l, i, **changes):
    visits = list(l.visits)
    visits[i] = replace(visits[i], **changes)
    return replace(l, visits=tuple(visits))


def _every(l, visits=None, edges=None, plots=None):
    """The changes applied to every visit, edge or plot record. Edge references and the prepared sequence follow a
    changed edge plot_ref, so nothing else becomes inconsistent."""
    changed = {}
    if visits:
        changed["visits"] = tuple(replace(v, **visits) for v in l.visits)
    if edges:
        changed["edges"] = tuple(replace(e, **edges, ref=f"{edges.get('plot_ref', e.plot_ref)}#{e.ordinal}")
                                 for e in l.edges)
        changed["prepared"] = tuple(e.ref for e in changed["edges"] if e.decision == "RETAINED")
    if plots:
        changed["plots"] = tuple(replace(p, **plots) for p in l.plots)
    return replace(l, **changed)


MOVED = dict(namespace="SYN-INV-2", plot_ref=pref("S1", "SYN-INV-2"))  # S1 in a namespace never declared


@pytest.mark.parametrize("tamper, message", [
    (_tamper_rows, "Structure: the row ledger does not hold each data row exactly once."),
    (lambda l: _tamper_visit(l, 0, rows=(1, 2)), "Structure: visit keys do not hold each key-computable row exactly once."),
    (lambda l: _tamper_edge(l, 0, earlier_rows=(3,)), "Structure: an edge endpoint is not a non-missed position of its plot."),
    (lambda l: _tamper_edge(l, 0, earlier=B, later=A, earlier_rows=(2,), later_rows=(1,)),
     "Structure: an edge is not in date order."),
    (lambda l: _tamper_edge(l, 1, missed=0), "Structure: an edge's count of missed positions is wrong."),
    (lambda l: _tamper_edge(l, 0, days=365), "Structure: an edge's elapsed days are wrong."),
    (lambda l: _tamper_edge(_tamper_edge(l, 0, ordinal=2), 1, ordinal=1),
     "Structure: edge ordinals or references do not follow date order."),
    (lambda l: _tamper_visit(l, 0, participation="NO_EDGE"),
     "Structure: a participation class does not match the visit's edges."),
    (lambda l: _tamper_visit(l, 1, position="EXCLUDED"), "Structure: a position type does not match its rows."),
    # rows 1 and 2 trade visit keys, with the edges following, so only membership by value is wrong
    (lambda l: _tamper_edge(_tamper_edge(_tamper_visit(_tamper_visit(l, 0, rows=(2,)), 1, rows=(1,)),
                                         0, earlier_rows=(2,), later_rows=(1,)), 1, earlier_rows=(1,)),
     "Structure: a visit key holds a row whose values give a different key."),
    (lambda l: _tamper_edge(l, 1, decision="EXCLUDED_INTERVAL"), "Identity R7 does not hold."),
    (lambda l: replace(l, prepared=()), "Identity R9 does not hold."),
    # SD-3, declared mode: no row value holds the namespace. Visit keys and edges move to an undeclared namespace,
    # so only the plot records differ; with the plot record moved too, only the namespace record differs.
    (lambda l: _every(l, visits=MOVED, edges=MOVED), "Structure: a visit key is not of a plot in the plot ledger."),
    (lambda l: _every(l, visits=MOVED, edges=MOVED, plots=dict(namespace=MOVED["namespace"], ref=MOVED["plot_ref"])),
     "Structure: a plot record's namespace has no namespace record."),
    # SD-4: another plot's reference (section 7.3), used consistently in every edge, every visit key or the plot record
    (lambda l: _every(l, edges=dict(plot_ref=pref("S2"))),
     "Structure: a plot reference is not the one its namespace and plot_id give."),
    (lambda l: _every(l, visits=dict(plot_ref=pref("S2"))),
     "Structure: a plot reference is not the one its namespace and plot_id give."),
    (lambda l: _every(l, plots=dict(ref=pref("S2"))),
     "Structure: a plot reference is not the one its namespace and plot_id give."),
])
def test_reconciliation_detects_each_kind_of_ledger_defect(tamper, message):
    """NB01 (break) ledgers: A-B RETAINED, then B-C across one MISSED position. Each tamper breaks one property."""
    good = audit(*CASES["NB01-break"][:2]).ledgers
    assert reconcile.failures(good) == []
    assert message in reconcile.failures(tamper(good))


def test_swapped_pairing_inside_the_audit_is_a_reported_defect(monkeypatch):
    real = decide.form_edges

    def swapped(positions):
        edges = real(positions)
        if len(edges) == 3:  # A-B, B-C, C-D -> A-C, B-C, B-D
            (a, b), (_, c), (_, d) = edges
            return [(a, c), (b, c), (b, d)]
        return edges
    monkeypatch.setattr(decide, "form_edges", swapped)
    a = audit(contract(), csv_(row("S1", A), row("S1", B), row("S1", C), row("S1", D)))
    assert a.check("ledger-reconciliation").status == "ERROR" and a.exit_code == 3
    assert a.ledgers is None and a.export is None


def test_injected_check_fault_b20(monkeypatch):
    """B20's fault variant: plot-adjacency raises while key-unique still FAILs, so 3 > 1."""
    def boom(_run):
        raise RuntimeError("QZX-PLOT-ZQX")
    monkeypatch.setattr(decide, "plot_adjacency", boom)
    a = audit(*CASES["B20"][:2])
    assert statuses(a) == expect(key_unique="FAIL", plot_adjacency="ERROR", pair_comparability="INCONCLUSIVE",
                                 ledger_reconciliation="NOT_RUN")
    assert a.exit_code == 3 and a.outcome == "BLOCKED"
    assert a.check("ledger-reconciliation").rationale == "Not run because check plot-adjacency reported ERROR."
    assert a.ledgers is None and a.export is None
    # V, review-only and E are not computed at exit 3 (F1): no figure, not a 0 that could be false
    assert a.pending_edges is None and a.review_only_edges is None and a.exploratory_edges is None
    # spec section 7: an ERROR's evidence is fixed text plus the exception class name, as in Phase 1
    assert a.check("plot-adjacency").evidence == ("RuntimeError (message not shown)",)
    assert all(not c.units and not c.requires_human_review for c in a.checks)
    assert all(not c.evidence for c in a.checks if c.status != "ERROR")
    # section 8: no unit counts, so a rationale is kept only for ERROR and "Not run because" (F2)
    for c in a.checks:
        if c.status != "ERROR" and not c.rationale.startswith("Not run because"):
            assert c.rationale == pairing.HIDDEN, c.check_id
    assert not any("Units:" in c.rationale for c in a.checks)
    assert "QZX" not in repr(a)


def test_exit_3_withholds_v_even_when_edges_awaited_review(monkeypatch):
    """NB20 with an injected fault: two edges were evaluated as awaiting review, yet nothing is reported (F1)."""
    def boom(_run):
        raise RuntimeError("QZX-PLOT-ZQX")
    monkeypatch.setattr(decide, "plot_adjacency", boom)
    a = audit(*CASES["NB20"][:2])
    assert a.exit_code == 3 and a.pending_edges is None and a.review_only_edges is None


@pytest.mark.parametrize("bad", [({"P-0": None}, False), ({"P-0": "MAYBE"}, False), None])
def test_invalid_unit_result_is_an_error_not_a_pass(monkeypatch, bad):
    """Spec section 7: a check that returns an invalid result reports ERROR, never NOT_APPLICABLE or PASS."""
    monkeypatch.setattr(decide, "plot_adjacency", lambda run: bad)
    a = audit(*CASES["B01"][:2])
    assert a.check("plot-adjacency").status == "ERROR" and a.exit_code == 3


@pytest.mark.parametrize("bad", [None, "PASS"])
def test_invalid_step_result_is_an_error_and_never_escapes(monkeypatch, bad):
    monkeypatch.setitem(pairing.STEPS, "file-hash", lambda s: bad)
    a = audit(*CASES["B01"][:2])
    assert a.check("file-hash").status == "ERROR" and a.exit_code == 3
    assert a.check("file-hash").evidence == (f"{'TypeError'} (message not shown)",)


def test_fault_on_one_edge_is_a_run_failure(monkeypatch):
    """NB43: pair-comparability raises on S1#2 only; the message never reaches the result."""
    real = decide.comparability_unit

    def faulty(run, e):
        if e.ordinal == 2:
            raise RuntimeError("QZX-PLOT-ZQX")
        return real(run, e)
    monkeypatch.setattr(decide, "comparability_unit", faulty)
    a = audit(*CASES["B01"][:2])
    assert statuses(a) == expect(pair_comparability="ERROR", ledger_reconciliation="NOT_RUN")
    assert a.exit_code == 3 and "RuntimeError" in a.check("pair-comparability").rationale
    assert a.check("pair-comparability").evidence == ("RuntimeError (message not shown)",)
    assert "QZX" not in repr(a) and a.ledgers is None


def test_precedence_3_1_4_0():
    """B20 and its variants complete the order 3 > 1 > 4 > 0 (exit 3 is tested with an injected fault)."""
    assert [audit(*CASES[n][:2]).exit_code for n in ("B20", "B20-dup-removed", "B20-dup-removed-syn")] == [1, 4, 0]


def test_audit_takes_bytes_only():
    with pytest.raises(TypeError):
        audit(contract().decode(), csv_(*B01_ROWS))


def test_check_matrix_is_fixed_in_the_core():
    assert len(pairing.CHECKS) == 19
    assert [n for n, req, _ in pairing.CHECKS if req == "advisory"] == ["pair-interval-range"]
    a = audit(*CASES["B01"][:2])
    assert [c.check_id for c in a.checks] == [f"remeasurement-pairing.{n}" for n in NAMES]
    assert {c.check_version for c in a.checks} == {"1"}


def test_not_registered_as_a_method():
    from ecoscience import registry
    assert registry.METHOD_CHECK_IDS == frozenset()


def test_out_of_range_records_direction_with_inclusive_bounds():
    directions = lambda name: [e.direction for e in audit(*CASES[name][:2]).ledgers.edges]  # noqa: E731
    assert directions("B18a-warn") == ["above"]          # 731 > 400
    assert directions("B18b") == [None, "below"]         # 366 inside (365, 366]; 365 is the exclusive minimum
    assert directions("NB08-warn") == ["below", None, None, "above"]
    assert directions("B01") == [None, None]             # no range declared


def test_zero_pair_audits_state_the_reason():
    """A complete audit can retain nothing at exit 0. The reason is stated; it is never zero change."""
    assert audit(*CASES["B05"][:2]).zero_pairs_reason.startswith("No candidate edges")
    assert audit(*CASES["NB32"][:2]).zero_pairs_reason.startswith("No candidate edges")
    b03 = audit(*CASES["B03"][:2]).zero_pairs_reason
    assert "EXCLUDED_ENDPOINT 2" in b03 and "not an absence of change" in b03
    assert audit(*CASES["B01"][:2]).zero_pairs_reason is None
    assert audit(*CASES["B11"][:2]).zero_pairs_reason is None  # header only: exit 4, not a completed zero-pair audit


def test_offline_example_runs_and_prints_no_raw_values():
    proc = subprocess.run([sys.executable, "examples/pair_audit_demo.py"], cwd=REPO, capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    for line in ("B01: NO_BLOCKING_FINDINGS, exit 0", "checks: PASS 17, NOT_APPLICABLE 2",
                 "plot 1 edge 1: 366 days, RETAINED, flags: history-not-recorded",
                 "plot 1 edge 2: 365 days, RETAINED, flags: history-not-recorded",
                 "V 0, E 0, retained-pair export eligible: 2 pairs",
                 "B02: UNRESOLVED, exit 4", "checks: INCONCLUSIVE 1, PASS 16, NOT_APPLICABLE 2",
                 "plot 1 edge 1: 366 days, RETAINED (exploratory), flags: history-not-recorded",
                 "plot 1 edge 2: 365 days, UNRESOLVED_COMPARABILITY, flags: history-not-recorded",
                 "V 0, E 1, retained-pair export withheld",
                 "NB20: UNRESOLVED, exit 4", "V 2, E 0, retained-pair export withheld"):
        assert line in out, line
    for raw in ("S1", "SYN-", "STP-", "2019", "2020", "2021", "P-", "N-", "#"):
        assert raw not in out, raw


@pytest.mark.parametrize("name, reason", [
    ("BLANK-EVIDENCE", "missing evidence"),  # brief: whitespace-only CSV evidence is missing, not a code
    ("B14", "missing evidence"),
    ("UNSUPPORTED-DATA-CODE", "an evidence code the protocol does not define"),
    ("B15", "unexplained change"),
    ("NB20", "comparability 1 covers this transition but awaits review"),
    ("NB18", "comparability 1 has this transition but does not apply (period)"),
    ("NB19", "comparability 1 has this transition but does not apply (namespace)"),
    ("SCOPE-PLOT-OTHER", "comparability 1 has this transition but does not apply (plot)"),  # CP-1
    ("ABSENT-EVIDENCE-COLUMN", "missing evidence"),  # CP-15
])
def test_unresolved_comparability_names_its_reason(name, reason):
    edges = [e for e in audit(*CASES[name][:2]).ledgers.edges if e.decision == "UNRESOLVED_COMPARABILITY"]
    assert edges and all(any(reason in text for rule, text in e.conditions if rule == 9) for e in edges)


# --- determination, plot, edge and visit records for the review findings (hand-derived) ---------------------

def records(a):
    """Determination records as (kind, index, basis, applies, consulted, pending, relied_on, unused)."""
    return [(d.kind, d.index, d.basis, d.applies, d.consulted, d.pending, d.relied_on, d.unused)
            for d in a.ledgers.determinations]


def rules(e):
    return [rule for rule, _ in e.conditions]


_COMP_1 = ("comparability", 1, "synthetic assumption", 1)
_SAME_PLOT = [(*_COMP_1, 0, 0, {}, False),
              ("identity", 1, "synthetic assumption", 2, 1, 0, {"BLOCKED_IDENTITY": 1}, False)]
_AWAITING = [(*_COMP_1, 1, 0, {}, False), ("identity", 1, "awaiting review", 2, 1, 1, {}, False)]


@pytest.mark.parametrize("name, expected", [
    ("B12b", [(*_COMP_1, 1, 0, {"RETAINED": 1}, False),
              ("identity", 1, "synthetic assumption", 2, 1, 0, {"RETAINED": 1}, False)]),
    ("B12c", _SAME_PLOT), ("B25", _SAME_PLOT),
    ("B12b-pending", _AWAITING), ("B12c-pending", _AWAITING), ("B25-pending", _AWAITING),
])
def test_identity_determination_records(name, expected):
    """FX-1: each identity determination applies to its two known plots, admissible or not, and the namespace's
    variant unit consults it. Comparability 1 applies to the one edge whatever its decision, but only an evaluated
    edge consults it. A pending claim is recorded as pending and decides nothing."""
    assert records(audit(*CASES[name][:2])) == expected


def test_each_missed_position_inside_an_edge_is_named():
    """FX-2: two MISSED positions inside one edge give one rule-4 condition each, naming the position type and its
    visit key (rows 2 and 3 in either row order)."""
    for data, ends in ((csv_(*TWO_MISSED_ROWS), ((1,), (4,))), (csv_(*reversed(TWO_MISSED_ROWS)), ((4,), (1,)))):
        [e] = audit(contract(), data).ledgers.edges
        named = sorted(n for rule, text in e.conditions for n in range(1, 5)
                       if rule == 4 and "MISSED" in text and f"{pref('S1')} row {n}" in text)
        assert ((e.earlier_rows, e.later_rows), rules(e), named) == (ends, [4, 4], [2, 3])


@pytest.mark.parametrize("name, expected_rules, pending", [
    ("RULE1-PENDING-DISTINCT", [1, 8], ()), ("RULE3-PENDING-DISTINCT", [3, 8], ()),
    ("RULE4-PENDING-DISTINCT", [4, 8], ()), ("RULE3-PENDING-SAME-PLOT", [3, 8], ()),
    ("RULE4-PENDING-SAME-PLOT", [4, 8], ()),
    ("RULE4-BRIDGE-PENDING-DISTINCT", [8], ("identity 1",)),  # control: an evaluated edge needs the claim
])
def test_rules_1_to_4_record_no_pending_requirement(name, expected_rules, pending):
    """FX-3, CP-3: the pending identity claim holds as a rule-8 condition, but an edge settled by rules 1-4 records
    no pending requirement and relies on nothing."""
    a = audit(*CASES[name][:2])
    [e] = a.ledgers.edges
    assert (rules(e), e.relies_on, e.pending, e.review_only) == (expected_rules, (), pending, bool(pending))
    assert [(d.kind, d.pending) for d in a.ledgers.determinations] == [("comparability", 0), ("identity", len(pending))]


def test_plot_record_names_a_pending_same_plot_claim():
    """FX-4: a pending same-plot claim naming 0012 and A7 applies, so both plot records name it. Both variant
    groups stay undetermined, so each edge keeps two rule-8 conditions and is not review-only."""
    a = audit(*CASES["CROSS-GROUP-PENDING-SAME-PLOT"][:2])
    g12, g7 = tuple(sorted((pref("0012"), pref("12")))), tuple(sorted((pref("A7"), pref("a07"))))
    assert {p.plot_id: (p.group, p.same_plot) for p in a.ledgers.plots} == {
        "0012": ((g12, "undetermined"), "identity 1"), "12": ((g12, "undetermined"), None),
        "A7": ((g7, "undetermined"), "identity 1"), "a07": ((g7, "undetermined"), None)}
    assert [(rules(e), e.pending, e.review_only) for e in a.ledgers.edges] == [([8, 8], ("identity 1",), False)] * 2
    assert records(a) == [("comparability", 1, "synthetic assumption", 2, 2, 0, {}, False),
                          ("identity", 1, "awaiting review", 2, 1, 2, {}, False)]


def test_plot_records_count_positions_and_edges_per_namespace():
    """RG-3: plot 7 exists in INV-A and INV-B; each record counts its own namespace only."""
    a = audit(*CASES["B13a"][:2])
    assert {(p.namespace, p.plot_id): (p.positions, p.edges) for p in a.ledgers.plots} == {
        ("INV-A", "7"): (2, 1), ("INV-B", "7"): (2, 1)}


@pytest.mark.parametrize("name, expected", [
    ("B06", (1, 0, {}, False)),                     # duplicate rows keep one transition; the edge is not evaluated
    ("B03", (2, 0, {}, False)),                     # two EXCLUDED_ENDPOINT edges
    ("B04-break", (2, 1, {"RETAINED": 1}, False)),  # S2's edge is excluded by the break
    ("B07", (0, 0, {}, True)),                      # a conflict in design_version: no transition
    ("NB36-i", (1, 0, {}, False)), ("NB36-ii", (1, 0, {}, False)),  # only the notes column differs
    ("NB36-iv", (0, 0, {}, True)),
])
def test_comparability_applies_whatever_the_edge_decision(name, expected):
    """RG-3, CP-8: comparability 1 (applies, consulted, relied_on, unused)."""
    [d] = audit(*CASES[name][:2]).ledgers.determinations
    assert (d.applies, d.consulted, d.relied_on, d.unused) == expected


def test_only_the_determination_in_scope_decides_nb16_ii():
    """CP-8: comparability 1 is for another measurement, so both edges rely on comparability 2."""
    a = audit(*CASES["NB16-ii"][:2])
    assert [e.relies_on for e in a.ledgers.edges] == [("comparability 2",)] * 2
    assert [(d.index, d.applies, d.consulted, d.relied_on, d.unused) for d in a.ledgers.determinations] == [
        (1, 0, 0, {}, True), (2, 2, 2, {"RETAINED": 2}, False)]


def test_exclusion_evidence_is_kept_when_other_pairs_are_retained():
    """CP-7: S1 is retained and S2 excluded by comparability 2 in the same run."""
    a = audit(*CASES["RETAINED-AND-INCOMPATIBLE"][:2])
    assert {e.plot_id: (e.decision, e.relies_on) for e in a.ledgers.edges} == {
        "S1": ("RETAINED", ("comparability 1",)), "S2": ("EXCLUDED_INCOMPATIBLE", ("comparability 2",))}
    assert [d.relied_on for d in a.ledgers.determinations] == [{"RETAINED": 1}, {"EXCLUDED_INCOMPATIBLE": 1}]
    assert a.export == (f"{pref('S1')}#1",)


def test_a_determination_scoped_to_another_plot_decides_nothing():
    """CP-1: comparability 1 is scoped to plot S2 only, so S1's edges neither consult nor rely on it."""
    a = audit(*CASES["SCOPE-PLOT-OTHER"][:2])
    assert records(a) == [("comparability", 1, "synthetic assumption", 0, 0, 0, {}, True)]
    assert all(e.relies_on == () for e in a.ledgers.edges) and a.export is None
    assert not any(c.requires_human_review for c in a.checks)


def test_reconciliation_checks_multi_row_keys_and_namespaces():
    """RG-4: a key with two rows is BLOCKED whatever it is labelled; in column mode a row belongs to the key of its
    own inventory_id, so trading rows between plot 7's same-day keys in INV-A and INV-B is a defect."""
    b06 = audit(*CASES["B06"][:2]).ledgers
    assert reconcile.failures(b06) == []
    i = next(i for i, v in enumerate(b06.visits) if v.rows == (1, 2))
    assert "Structure: a position type does not match its rows." in \
        reconcile.failures(_tamper_visit(b06, i, position="EXCLUDED"))
    b13 = audit(*CASES["B13-same-day"][:2]).ledgers
    assert reconcile.failures(b13) == []
    j, k = (next(n for n, v in enumerate(b13.visits) if v.namespace == ns) for ns in ("INV-A", "INV-B"))
    assert "Structure: a visit key holds a row whose values give a different key." in \
        reconcile.failures(_tamper_visit(_tamper_visit(b13, j, rows=(2,)), k, rows=(1,)))


def test_an_error_in_the_advisory_check_still_blocks(monkeypatch):
    """CP-2: B18b with pair-interval-range raising. The check is advisory, but an ERROR gives exit 3."""
    def boom(_run):
        raise RuntimeError("QZX-RANGE-ZQX")
    monkeypatch.setattr(decide, "pair_interval_range", boom)
    a = audit(*CASES["B18b"][:2])
    assert statuses(a) == expect(pair_interval_range="ERROR", ledger_reconciliation="NOT_RUN")
    assert a.check("pair-interval-range").requirement == "advisory"
    assert (a.exit_code, a.outcome) == (3, "BLOCKED")
    assert a.check("pair-interval-range").evidence == ("RuntimeError (message not shown)",)
    assert a.ledgers is None and a.export is None and a.pending_edges is None
    assert "QZX" not in repr(a)


@pytest.mark.parametrize("name, expected", [
    ("NB03-break", {("S1", 1): [4, 7]}),
    ("NB02-break", {("S1", 1): [3, 4], ("S1", 2): [3]}),
    ("NB02-bridge", {("S1", 1): [3], ("S1", 2): [3]}),
    ("NB23", {("S1", 1): [7, 9], ("S2", 1): [9]}),
    ("B12c", {("0012", 1): [2, 8]}),
    ("B12c-pending", {("0012", 1): [8, 8]}),  # the pending claim and the undetermined group
    ("NB42", {("S1", 1): [9], ("S1", 2): [4], ("S1", 3): [1]}),
])
def test_every_condition_that_holds_is_kept_in_rule_order(name, expected):
    """CP-4: rules 6 and 9 only on evaluated edges; every other condition that holds, whatever decides the edge."""
    assert {(e.plot_id, e.ordinal): rules(e) for e in audit(*CASES[name][:2]).ledgers.edges} == expected


def test_conditions_plot_reasons_and_row_flags_keep_every_reason():
    """CP-4: the NB03 conditions name their units; NB28 gives S1 both adjacency reasons; a row keeps a flag for
    every other condition that holds."""
    [e] = audit(*CASES["NB03-break"][:2]).ledgers.edges
    (_, missed), (_, adjacency) = e.conditions
    assert f"{pref('S1')} row 2" in missed and pref("S1") in adjacency and "undated" in adjacency
    nb28 = {p.plot_id: p.adjacency_reason for p in audit(*CASES["NB28"][:2]).ledgers.plots}
    assert "undated" in nb28["S1"] and "unattributable" in nb28["S1"]
    assert "undated" not in nb28["S2"] and "unattributable" in nb28["S2"]
    b10 = {p.plot_id: p.adjacency_reason for p in audit(*CASES["B10"][:2]).ledgers.plots}
    assert "undated" in b10["S1"] and "unattributable" not in b10["S1"] and b10["S2"] is None
    dup = audit(*CASES["DUP-STATUS-INVALID"][:2]).ledgers.rows
    assert [(r.disposition, r.flags) for r in dup] == [("DUPLICATE_EXACT", ("STATUS_INVALID",))] * 2 + \
        [("ACCEPTED_VISIT", ())]
    flagged = audit(*CASES["ROW-FLAGS"][:2]).ledgers.rows[2]
    assert (flagged.disposition, set(flagged.flags)) == ("IDENTITY_INVALID", {"DATE_INVALID", "STATUS_INVALID"})


@pytest.mark.parametrize("name, expected", [
    ("B03-range", {("S1", 1): ("NOT_APPLICABLE", None), ("S1", 2): ("NOT_APPLICABLE", None)}),
    ("B04-break-range", {("S1", 1): ("FAIL", "above"), ("S2", 1): ("NOT_APPLICABLE", None)}),
    ("B06-range", {("S1", 1): ("NOT_RUN", None)}),
    ("NB07-warn", {("S1", 1): ("FAIL", "above"), ("S1", 2): ("PASS", None)}),  # CP-11
])
def test_interval_status_follows_the_decision_and_the_bounds(name, expected):
    """CP-10, CP-11: per edge (interval status, direction)."""
    a = audit(*CASES[name][:2])
    assert {(e.plot_id, e.ordinal): (str(e.interval), e.direction) for e in a.ledgers.edges} == expected


@pytest.mark.parametrize("name, expected", [
    ("NB41-i", {A: "RETAINED_PARTICIPANT", B: "RETAINED_PARTICIPANT", C: "none"}),     # RETAINED over BLOCKED
    ("NB41-ii", {A: "UNRESOLVED_PARTICIPANT", B: "UNRESOLVED_PARTICIPANT", C: "none"}),  # UNRESOLVED over BLOCKED
    ("NB42", {A: "UNRESOLVED_PARTICIPANT", B: "UNRESOLVED_PARTICIPANT", "2020-09-01": "none",
              C: "EXCLUDED_PARTICIPANT", D: "none"}),  # UNRESOLVED over EXCLUDED at B, EXCLUDED over BLOCKED at C
])
def test_participation_takes_the_best_decision_among_the_visit_edges(name, expected):
    """CP-13"""
    assert {v.date: v.participation for v in audit(*CASES[name][:2]).ledgers.visits} == expected


def test_retained_participants_are_exploratory_only_outside_exit_0():
    """CP-14"""
    for name, marked in (("B02", {A, B}), ("NB41-i", {A, B}), ("B01", set())):
        assert {v.date for v in audit(*CASES[name][:2]).ledgers.visits if v.exploratory} == marked, name


def test_absorbed_record_gets_the_profile_message():
    """CP-16: in NB37-iii the open quote of row 1 absorbs row 2; the profile message is given, as for NB37-iv."""
    parse = audit(*CASES["NB37-iii"][:2]).check("file-parse")
    assert parse.rationale.startswith("Data row 1 has a line break inside a field.")
    assert "one physical line per record" in parse.rationale
    assert not any(raw in repr(parse) for raw in ("lean", "north", "fine"))
