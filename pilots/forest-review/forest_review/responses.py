"""Validate and collect reviewer responses (ECO-AG-001 pilot).

Every submitted file is kept byte for byte under responses/received/, accepted or not, and the
ledger records why. Each file is checked on its own; then all valid submissions to one packet are
decided together, so the order in which files arrive decides nothing. A rejected, replayed,
conflicting or missing response is reported; it never counts as a review.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from ecoscience.registry import load_schema
from ecoscience.results import safe_text
from forest_review import pipeline

MAX_BYTES = 256 * 1024
# A response records findings. It cannot record that a review took place or award a review state; the
# method review states are read from the core schema, where they are defined.
REVIEW_KEY = re.compile(r"review_?(status|state)|human_?review|peer_?review|certif|approv|attest", re.IGNORECASE)
REVIEW_VALUES = {s.lower() for s in load_schema("method")["properties"]["review_state"]["enum"]} | {
    "reviewed", "human-reviewed", "peer-reviewed", "certified", "approved"}


def _object(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("repeated key")
    return dict(pairs)


def _no_constant(name):
    raise ValueError(f"{name} is not a JSON number")  # NaN and Infinity


def _asserts_review(node) -> bool:
    if isinstance(node, dict):
        return any(REVIEW_KEY.search(k) or _asserts_review(v) for k, v in node.items())
    if isinstance(node, list):
        return any(_asserts_review(v) for v in node)
    return isinstance(node, str) and node.strip().lower() in REVIEW_VALUES


def check(raw: bytes, run: pipeline.Run) -> tuple:
    """(response or None, rejection reasons, warnings) for one file on its own."""
    if len(raw) > MAX_BYTES:
        return None, [f"larger than {MAX_BYTES} bytes"], []
    try:
        doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object, parse_constant=_no_constant)
    except (UnicodeDecodeError, ValueError):
        return None, ["malformed: not one JSON document in UTF-8 with finite numbers and no repeated keys"], []
    if not isinstance(doc, dict):
        return None, ["malformed: the top level must be a JSON object"], []
    if _asserts_review(doc):
        return None, ["unsupported assertion of a review state or of completed human review: a response records "
                      "one reviewer's findings and cannot record that a review took place or award a review state"], []
    found = pipeline.problems("response", doc)
    if found:
        return None, ["malformed: does not follow forest-review-response/1: " + p for p in found], []
    if doc["case_id"] != run.manifest["case_id"]:
        return None, ["wrong case: the response names a different case"], []
    issued = run.issued().get(doc["packet_id"])
    if doc["case_version"] != run.manifest["case_version"] or issued is None:
        return None, ["stale or unknown packet: this packet ID was not issued for this run, so the case or "
                      "profiles may have changed since the packet was made"], []
    mismatched = [k for k in ("reviewer_id", "profile_id", "profile_version", "round") if doc[k] != issued[k]]
    if mismatched:
        return None, [f"does not match its packet: {', '.join(mismatched)}"], []
    reasons = []
    ids = [f["finding_id"] for f in doc["findings"]]
    if len(ids) != len(set(ids)):
        reasons.append("repeated finding_id")
    unknown = sorted({f["claim_id"] for f in doc["findings"]} - set(issued["claims"]))
    if unknown:
        reasons.append("unknown claim reference: " + ", ".join(safe_text(c, 40) for c in unknown))
    invalid = sorted({e for f in doc["findings"] for e in f["evidence_ids"]} - set(issued["evidence"]))
    if invalid:
        reasons.append("evidence IDs not in this reviewer's packet: " + ", ".join(safe_text(e, 40) for e in invalid))
    units = {(c["check_id"], u["unit"]) for c in run.checks for u in c["units"]}
    calcs = sorted({f"{safe_text(f['calculation']['check_id'], 40)}/{safe_text(f['calculation']['unit'], 40)}"
                    for f in doc["findings"] if f["calculation"]
                    and (f["calculation"]["check_id"], f["calculation"]["unit"]) not in units})
    if calcs:
        reasons.append("calculation names an unknown check unit: " + ", ".join(calcs))
    assessed = {f["claim_id"] for f in doc["findings"]}
    warnings = [f"assigned claim not assessed: {c}" for c in issued["assigned"] if c not in assessed]
    return (None if reasons else doc), reasons, warnings


def resolve(entries: list) -> None:
    """Decide each valid submission from every submission to its packet, whatever order they came in. A packet ID
    names one reviewer and one round. Identical copies count once: the others are replays, extra input. Differing
    responses to one packet cannot be attributed, so none is used. Matching text across packets proves nothing."""
    groups = defaultdict(list)
    for e in entries:
        e["status"], e["resolution"] = ("accepted" if e["content"] else "rejected"), []
        if e["content"]:
            groups[e["packet_id"]].append(e)
    for packet, group in groups.items():
        if len({e["content"] for e in group}) > 1:
            shas = ", ".join(sorted({e["sha256"][:12] for e in group}))
            for e in group:
                e["status"] = "conflict"
                e["resolution"] = [f"conflicting submissions: differing responses to packet {packet} ({e['reviewer_id']}, "
                                   f"{e['round']}): {shas}; none is used, and the claims go to human review"]
            continue
        kept = min(group, key=lambda e: (e["sha256"], e["file"]))  # the same content whichever copy is kept
        for e in group:
            if e is not kept:
                e["status"] = "rejected"
                e["resolution"] = [f"replay: the same response to packet {packet} is already counted (submission "
                                   f"{kept['sha256'][:12]}); this copy is extra input and is not counted again"]


def _ledger_path(run: pipeline.Run) -> Path:
    return run.path / "responses" / "ledger.json"


def ledger(run: pipeline.Run) -> list:
    path = _ledger_path(run)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def accepted(run: pipeline.Run) -> list:
    """The accepted responses, parsed from the preserved originals, by reviewer and round (never by arrival)."""
    folder = run.path / "responses" / "received"
    docs = [json.loads((folder / e["file"]).read_bytes().decode("utf-8-sig")) for e in ledger(run) if e["status"] == "accepted"]
    return sorted(docs, key=lambda r: (r["reviewer_id"], r["round"]))


def conflicts(run: pipeline.Run) -> list:
    """Each packet whose valid submissions differ: the reviewer, the round and the submissions set aside."""
    groups = defaultdict(set)
    for e in ledger(run):
        if e["status"] == "conflict":
            groups[(e["reviewer_id"], e["round"], e["packet_id"])].add(e["sha256"][:12])
    return [{"reviewer_id": r, "round": n, "packet_id": p, "submissions": sorted(s)} for (r, n, p), s in sorted(groups.items())]


def collect(run_path, files) -> list:
    """Preserve each file, check it against its packet, decide every packet's submissions together and record the
    outcome. Returns the ledger entries of these files."""
    run = pipeline.Run.load(run_path)
    folder = run.path / "responses" / "received"
    folder.mkdir(parents=True, exist_ok=True)
    entries, done = ledger(run), []
    for name in files:
        raw = pipeline.read_bytes(name)
        sha = hashlib.sha256(raw).hexdigest()
        stored = f"{len(entries) + 1:04d}-{sha[:12]}.json"
        with open(folder / stored, "xb") as handle:  # never overwrite a preserved original
            handle.write(raw)
        doc, reasons, warnings = check(raw, run)
        try:
            claimed = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            claimed = None
        claimed = claimed if isinstance(claimed, dict) else {}
        entry = {"file": stored, "sha256": sha, "submitted_as": safe_text(Path(name).name, 80),
                 "reviewer_id": safe_text(claimed.get("reviewer_id", "unknown"), 40),
                 "round": safe_text(claimed.get("round", "unknown"), 20),
                 "packet_id": safe_text(claimed.get("packet_id", "unknown"), 20),
                 "content": pipeline.digest(doc) if doc else None, "reasons": reasons, "warnings": warnings}
        entries.append(entry)
        done.append(entry)
        resolve(entries)
        pipeline.write_json(_ledger_path(run), entries)
    return done
