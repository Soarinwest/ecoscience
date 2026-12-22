"""Offline demonstration of the in-memory pair audit on three synthetic benchmark cases.

    .\\.venv\\Scripts\\python.exe examples\\pair_audit_demo.py

B01: three visits, one synthetic assumption covering the unchanged codes; exit 0.
B02: the third visit changes protocol code with no determination for that change; exit 4.
NB20: B01 with its determination awaiting review instead of a synthetic assumption; exit 4.

Every input is synthetic and defined below. The output gives local labels (plot 1, edge 1), elapsed days,
decisions and flags only: no plot IDs, dates, codes or hash references. The method is DRAFT, and a completed
audit is not scientific review.
"""

from collections import Counter

from ecoscience.pairing import audit

CONTRACT = b"""\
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
      applies_to: {measurements: ["SYN-M1"], namespaces: ["SYN-INV-1"], plots: "all", period: "all"}
      rationale: "Synthetic teaching protocol 0.1 defines this code combination as one fixed procedure."
      recorded_by: "synthetic example; no human determination"
      synthetic_assumption: true
      review:
        status: "not-reviewed"
"""
VISITS = b"""\
plot_id,visit_date,visit_status,design_version,protocol_version,plot_layout
S1,2019-03-01,measured,SYN-D1,STP-0.1,SYN-L1
S1,2020-03-01,measured,SYN-D1,STP-0.1,SYN-L1
S1,2021-03-01,measured,SYN-D1,STP-0.1,SYN-L1
"""
CASES = {
    "B01": (CONTRACT, VISITS),
    "B02": (CONTRACT, VISITS[:-len(b"STP-0.1,SYN-L1\n")] + b"STP-0.2,SYN-L1\n"),
    "NB20": (CONTRACT.replace(b"      synthetic_assumption: true\n", b""), VISITS),
}


def show(name, contract, visits):
    a = audit(contract, visits)
    print(f"{name}: {a.outcome}, exit {a.exit_code}")
    totals = Counter(str(c.status) for c in a.checks)
    print("  checks: " + ", ".join(f"{s} {totals[s]}" for s in
                                   ("ERROR", "FAIL", "INCONCLUSIVE", "NOT_RUN", "PASS", "NOT_APPLICABLE") if totals[s]))
    plots = {}
    for e in a.ledgers.edges:  # local labels in canonical order; references and raw values are not printed
        plot = plots.setdefault(e.plot_ref, len(plots) + 1)
        print(f"  plot {plot} edge {e.ordinal}: {e.days} days, {e.decision}{' (exploratory)' if e.exploratory else ''}"
              f", flags: {', '.join(e.flags) or 'none'}")
    export = f"eligible: {len(a.export)} pairs" if a.export is not None else "withheld"
    print(f"  V {a.pending_edges}, E {a.exploratory_edges}, retained-pair export {export}")


if __name__ == "__main__":
    for name, (contract, visits) in CASES.items():
        show(name, contract, visits)
