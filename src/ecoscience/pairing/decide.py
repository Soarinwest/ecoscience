"""Decision logic of the pair audit (method spec S1-S4 and sections 6-6.3, as amended for ECO-P2-001).

Each check function takes the run state, records what later checks need, and returns its per-unit statuses
(label -> Status, in canonical order) and whether any unit relies on a determination. `assemble` then decides
the edges and builds the five ledgers. Nothing here reads files, imports contributed code or decides the exit.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from ecoscience.pairing.parse import COLUMNS, EVIDENCE, has_control, namespaces, normal_form, supported_codes
from ecoscience.results import Status

DISPOSITIONS = ("MALFORMED_ROW", "IDENTITY_INVALID", "DATE_MISSING", "DATE_INVALID", "DUPLICATE_EXACT",
                "KEY_CONFLICT", "STATUS_INVALID", "EXCLUDED_BY_STATUS", "MISSED_OCCASION", "ACCEPTED_VISIT")
BY_STATUS = {"measured": ("ACCEPTED_VISIT", "ENDPOINT"), "not_measured": ("MISSED_OCCASION", "MISSED"),
             "excluded": ("EXCLUDED_BY_STATUS", "EXCLUDED")}
# Option A: rule 5 (EXCLUDED_INTERVAL) is reserved and never emitted; the interval range is advisory only.
DECISIONS = {1: "BLOCKED_ENDPOINT", 2: "BLOCKED_IDENTITY", 3: "EXCLUDED_ENDPOINT", 4: "EXCLUDED_MISSED_OCCASION",
             6: "EXCLUDED_INCOMPATIBLE", 7: "UNRESOLVED_ADJACENCY", 8: "UNRESOLVED_IDENTITY",
             9: "UNRESOLVED_COMPARABILITY", 10: "RETAINED"}
CLASSES = ("RETAINED_PARTICIPANT", "UNRESOLVED_PARTICIPANT", "EXCLUDED_PARTICIPANT", "BLOCKED_PARTICIPANT",
           "NO_EDGE")
DATE = re.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}")


def plot_ref(namespace: str, plot_id: str) -> str:
    return "P-" + hashlib.sha256(f"{namespace}\u001f{plot_id}".encode()).hexdigest()[:16]


def namespace_ref(namespace: str) -> str:
    return "N-" + hashlib.sha256(namespace.encode()).hexdigest()[:16]


def admissible(det: dict) -> bool:
    """A recorded review, or an explicit synthetic assumption (never a review). Anything else awaits review."""
    return det["review"]["status"] == "reviewed" or det.get("synthetic_assumption") is True


def basis(det: dict) -> str:
    if det["review"]["status"] == "reviewed":
        return "reviewed"
    return "synthetic assumption" if det.get("synthetic_assumption") is True else "awaiting review"


# --- ledgers (in memory; they hold raw identifiers and dates, so they stay local) ----------------------------

@dataclass(frozen=True)
class Row:
    number: int           # 1-based record number after the header
    field_count: int
    values: dict          # raw text of each section 4.1 column the file has; empty for a MALFORMED_ROW
    other_columns: tuple  # other columns by position only ("column 9"); their names and values are not kept
    disposition: str
    flags: tuple          # every other disposition condition 1-7 that holds
    group: tuple          # the row numbers of its visit key, for a multi-row key; otherwise ()
    differing: tuple      # KEY_CONFLICT: differing columns, by section 4.1 name or by position
    statuses: dict        # row check -> Status


@dataclass(frozen=True)
class Visit:
    namespace: str
    plot_id: str
    plot_ref: str
    date: str
    position: str         # ENDPOINT, MISSED, EXCLUDED or BLOCKED
    rows: tuple
    key_status: Status
    participation: str    # a CLASSES entry for an ENDPOINT, otherwise "none"
    exploratory: bool = False


@dataclass(frozen=True)
class Namespace:
    ref: str
    namespace: str
    groups: tuple          # (member plot refs, state) per variant group
    determinations: tuple  # positions of the identity determinations that apply here
    status: Status


@dataclass(frozen=True)
class Plot:
    ref: str
    namespace_ref: str
    namespace: str
    plot_id: str
    group: tuple | None    # (member plot refs, "undetermined" or "distinct") for a variant-group member
    same_plot: str | None  # the applicable same-plot determination that names it, e.g. "identity 1"
    adjacency: Status
    adjacency_reason: str | None
    positions: int
    edges: int


@dataclass(frozen=True)
class Edge:
    ref: str
    plot_ref: str
    namespace: str
    plot_id: str
    ordinal: int
    earlier: str
    later: str
    earlier_rows: tuple
    later_rows: tuple
    days: int
    missed: int
    decision: str
    rule: int
    interval: Status
    comparability: Status
    direction: str | None  # "below" or "above" when pair-interval-range is FAIL
    conditions: tuple      # (rule, text) for every condition of rules 1-9 that holds, in rule order
    flags: tuple
    relies_on: tuple       # determinations that decide the edge
    pending: tuple         # determinations awaiting review that the edge's evaluation needed
    review_only: bool      # UNRESOLVED, and every condition is a determination awaiting review
    exploratory: bool = False


@dataclass(frozen=True)
class Determination:
    kind: str              # "comparability" or "identity"
    index: int             # 1-based position in its contract list
    basis: str             # "reviewed", "synthetic assumption" (never a review) or "awaiting review"
    applies: int           # edges (comparability) or plots (identity) it applies to
    consulted: int         # check units that consulted it
    pending: int           # edges that recorded it as awaiting review
    relied_on: dict        # decision -> edges it decides
    unused: bool
    content: dict          # the full contract entry, including rationale, recorded_by and review


@dataclass(frozen=True)
class Ledgers:
    data_rows: int
    rows: tuple
    visits: tuple
    namespaces: tuple
    plots: tuple
    edges: tuple
    determinations: tuple
    prepared: tuple        # RETAINED edge references prepared for the retained-pairs table


# --- run state -----------------------------------------------------------------------------------------------

@dataclass
class _Row:
    number: int
    fields: list
    values: dict | None = None  # every header column, for a well-formed row
    namespace: str | None = None  # set when row-identity passes
    day: date | None = None       # set when row-date passes
    conditions: list = field(default_factory=list)
    statuses: dict = field(default_factory=dict)
    group: tuple = ()
    differing: tuple = ()
    disposition: str = ""


@dataclass
class _Position:
    namespace: str
    plot_id: str
    date: str
    day: date
    rows: list
    type: str

    @property
    def numbers(self) -> tuple:
        return tuple(r.number for r in self.rows)

    def label(self) -> str:
        return f"{plot_ref(self.namespace, self.plot_id)} row{'s' if len(self.rows) > 1 else ''} " + \
            ", ".join(map(str, self.numbers))


@dataclass
class _Edge:
    namespace: str
    plot_id: str
    ordinal: int
    earlier: _Position
    later: _Position
    missed: int
    interval: Status | None = None
    direction: str | None = None
    comparability: Status | None = None
    reason: str = ""
    consulted: int | None = None  # comparability determination consulted, admissible or awaiting review
    awaiting: bool = False

    @property
    def ref(self) -> str:
        return f"{plot_ref(self.namespace, self.plot_id)}#{self.ordinal}"

    @property
    def days(self) -> int:
        return (self.later.day - self.earlier.day).days


@dataclass
class Run:
    contract: dict
    header: list
    records: list
    rows: dict = field(default_factory=dict)
    positions: dict = field(default_factory=dict)     # (namespace, plot_id) -> positions in date order
    edges: list = field(default_factory=list)
    identity: dict = field(default_factory=dict)      # (namespace, plot_id) -> identity state
    applies: dict = field(default_factory=dict)       # identity determination position -> plots it applies to
    groups: dict = field(default_factory=dict)        # namespace -> variant groups
    variants: dict = field(default_factory=dict)      # namespace -> Status
    adjacency: dict = field(default_factory=dict)     # (namespace, plot_id) -> reason, or None when resolved

    @property
    def comparability(self) -> list:
        return self.contract.get("comparability", {}).get("determinations", [])


def _known(run) -> dict:
    """Known plots: plots of rows that are neither MALFORMED_ROW nor IDENTITY_INVALID (S3)."""
    known = defaultdict(set)
    for r in run.rows.values():
        if r.namespace is not None:
            known[r.namespace].add(r.values["plot_id"])
    return known


# --- row checks ----------------------------------------------------------------------------------------------

def _row_units(run, name, test):
    units = {}
    for r in run.rows.values():
        status = Status.NOT_RUN if r.values is None and name != "row-structure" else \
            Status.PASS if test(r) else Status.FAIL
        r.statuses[name] = units[f"row {r.number}"] = status
    return units, False


def row_structure(run):
    width = len(run.header)
    for n, fields in enumerate(run.records, 1):
        r = run.rows[n] = _Row(n, fields)
        if len(fields) == width:
            r.values = dict(zip(run.header, fields))
        else:
            r.conditions.append("MALFORMED_ROW")
    return _row_units(run, "row-structure", lambda r: r.values is not None)


def row_identity(run):
    inventory, allowed = run.contract["inventory"], namespaces(run.contract)

    def test(r):
        plot = r.values["plot_id"]
        ns = r.values.get("inventory_id", inventory.get("namespace")) if "namespace" in inventory \
            else r.values["inventory_id"]
        if plot and not plot.isspace() and not has_control(plot) and ns in allowed:
            r.namespace = ns
            return True
        r.conditions.append("IDENTITY_INVALID")
        return False
    return _row_units(run, "row-identity", test)


def row_date(run):
    def test(r):
        text = r.values["visit_date"]
        try:
            r.day = date.fromisoformat(text) if DATE.fullmatch(text) else None
        except ValueError:  # not a real date in the proleptic Gregorian calendar, years 1 to 9999
            r.day = None
        if r.day is None:
            r.conditions.append("DATE_MISSING" if text == "" or text.isspace() else "DATE_INVALID")
        return r.day is not None
    return _row_units(run, "row-date", test)


def row_status(run):
    def test(r):
        if r.values["visit_status"] in BY_STATUS:
            return True
        r.conditions.append("STATUS_INVALID")
        return False
    return _row_units(run, "row-status", test)


# --- keys, positions and edges -------------------------------------------------------------------------------

def form_edges(positions):
    """Candidate edges: each two consecutive non-MISSED positions of one plot, in date order (S1)."""
    ends = [p for p in positions if p.type != "MISSED"]
    return list(zip(ends, ends[1:]))


def key_unique(run):
    groups = defaultdict(list)
    for r in run.rows.values():
        if r.namespace is not None and r.day is not None:  # key-computable
            groups[(r.namespace, r.values["plot_id"], r.values["visit_date"])].append(r)
    units = {}
    for (ns, plot, day), rows in sorted(groups.items(), key=lambda kv: (plot_ref(*kv[0][:2]), kv[0][2])):
        if len(rows) > 1:  # compared on every header column as exact text
            differing = tuple(name if name in COLUMNS else f"column {i}" for i, name in enumerate(run.header, 1)
                              if len({r.fields[i - 1] for r in rows}) > 1)
            for r in rows:
                r.conditions.append("KEY_CONFLICT" if differing else "DUPLICATE_EXACT")
                r.group, r.differing = tuple(x.number for x in rows), differing
        status = rows[0].values["visit_status"]
        kind = BY_STATUS[status][1] if len(rows) == 1 and status in BY_STATUS else "BLOCKED"
        position = _Position(ns, plot, day, rows[0].day, rows, kind)
        run.positions.setdefault((ns, plot), []).append(position)
        units[position.label()] = Status.PASS if len(rows) == 1 else Status.FAIL
    for r in run.rows.values():
        r.conditions.sort(key=DISPOSITIONS.index)
        r.disposition = r.conditions[0] if r.conditions else BY_STATUS[r.values["visit_status"]][0]
    for (ns, plot), positions in sorted(run.positions.items(), key=lambda kv: plot_ref(*kv[0])):
        positions.sort(key=lambda p: p.day)
        for ordinal, (a, b) in enumerate(form_edges(positions), 1):
            missed = sum(p.type == "MISSED" and a.day < p.day < b.day for p in positions)
            run.edges.append(_Edge(ns, plot, ordinal, a, b, missed))
    return units, False


# --- plot checks ---------------------------------------------------------------------------------------------

def plot_identifier_variants(run):
    known = _known(run)
    for ns, plots in known.items():
        forms = defaultdict(set)
        for p in plots:
            forms[normal_form(p)].add(p)
        run.groups[ns] = [frozenset(g) for g in forms.values() if len(g) > 1]
        for group in run.groups[ns]:
            for p in group:
                run.identity.setdefault((ns, p), {})["group"] = group
    for i, det in enumerate(run.contract.get("identity_determinations", []), 1):
        ns, ids = det["namespace"], det["plot_ids"]
        if det["determination"] == "same-plot":  # applies when two or more named plots are known plots
            named = [p for p in ids if p in known.get(ns, ())]
            run.applies[i] = named if len(named) >= 2 else []
        else:  # distinct: applies to the variant group whose members equal its plot_ids exactly
            run.applies[i] = sorted(ids) if frozenset(ids) in run.groups.get(ns, []) else []
        for p in run.applies[i]:
            run.identity.setdefault((ns, p), {})[det["determination"]] = (i, admissible(det))
    units, review = {}, False
    for ns in sorted(known, key=namespace_ref):
        states = [run.identity.get((ns, p), {}) for p in known[ns]]
        if any(s.get("same-plot", (0, False))[1] for s in states):
            status = Status.FAIL  # an admissible same-plot claim: v0.1 has no merge procedure
        elif any(_undetermined(s) or ("same-plot" in s and not s["same-plot"][1]) for s in states):
            status = Status.INCONCLUSIVE
        else:
            status = Status.PASS
        run.variants[ns] = units[namespace_ref(ns)] = status
        review |= bool(run.groups[ns]) or any(ns == d["namespace"] and run.applies[i] for i, d in
                                              enumerate(run.contract.get("identity_determinations", []), 1))
    return units, review


def _undetermined(state) -> bool:
    """In a variant group that no admissible distinct determination resolves."""
    return "group" in state and not state.get("distinct", (0, False))[1]


def plot_adjacency(run):
    unattributable = any(r.namespace is None for r in run.rows.values())  # MALFORMED_ROW or IDENTITY_INVALID
    undated = {(r.namespace, r.values["plot_id"]) for r in run.rows.values()
               if r.namespace is not None and r.day is None}
    units = {}
    for ns, plots in _known(run).items():
        for p in plots:
            reasons = (["an undated row in the plot"] if (ns, p) in undated else []) + \
                (["an unattributable row in the file"] if unattributable else [])
            run.adjacency[(ns, p)] = " and ".join(reasons) or None
            units[plot_ref(ns, p)] = Status.INCONCLUSIVE if reasons else Status.PASS
    return dict(sorted(units.items())), False


# --- pair checks ---------------------------------------------------------------------------------------------

def _early_rule(run, e) -> int | None:
    """The first of decision rules 1-4 that holds; with None the edge's pair checks are evaluated."""
    if "BLOCKED" in (e.earlier.type, e.later.type):
        return 1
    if run.identity.get((e.namespace, e.plot_id), {}).get("same-plot", (0, False))[1]:
        return 2
    if "EXCLUDED" in (e.earlier.type, e.later.type):
        return 3
    if e.missed and run.contract["pairing_policy"]["documented_missed_occasions"] == "break":
        return 4
    return None


def pair_interval_range(run):
    rng, units = run.contract.get("interval_range"), {}
    for e in run.edges:
        rule = _early_rule(run, e)
        if rng is None or rule in (3, 4):
            e.interval = Status.NOT_APPLICABLE
        elif rule:
            e.interval = Status.NOT_RUN
        else:
            below = e.days < rng["min"] or (e.days == rng["min"] and not rng["min_inclusive"])
            above = e.days > rng["max"] or (e.days == rng["max"] and not rng["max_inclusive"])
            e.direction = "below" if below else "above" if above else None
            e.interval = Status.FAIL if e.direction else Status.PASS
        units[e.ref] = e.interval
    return units, False


def _evidence(position) -> tuple | None:
    """The (design, protocol, layout) values of a position; None when its rows disagree (no transition)."""
    values = {tuple(r.values.get(k, "") for k in EVIDENCE) for r in position.rows}
    return values.pop() if len(values) == 1 else None


def _codes(evidence: dict) -> tuple:
    return tuple(evidence[k] for k in EVIDENCE)


def _outside(run, det, e) -> list[str]:
    """The applies_to dimensions that leave this edge out (proposal 5.3): both visit dates must be in the period."""
    scope, out = det["applies_to"], []
    if run.contract["measurement"] not in scope["measurements"]:
        out.append("measurement")
    if e.namespace not in scope["namespaces"]:
        out.append("namespace")
    if scope["plots"] != "all" and e.plot_id not in scope["plots"]:
        out.append("plot")
    if scope["period"] != "all" and not scope["period"]["start"] <= e.earlier.date <= e.later.date <= \
            scope["period"]["end"]:
        out.append("period")
    return out


def _applying(run, e) -> list[int]:
    transition = (_evidence(e.earlier), _evidence(e.later))
    return [i for i, d in enumerate(run.comparability, 1)
            if (_codes(d["from"]), _codes(d["to"])) == transition and not _outside(run, d, e)]


def comparability_unit(run, e) -> tuple[Status, str, int | None, bool]:
    """S4 for one evaluated edge: status, reason, determination consulted, and whether it awaits review."""
    ends = (_evidence(e.earlier), _evidence(e.later))
    if any(v == "" or v.isspace() for end in ends for v in end):
        return Status.INCONCLUSIVE, "missing evidence", None, False
    codes = supported_codes()
    if any(v not in codes[k] for end in ends for k, v in zip(EVIDENCE, end)):
        return Status.INCONCLUSIVE, "an evidence code the protocol does not define", None, False
    same = [(i, d) for i, d in enumerate(run.comparability, 1) if (_codes(d["from"]), _codes(d["to"])) == ends]
    if not same:
        return Status.INCONCLUSIVE, "unexplained change" if ends[0] != ends[1] else "no recorded determination", \
            None, False
    applying = [(i, d) for i, d in same if not _outside(run, d, e)]
    if not applying:
        return Status.INCONCLUSIVE, "; ".join(f"comparability {i} has this transition but does not apply "
                                              f"({', '.join(_outside(run, d, e))})" for i, d in same), None, False
    [(i, det)] = applying  # contract-consistency's overlap rule leaves at most one; more is a defect (ERROR)
    if not admissible(det):
        return Status.INCONCLUSIVE, f"comparability {i} covers this transition but awaits review", i, True
    return Status.PASS, f"comparability {i} records {det['determination']}", i, False


def pair_comparability(run):
    units, review = {}, False
    for e in run.edges:
        rule = _early_rule(run, e)
        if rule:
            e.comparability = Status.NOT_RUN if rule <= 2 else Status.NOT_APPLICABLE
        else:
            e.comparability, e.reason, e.consulted, e.awaiting = comparability_unit(run, e)
            review |= e.consulted is not None
        units[e.ref] = e.comparability
    return units, review


# --- decisions and ledgers -----------------------------------------------------------------------------------

def _decide(run, e):
    """Decision, conditions (rule, text, awaiting review), flags, reliance and pending positions of one edge."""
    state, pref = run.identity.get((e.namespace, e.plot_id), {}), plot_ref(e.namespace, e.plot_id)
    policy = run.contract["pairing_policy"]["documented_missed_occasions"]
    same_plot, distinct = state.get("same-plot"), state.get("distinct")
    conditions = []
    for p in (e.earlier, e.later):
        if p.type == "BLOCKED":
            why = "key-unique FAIL" if len(p.rows) > 1 else f"row-status FAIL, row {p.rows[0].number}"
            conditions.append((1, f"endpoint {p.label()} is BLOCKED ({why})", False))
    if same_plot and same_plot[1]:
        conditions.append((2, f"plot {pref} is named in applicable same-plot identity {same_plot[0]}", False))
    conditions += [(3, f"endpoint {p.label()} is an EXCLUDED position", False)
                   for p in (e.earlier, e.later) if p.type == "EXCLUDED"]
    if policy == "break":
        conditions += [(4, f"MISSED position {p.label()} lies between the endpoints, policy break", False)
                       for p in run.positions[(e.namespace, e.plot_id)]
                       if p.type == "MISSED" and e.earlier.day < p.day < e.later.day]
    evaluated = not conditions
    det = run.comparability[e.consulted - 1] if e.consulted else None
    if evaluated and e.comparability is Status.PASS and det["determination"] == "incompatible":
        conditions.append((6, f"edge {e.ref}: pair-comparability PASS (comparability {e.consulted} records "
                              "incompatible)", False))
    if run.adjacency[(e.namespace, e.plot_id)]:
        conditions.append((7, f"plot {pref}: plot-adjacency INCONCLUSIVE ({run.adjacency[(e.namespace, e.plot_id)]})",
                           False))
    if _undetermined(state):
        conditions.append((8, f"plot {pref}: undetermined variant group" + (
            f"; identity {distinct[0]} awaits review" if distinct else ""), bool(distinct)))
    if same_plot and not same_plot[1]:
        conditions.append((8, f"plot {pref}: named in same-plot identity {same_plot[0]}, which awaits review", True))
    if evaluated and e.comparability is Status.INCONCLUSIVE:
        conditions.append((9, f"edge {e.ref}: pair-comparability INCONCLUSIVE ({e.reason})", e.awaiting))
    rule = conditions[0][0] if conditions else 10
    decision = DECISIONS[rule]
    flags = ["history-uncertain" if run.adjacency[(e.namespace, e.plot_id)] else "history-not-recorded"] \
        if run.adjacency[(e.namespace, e.plot_id)] or not e.missed else []
    if e.missed and policy == "bridge-and-flag":
        flags.append("bridged-missed-occasion")
    if e.interval is Status.FAIL:
        flags.append("out-of-range")
    relies = []
    if rule in (6, 10):
        relies.append(f"comparability {e.consulted}")
    if rule == 10 and distinct and distinct[1]:
        relies.append(f"identity {distinct[0]}")
    if rule == 2:
        relies.append(f"identity {same_plot[0]}")
    pending = []
    # V: an evaluated pending requirement on an unresolved edge, even behind another unresolved reason. A
    # definitive exclusion (rules 1-4 and 6) needs none: answering the review could not make it retainable.
    if decision.startswith("UNRESOLVED"):
        if e.awaiting:
            pending.append(f"comparability {e.consulted}")
        pending += [f"identity {d[0]}" for d in (distinct if _undetermined(state) else None, same_plot)
                    if d and not d[1]]
    review_only = decision.startswith("UNRESOLVED") and all(awaiting for _, _, awaiting in conditions)
    return decision, rule, conditions, tuple(flags), tuple(relies), tuple(pending), review_only


def assemble(run) -> Ledgers:
    edges, best = [], {}
    rank = {"RETAINED": 0, "UNRESOLVED": 1, "EXCLUDED": 2, "BLOCKED": 3}
    for e in run.edges:
        decision, rule, conditions, flags, relies, pending, review_only = _decide(run, e)
        edges.append(Edge(e.ref, plot_ref(e.namespace, e.plot_id), e.namespace, e.plot_id, e.ordinal,
                          e.earlier.date, e.later.date, e.earlier.numbers, e.later.numbers, e.days, e.missed,
                          decision, rule, e.interval, e.comparability, e.direction,
                          tuple((r, text) for r, text, _ in conditions), flags, relies, pending, review_only))
        for p in (e.earlier, e.later):
            best[id(p)] = min(best.get(id(p), 4), rank[decision.split("_")[0]])
    other = tuple(f"column {i}" for i, name in enumerate(run.header, 1) if name not in COLUMNS)
    rows = tuple(Row(r.number, len(r.fields), {} if r.values is None else
                     {k: v for k, v in r.values.items() if k in COLUMNS}, () if r.values is None else other,
                     r.disposition, tuple(r.conditions[1:]) if r.conditions else (), r.group, r.differing,
                     dict(r.statuses))
                 for r in run.rows.values())
    visits, plots = [], []
    for (ns, plot), positions in sorted(run.positions.items(), key=lambda kv: plot_ref(*kv[0])):
        for p in positions:
            visits.append(Visit(ns, plot, plot_ref(ns, plot), p.date, p.type, p.numbers,
                                Status.PASS if len(p.rows) == 1 else Status.FAIL,
                                CLASSES[best.get(id(p), 4)] if p.type == "ENDPOINT" else "none"))
    per_plot = Counter((x.namespace, x.plot_id) for x in edges)
    for ns, members in _known(run).items():
        for p in members:
            state = run.identity.get((ns, p), {})
            group = (tuple(sorted(plot_ref(ns, q) for q in state["group"])),
                     "undetermined" if _undetermined(state) else "distinct") if "group" in state else None
            same_plot = f"identity {state['same-plot'][0]}" if "same-plot" in state else None
            plots.append(Plot(plot_ref(ns, p), namespace_ref(ns), ns, p, group, same_plot,
                              Status.INCONCLUSIVE if run.adjacency[(ns, p)] else Status.PASS, run.adjacency[(ns, p)],
                              len(run.positions.get((ns, p), [])), per_plot[(ns, p)]))
    identity_dets = run.contract.get("identity_determinations", [])
    spaces = tuple(Namespace(namespace_ref(ns), ns,
                             tuple(sorted((tuple(sorted(plot_ref(ns, p) for p in g)),
                                           "undetermined" if _undetermined(run.identity[(ns, next(iter(g)))])
                                           else "distinct") for g in run.groups[ns])),
                             tuple(i for i, d in enumerate(identity_dets, 1) if d["namespace"] == ns and run.applies[i]),
                             run.variants[ns])
                   for ns in sorted(run.groups, key=namespace_ref))
    dets, applying = [], Counter(i for x in run.edges for i in _applying(run, x))
    for i, d in enumerate(run.comparability, 1):
        dets.append(_ledger_entry("comparability", i, d, applying[i], sum(x.consulted == i for x in run.edges),
                                  edges))
    for i, d in enumerate(identity_dets, 1):
        dets.append(_ledger_entry("identity", i, d, len(run.applies[i]), int(bool(run.applies[i])), edges))
    return Ledgers(len(run.records), rows, tuple(visits), spaces, tuple(sorted(plots, key=lambda p: p.ref)),
                   tuple(edges), tuple(dets), tuple(e.ref for e in edges if e.decision == "RETAINED"))


def _ledger_entry(kind, i, det, applies, consulted, edges) -> Determination:
    name = f"{kind} {i}"
    return Determination(kind, i, basis(det), applies, consulted, sum(name in e.pending for e in edges),
                         dict(Counter(e.decision for e in edges if name in e.relies_on)), applies == 0, det)
