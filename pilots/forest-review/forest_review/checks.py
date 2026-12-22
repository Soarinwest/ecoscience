"""Deterministic checks on the aggregates a case supplies: the only computations in the pilot.

Every packet, in every mode, receives the same results. The checks do arithmetic on values the
records state and compare records with each other. They cannot establish survival, population
representativeness or treatment feasibility, and they cannot show that a record is correct.
Statuses are EcoScience's own (ecoscience.results.Status, ADR 0003); nothing here redefines them.
These are pilot checks, not registered scientific checks.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from ecoscience.results import Status

CHECK_VERSION = "1"
SCOPE = ("Arithmetic on aggregate values stated in the case records, and agreement between records. "
         "These checks cannot establish survival, population representativeness or treatment feasibility, "
         "and they cannot show that a record is correct.")
ORDER = (Status.ERROR, Status.FAIL, Status.INCONCLUSIVE, Status.NOT_RUN, Status.PASS, Status.NOT_APPLICABLE)


def fact_table(case: dict) -> dict:
    """Fact key -> [(value, evidence ID, source ID)] across every record."""
    table = defaultdict(list)
    for record in case["evidence"]:
        for key, value in record.get("facts", {}).items():
            table[key].append((value, record["id"], record["source_id"]))
    return table


def value(table: dict, key: str):
    """(Decimal, None) when the records agree on a number for `key`; otherwise (None, the reason)."""
    stated = table.get(key, [])
    if not stated:
        return None, f"no record states {key}"
    if len({v for v, _, _ in stated}) > 1:
        return None, f"records disagree on {key}"
    v = stated[0][0]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None, f"{key} is not a number"
    return Decimal(str(v)), None


def rounded(d: Decimal, places: int) -> Decimal:
    return d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def places(number) -> int:
    """Decimal places of a stated number: -20 has 0, -20.5 has 1."""
    return max(0, -Decimal(str(number)).as_tuple().exponent)


def matches(reported, computed) -> bool:
    """True when `computed` rounds to `reported` at the precision `reported` is given in."""
    return rounded(Decimal(str(computed)), places(reported)) == Decimal(str(reported))


def _plain(d: Decimal) -> str:
    return format(d.normalize(), "f")


def _percent(d: Decimal, digits: int = 1) -> str:
    return f"{rounded(d, digits):+f}%"


def _share(part: Decimal, whole: Decimal) -> str:
    if whole == 0:
        return f"{_plain(part)} of 0 (share undefined)"
    return f"{_plain(part)} of {_plain(whole)} ({rounded(part / whole * 100, 1):f}%)"


def _sources(entries) -> str:
    sources = sorted({source for _, source in entries})
    return f"{len(sources)} independent source{'' if len(sources) == 1 else 's'}: {', '.join(sources)}"


def _records(table, keys) -> list:
    return sorted({evidence for key in keys for _, evidence, _ in table.get(key, [])})


def _unit(name, status, detail, evidence, **extra) -> dict:
    return {"unit": name, "status": str(status), "detail": detail, "evidence_ids": list(evidence), **extra}


def fact_agreement(table: dict) -> list:
    units = []
    for key in sorted(k for k, stated in table.items() if len(stated) > 1):
        groups = defaultdict(list)
        for v, evidence, source in table[key]:
            groups[v].append((evidence, source))
        evidence = sorted(e for entries in groups.values() for e, _ in entries)
        if len(groups) == 1:
            units.append(_unit(key, Status.PASS, f"{len(evidence)} records agree on {key} "
                                                 f"({_sources(next(iter(groups.values())))}).", evidence))
            continue
        said = "; ".join(f"{v} in {', '.join(sorted(e for e, _ in entries))} ({_sources(entries)})"
                         for v, entries in sorted(groups.items(), key=lambda item: str(item[0])))
        units.append(_unit(key, Status.FAIL, f"Records disagree on {key}: {said}. These checks cannot tell "
                                             "which record is right.", evidence))
    return units


def count_partition(case: dict, table: dict) -> list:
    units = []
    for p in case["partitions"]:
        keys = [p["whole"], *p["parts"]]
        got = [value(table, k) for k in keys]
        evidence = _records(table, keys)
        problems = [why for _, why in got if why]
        if problems:
            units.append(_unit(p["id"], Status.INCONCLUSIVE, f"Not checked: {'; '.join(problems)}.", evidence))
            continue
        whole, *parts = (v for v, _ in got)
        total = sum(parts, Decimal(0))
        terms = " + ".join(f"{k} {_plain(v)}" for k, v in zip(p["parts"], parts))
        if whole != total:
            units.append(_unit(p["id"], Status.FAIL, f"{p['whole']} is {_plain(whole)}, but {terms} = {_plain(total)} "
                                                     f"(difference {_plain(whole - total)}). These checks cannot tell "
                                                     "which count is wrong.", evidence, value=float(total)))
            continue
        shares = "; ".join(f"{k}: {_share(v, whole)}" for k, v in zip(p["parts"], parts))
        units.append(_unit(p["id"], Status.PASS, f"{p['whole']} {_plain(whole)} = {terms}. Shares of "
                                                 f"{p['whole']}: {shares}.", evidence, value=float(total)))
    return units


def relative_change(case: dict, table: dict, exact: dict) -> list:
    """(follow-up - baseline) / baseline, with the denominator shown. Fills `exact` with computed values."""
    units = []
    for c in case["comparisons"]:
        baseline, why_b = value(table, c["baseline"])
        follow_up, why_f = value(table, c["follow_up"])
        plots, why_n = value(table, c["plots"])
        unresolved, unequal = [], []
        for a, z in c["same_value"]:
            (va, wa), (vz, wz) = value(table, a), value(table, z)
            if wa or wz:
                unresolved.extend(w for w in (wa, wz) if w)
            elif va != vz:
                unequal.append(f"{a} is {_plain(va)} but {z} is {_plain(vz)}")
        evidence = _records(table, [c["baseline"], c["follow_up"], c["plots"], *(k for pair in c["same_value"] for k in pair)])
        if why_b or why_f:
            units.append(_unit(c["id"], Status.INCONCLUSIVE, "Relative change not computed: "
                               + "; ".join(w for w in (why_b, why_f) if w) + ".", evidence))
            continue
        difference = follow_up - baseline
        if baseline == 0:
            units.append(_unit(c["id"], Status.NOT_APPLICABLE, f"The baseline {c['baseline']} is 0, so the relative change "
                               f"is undefined. The absolute difference is {difference:+f}.", evidence,
                               absolute=float(difference)))
            exact[c["id"]] = "zero-baseline"
            continue
        change = difference / baseline * 100
        over = f" over {_plain(plots)} plots" if plots is not None else f" (number of plots unknown: {why_n})"
        detail = (f"({_plain(follow_up)} - {_plain(baseline)}) / {_plain(baseline)} = {_percent(change)}. "
                  f"Denominator: baseline {c['baseline']} = {_plain(baseline)}{over}.")
        if unequal:
            status, detail = Status.FAIL, detail + f" Not like for like: {'; '.join(unequal)}."
        elif unresolved:
            status, detail = Status.INCONCLUSIVE, detail + f" Comparability unresolved: {'; '.join(unresolved)}."
        else:
            status = Status.PASS
            if c["same_value"]:
                detail += " Comparability conditions hold: " + "; ".join(f"{a} = {z}" for a, z in c["same_value"]) + "."
        units.append(_unit(c["id"], status, detail, evidence, value=float(change), absolute=float(difference)))
        exact[c["id"]] = change
    return units


def stated_values(case: dict, exact: dict, table: dict) -> list:
    """Each relative change a claim states, against the computed value, and each count it states, against the
    records, at the claim's precision. A count that consistent records state otherwise is direct evidence."""
    units = []
    for claim in case["claims"]:
        for key, stated in claim.get("counts", {}).items():
            recorded, why = value(table, key)
            evidence = _records(table, [key])
            text = f"{claim['id']} states {key} = {_plain(Decimal(str(stated)))}"
            if why:
                status, text = Status.INCONCLUSIVE, text + f"; not checked: {why}."
            else:
                said = f"the records state {_plain(recorded)} ({', '.join(evidence)})."
                status, text = (Status.PASS, f"{text}; {said}") if matches(stated, recorded) else (Status.FAIL, f"{text}, but {said}")
            units.append(_unit(f"{claim['id']}/{key}", status, text, evidence, **({} if why else {"value": float(recorded)})))
        for s in claim.get("states", ()):
            stated, digits = Decimal(str(s["relative_change_percent"])), places(s["relative_change_percent"])
            computed = exact.get(s["comparison"])
            text, extra = f"{claim['id']} states {_percent(stated, digits)} for {s['comparison']}", {}
            if computed == "zero-baseline":
                status, text = Status.FAIL, text + ", but that comparison has a zero baseline, so no relative change exists."
            elif computed is None:
                status, text = Status.INCONCLUSIVE, text + "; the relative change could not be computed (see relative-change)."
            else:
                extra = {"value": float(computed)}
                if rounded(computed, digits) == stated:
                    status, text = Status.PASS, text + f"; computed {_percent(computed, digits)}. Arithmetic only: see relative-change for comparability."
                else:
                    status, text = Status.FAIL, text + f"; computed {_percent(computed, digits)}."
            units.append(_unit(f"{claim['id']}/{s['comparison']}", status, text, [], **extra))
    return units


def _result(check_id: str, criterion: str, compute) -> dict:
    try:
        units = compute()
        status = next((s for s in ORDER if any(u["status"] == s for u in units)), Status.NOT_APPLICABLE)
        counts = ", ".join(f"{s} {n}" for s in ORDER if (n := sum(u["status"] == s for u in units)))
        rationale = f"{criterion} Units: {counts}." if units else f"{criterion} Nothing in the case calls for it."
    except Exception as exc:  # a defect must never pass as a result; the class name only, never its message
        status, units = Status.ERROR, []
        rationale = f"The check raised {type(exc).__name__}; this is a defect in the pilot."
    return {"check_id": check_id, "check_version": CHECK_VERSION, "status": str(status), "rationale": rationale,
            "units": units}


def run_all(case: dict) -> list:
    """The check results that every packet receives, in a fixed order."""
    table, exact = fact_table(case), {}
    results = [
        _result("fact-agreement", "Records that state the same fact must agree.", lambda: fact_agreement(table)),
        _result("count-partition", "Each declared total must equal the sum of its mutually exclusive parts.",
                lambda: count_partition(case, table)),
        _result("relative-change", "Relative change (follow-up - baseline) / baseline, compared like for like.",
                lambda: relative_change(case, table, exact)),
    ]
    if results[-1]["status"] == str(Status.ERROR):
        results.append({"check_id": "stated-values", "check_version": CHECK_VERSION, "status": str(Status.NOT_RUN),
                        "rationale": "Not run because relative-change reported ERROR.", "units": []})
    else:
        results.append(_result("stated-values", "Each value a claim states must match the computed or recorded value "
                               "at the claim's precision.", lambda: stated_values(case, exact, table)))
    return results
