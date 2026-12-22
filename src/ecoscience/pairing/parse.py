"""Input checks for the pair audit: the contract (schema, method, purpose, consistency) and the visit CSV profile.

Diagnostics name fields by schema path and columns by position or by their section 4.1 name. They never quote
contract or file content.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import itertools
import json
import re
import unicodedata
from functools import cache

import jsonschema

from ecoscience.registry import load_schema

SCHEMA = "remeasurement-pairing-contract"
METHOD_ID, METHOD_VERSION, PURPOSE = "forest-inventory.remeasurement-pairing", "0.1.0", "pair-audit"
EVIDENCE = ("design_version", "protocol_version", "plot_layout")
COLUMNS = ("plot_id", "visit_date", "visit_status", "inventory_id", *EVIDENCE)  # method spec section 4.1
MULTILINE = ("{where} has a line break inside a field. This teaching protocol requires one physical line per "
             "record; such records are never split or repaired.")
FIELD_LIMIT = 131_072  # spec 4.1: Python's default csv field limit, fixed here whatever the process has set


class ParseFailure(Exception):
    """file-parse FAIL. `problems` are fixed-text diagnostics: positions and section 4.1 names only."""

    def __init__(self, *problems: str):
        super().__init__(problems[0])
        self.problems = problems


def normal_form(value: str) -> str:
    """S3 normal form: strip, casefold, then drop leading zeros from each ASCII digit run. Flags variants only."""
    return re.sub("[0-9]+", lambda m: m.group().lstrip("0") or "0", value.strip().casefold())


def has_control(value: str) -> bool:
    return any(unicodedata.category(ch) == "Cc" for ch in value)


@cache
def _validator():
    base = jsonschema.Draft202012Validator
    # Integer fields take true integers only: JSON Schema's integer type would accept 365.0 and True.
    types = base.TYPE_CHECKER.redefine("integer", lambda _, v: isinstance(v, int) and not isinstance(v, bool))
    return jsonschema.validators.extend(base, type_checker=types)(load_schema(SCHEMA),
                                                                   format_checker=base.FORMAT_CHECKER)


@cache
def supported_codes() -> dict[str, frozenset[str]]:
    """Evidence codes of synthetic-teaching-protocol 0.1, read from the contract schema (its only copy)."""
    props = load_schema(SCHEMA)["$defs"]["evidence"]["properties"]
    return {name: frozenset(props[name]["enum"]) for name in EVIDENCE}


def _where(path) -> str:
    out = ""
    for part in path:  # only schema-defined keys reach a path: unknown keys are reported at their parent
        out += f"[{part + 1}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "contract root"


def _phrase(error) -> str:
    kind, value = error.validator, error.validator_value
    description = error.schema.get("description") if isinstance(error.schema, dict) else None
    if kind == "required":
        return "missing required field " + ", ".join(k for k in value if k not in error.instance)
    if kind == "additionalProperties":
        return "has a field the contract format does not define"
    if kind == "type":
        return "must be of type " + (" or ".join(value) if isinstance(value, list) else value)
    if kind == "const":
        return f"must be {json.dumps(value)}"
    if kind == "enum":
        return "must be one of " + ", ".join(json.dumps(v) for v in value)
    if kind == "minItems":
        return f"must have at least {value} items"
    if kind == "uniqueItems":
        return "must not repeat an item"
    if kind == "minimum":
        return f"must be at least {value}"
    if kind == "format":
        return "must be a real calendar date"
    return f"does not meet the rule: {description}" if description else "does not have the required form"


def schema_problems(doc) -> list[str]:
    """Value-free contract-schema diagnostics with 1-based list positions, in path order."""
    errors = sorted(_validator().iter_errors(doc), key=lambda e: (_where(e.absolute_path), str(e.validator)))
    return list(dict.fromkeys(f"{_where(e.absolute_path)}: {_phrase(e)}" for e in errors))


def namespaces(contract: dict) -> list[str]:
    inventory = contract["inventory"]
    return [inventory["namespace"]] if "namespace" in inventory else inventory.get("namespaces", [])


def _span(period) -> tuple[str, str]:
    return ("0001-01-01", "9999-12-31") if period == "all" else (period["start"], period["end"])


def _overlap(a: dict, b: dict) -> bool:
    """Coverage that could decide one pair: shared measurement and namespace, intersecting plots, and periods
    with two or more common dates (two distinct visit dates must both lie in each period)."""
    plots_a, plots_b = (None if s["plots"] == "all" else set(s["plots"]) for s in (a, b))
    (start_a, end_a), (start_b, end_b) = _span(a["period"]), _span(b["period"])
    return bool(set(a["measurements"]) & set(b["measurements"]) and set(a["namespaces"]) & set(b["namespaces"])
                and (plots_a is None or plots_b is None or plots_a & plots_b)
                and max(start_a, start_b) < min(end_a, end_b))


def consistency_problems(contract: dict) -> list[str]:
    """contract-consistency: the cross-field rules of section 4.2, as amended by proposal 5.2 and 5.5."""
    inventory, problems = contract["inventory"], []
    declared = inventory["namespace_source"] == "declared"
    if declared != ("namespace" in inventory) or declared == ("namespaces" in inventory):
        problems.append("inventory: namespace goes with namespace_source declared, and namespaces with column; "
                        "the other field is not allowed.")
    listed = namespaces(contract)
    if len({normal_form(n) for n in listed}) < len(listed):
        problems.append("inventory.namespaces: two listed namespaces are variants of each other.")
    named = {}
    for i, det in enumerate(contract.get("identity_determinations", []), 1):
        if det["namespace"] not in listed:
            problems.append(f"identity determination {i}: its namespace is not the declared or a listed namespace.")
        for plot in det["plot_ids"]:
            first = named.setdefault((det["namespace"], plot), i)
            if first != i:
                problems.append(f"identity determinations {first} and {i} name the same plot.")
    rng = contract.get("interval_range")
    if rng and max(1, rng["min"] + (not rng["min_inclusive"])) > rng["max"] - (not rng["max_inclusive"]):
        problems.append("interval_range: the range contains no whole number of days of 1 or more.")
    dets = contract.get("comparability", {}).get("determinations", [])
    for i, det in enumerate(dets, 1):
        scope = det["applies_to"]
        if any(n not in listed for n in scope["namespaces"]):
            problems.append(f"comparability determination {i}: applies_to names a namespace that is not declared.")
        if scope["plots"] != "all" and len(scope["namespaces"]) != 1:
            problems.append(f"comparability determination {i}: a plot list requires exactly one namespace.")
        if scope["period"] != "all" and not scope["period"]["start"] < scope["period"]["end"]:
            problems.append(f"comparability determination {i}: a bounded period needs its start before its end "
                            "(at least two calendar dates).")
    for (i, a), (j, b) in itertools.combinations(enumerate(dets, 1), 2):
        if (a["from"], a["to"]) == (b["from"], b["to"]) and _overlap(a["applies_to"], b["applies_to"]):
            problems.append(f"Comparability determinations {i} and {j} cover the same transition with overlapping "
                            "applies_to.")
    return list(dict.fromkeys(problems))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _private_csv():
    """A private instance of csv's C module. csv.field_size_limit is process-wide; this instance's limit is its
    own, so neither the caller's setting nor another thread changing it mid-parse applies, and the process-wide
    value is never touched. Its dialect registry is empty: the reader takes parameters, not a dialect name."""
    spec = importlib.util.find_spec("_csv")  # a fixed standard-library name, never one from a contract or file
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.field_size_limit(FIELD_LIMIT)
    return module


_CSV = _private_csv()


def read_visits(data: bytes, column_mode: bool) -> tuple[list[str], list[list[str]]]:
    """Header and data records under the section 4.1 profile, or ParseFailure."""
    bom = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    try:
        text = data[bom:].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseFailure(f"The file is not valid UTF-8 (byte offset {exc.start + bom}).") from None
    if "\x00" in text:
        before = text[:text.index("\x00")]  # CR, LF and CRLF each end a line, as with newline=""
        raise ParseFailure(f"The file contains a NUL character (line "
                           f"{before.count(chr(10)) + before.count(chr(13)) - before.count(chr(13) + chr(10)) + 1}).")
    if not text:
        raise ParseFailure("The file has no header row.")
    reader = _CSV.reader(io.StringIO(text, newline=""), delimiter=",", quotechar='"', doublequote=True,
                         skipinitialspace=False, strict=True)
    try:
        records = list(reader)
    except _CSV.Error:  # the message is not shown: keep diagnostics free of file content
        raise ParseFailure(f"The file is not valid CSV under this profile (record ending at line "
                           f"{reader.line_num}).") from None
    broken = [MULTILINE.format(where="The header" if n == 0 else f"Data row {n}")
              for n, record in enumerate(records) if any("\r" in f or "\n" in f for f in record)]
    if broken:
        raise ParseFailure(*broken)
    header, problems = records[0], []
    for i, name in enumerate(header, 1):
        if not name or name.isspace():
            problems.append(f"Header column {i} has an empty name.")
        elif has_control(name):
            problems.append(f"Header column {i} has a name with a control character.")
        elif name not in COLUMNS and name.strip().casefold() in COLUMNS:
            problems.append(f"Header column {i} is not the exact reserved name {name.strip().casefold()}; "
                            "columns are never renamed.")
    positions = {}
    for i, name in enumerate(header, 1):
        positions.setdefault(name, []).append(i)
    problems += [f"Header columns {', '.join(map(str, p))} have the same name." for p in positions.values() if len(p) > 1]
    required = ("plot_id", "visit_date", "visit_status") + (("inventory_id",) if column_mode else ())
    problems += [f"The header lacks the required column {name}." for name in required if name not in header]
    if problems:
        raise ParseFailure(*problems)
    return header, records[1:]
