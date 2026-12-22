"""Ledger reconciliation (method spec section 6.4): identities R1-R11 plus structural checks.

Counts alone cannot tell A-B, B-C, C-D from A-C, B-C, B-D: both give three edges and the same endpoint degrees.
The structural checks therefore recompute membership, endpoints, chronology, adjacency, missed counts, elapsed
days and ordinals from the visit ledger, find each visit key's plot in the plot ledger, and recompute every plot
reference (section 7.3). Any failure is a software defect, reported as ERROR (exit 3).
Messages are fixed text: identity names and "Structure:" findings, never data.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from ecoscience.pairing.decide import CLASSES, DECISIONS, DISPOSITIONS, plot_ref


def failures(ledgers) -> list[str]:
    rows, visits, edges = ledgers.rows, ledgers.visits, ledgers.edges
    disposition = Counter(r.disposition for r in rows)
    computable = sum(disposition[d] for d in DISPOSITIONS[4:])
    single = sum(len(v.rows) == 1 for v in visits)
    by_plot = defaultdict(list)
    for v in visits:
        by_plot[(v.namespace, v.plot_id)].append(v)
    observed = {key: sorted((v for v in vs if v.position != "MISSED"), key=lambda v: v.date)
                for key, vs in by_plot.items()}
    degrees = sum(2 if 0 < i < len(vs) - 1 else len(vs) > 1 for vs in observed.values() for i in range(len(vs)))
    identities = {
        "R1": ledgers.data_rows == sum(disposition[d] for d in DISPOSITIONS),
        "R2": computable == ledgers.data_rows - sum(disposition[d] for d in DISPOSITIONS[:4]),
        "R3": computable == single + disposition["DUPLICATE_EXACT"] + disposition["KEY_CONFLICT"],
        "R4": single == sum(disposition[d] for d in DISPOSITIONS[6:]),
        "R5": len({(v.namespace, v.plot_id, v.date) for v in visits}) == single + (len(visits) - single),
        "R6": len(edges) == sum(max(0, len(vs) - 1) for vs in observed.values()),
        "R7": len(edges) == sum(Counter(e.decision for e in edges)[d] for d in DECISIONS.values()),
        "R8": degrees == 2 * len(edges),
        "R9": ledgers.prepared == tuple(e.ref for e in edges if e.decision == "RETAINED"),
        "R10": disposition["ACCEPTED_VISIT"] == sum(Counter(v.participation for v in visits)[c] for c in CLASSES),
        "R11": len({(p.namespace, p.plot_id) for p in ledgers.plots}) == len({p.ref for p in ledgers.plots})
        and len({n.namespace for n in ledgers.namespaces}) == len({n.ref for n in ledgers.namespaces}),
    }
    found = [f"Identity {name} does not hold." for name, holds in identities.items() if not holds]
    if sorted(r.number for r in rows) != list(range(1, ledgers.data_rows + 1)):
        found.append("Structure: the row ledger does not hold each data row exactly once.")
    members = Counter(n for v in visits for n in v.rows)
    if set(members) != {r.number for r in rows if r.disposition in DISPOSITIONS[4:]} or \
            any(count != 1 for count in members.values()):
        found.append("Structure: visit keys do not hold each key-computable row exactly once.")
    values = {r.number: r.values for r in rows}
    if any((values.get(n, {}).get("plot_id"), values.get(n, {}).get("visit_date"),
            values.get(n, {}).get("inventory_id", v.namespace)) != (v.plot_id, v.date, v.namespace)
           for v in visits for n in v.rows):
        found.append("Structure: a visit key holds a row whose values give a different key.")
    # In declared mode no row value holds the namespace, so it is compared with the plot ledger. An edge's
    # namespace and plot are those of its endpoint visit keys (checked below).
    known = {(p.namespace, p.plot_id) for p in ledgers.plots}
    if any((v.namespace, v.plot_id) not in known for v in visits):
        found.append("Structure: a visit key is not of a plot in the plot ledger.")
    if not {p.namespace for p in ledgers.plots} <= {n.namespace for n in ledgers.namespaces}:
        found.append("Structure: a plot record's namespace has no namespace record.")
    kind = {r.number: {"ACCEPTED_VISIT": "ENDPOINT", "MISSED_OCCASION": "MISSED", "EXCLUDED_BY_STATUS": "EXCLUDED"}
            .get(r.disposition, "BLOCKED") for r in rows}  # a multi-row key, or STATUS_INVALID, is BLOCKED
    if any(v.position != (kind.get(v.rows[0]) if len(v.rows) == 1 else "BLOCKED") for v in visits):
        found.append("Structure: a position type does not match its rows.")
    keyed = {(v.namespace, v.plot_id, v.date): v for v in visits}
    best = {}
    for e in edges:
        a, b = keyed.get((e.namespace, e.plot_id, e.earlier)), keyed.get((e.namespace, e.plot_id, e.later))
        if not a or not b or (a.rows, b.rows) != (e.earlier_rows, e.later_rows) or "MISSED" in (a.position, b.position):
            found.append("Structure: an edge endpoint is not a non-missed position of its plot.")
            continue
        if not e.earlier < e.later:
            found.append("Structure: an edge is not in date order.")
        between = [v for v in by_plot[(e.namespace, e.plot_id)] if e.earlier < v.date < e.later]
        if any(v.position != "MISSED" for v in between):
            found.append("Structure: an edge skips a non-missed position.")
        if sum(v.position == "MISSED" for v in between) != e.missed:
            found.append("Structure: an edge's count of missed positions is wrong.")
        if (date.fromisoformat(e.later) - date.fromisoformat(e.earlier)).days != e.days:
            found.append("Structure: an edge's elapsed days are wrong.")
        for v in (a, b):
            best[id(v)] = min(best.get(id(v), 4), ("RETAINED", "UNRESOLVED", "EXCLUDED", "BLOCKED").index(
                e.decision.split("_")[0]))
    consecutive = {(key, x.date, y.date) for key, vs in observed.items() for x, y in zip(vs, vs[1:])}
    if {((e.namespace, e.plot_id), e.earlier, e.later) for e in edges} != consecutive or len(consecutive) != len(edges):
        found.append("Structure: the edges are not exactly the consecutive non-missed positions of each plot.")
    per_plot = defaultdict(list)
    for e in edges:
        per_plot[(e.namespace, e.plot_id)].append(e)
    for plot_edges in per_plot.values():
        ordered = sorted(plot_edges, key=lambda e: e.earlier)
        if [e.ordinal for e in ordered] != list(range(1, len(ordered) + 1)) or \
                any(e.ref != f"{e.plot_ref}#{e.ordinal}" for e in ordered):
            found.append("Structure: edge ordinals or references do not follow date order.")
    if any(x.plot_ref != plot_ref(x.namespace, x.plot_id) for x in (*visits, *edges)) or \
            any(p.ref != plot_ref(p.namespace, p.plot_id) for p in ledgers.plots):  # section 7.3
        found.append("Structure: a plot reference is not the one its namespace and plot_id give.")
    if any(v.participation != (CLASSES[best.get(id(v), 4)] if v.position == "ENDPOINT" else "none") for v in visits):
        found.append("Structure: a participation class does not match the visit's edges.")
    return list(dict.fromkeys(found))
