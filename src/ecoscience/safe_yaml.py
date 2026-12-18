"""Restricted YAML subset for EcoScience manifests.

PyYAML is used only to tokenize and parse YAML into events; it never
constructs objects. This module builds plain JSON-model values (dict with
str keys, list, str, int, float, bool, None) from those events and rejects
anything outside a deliberately small subset:

* repeated mapping keys, anchors (&a), aliases (*a) and therefore merge keys
* explicit tags of any kind (!!str, !!python/object, !custom, ...)
* YAML directives (%YAML, %TAG) and more than one document
* non-string or complex mapping keys
* empty plain values (write null, or "" for an empty string)
* plain scalars whose meaning differs between YAML versions or parsers

Plain (unquoted) scalar rules -- quoted and block scalars are always text:

* true / false (lowercase)       -> bool
* null (lowercase)               -> None
* -?(0|[1-9][0-9]*)              -> int
* JSON-style decimal/exponent    -> float, if finite and without trailing
                                    fractional zeros (1.0 ok; 1.10, 2.50 rejected)
* YAML 1.1 boolean/null words    -> rejected (yes, No, ON, off, y, N, True, ~, NULL, ...)
* anything else that starts like a number (0012, 1.0.0, 2026-12-18, 0x1F,
  1_000, 1:20, +1, .5, .inf)     -> rejected; quote it to keep it as text
* everything else                -> str

Rejecting is preferred to silently changing meaning.
"""

from __future__ import annotations

import math
import re

import yaml

from ecoscience.results import safe_text as _text

MAX_BYTES = 256 * 1024
MAX_DEPTH = 20
_MAX_NUMBER_CHARS = 50

_YAML11_WORDS = frozenset(
    "y Y yes Yes YES n N no No NO on On ON off Off OFF "
    "True TRUE False FALSE Null NULL ~".split()
)
_NUMBERISH = re.compile(r"[-+]?\.?[0-9]|[-+]?\.(inf|nan)", re.IGNORECASE)
_INT = re.compile(r"-?(0|[1-9][0-9]*)")
_FLOAT = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][-+]?[0-9]+)?")
_TRAILING_ZERO = re.compile(r"\.[0-9]*[0-9]0+(?=[eE]|$)")
_NOKEY = object()


class ManifestError(ValueError):
    """The input is not valid under the restricted YAML subset."""

    def __init__(self, message: str, line: int | None = None, column: int | None = None):
        super().__init__(message)
        self.message, self.line, self.column = message, line, column

    def __str__(self) -> str:
        if self.line is None:
            return self.message
        return f"line {self.line}, column {self.column}: {self.message}"


def _err(message: str, event) -> ManifestError:
    mark = event.start_mark
    return ManifestError(message, mark.line + 1, mark.column + 1)


def _scalar(event):
    if event.style is not None:  # quoted, literal (|) or folded (>) -> always text
        return event.value
    s = event.value
    if s == "true":
        return True
    if s == "false":
        return False
    if s == "null":
        return None
    if s == "":
        raise _err('empty value; write null, or "" for an empty string', event)
    if s in _YAML11_WORDS:
        raise _err(
            f"ambiguous plain value '{_text(s)}' (YAML 1.1 reads it as a boolean or null); "
            "write true, false or null, or quote it to keep it as text",
            event,
        )
    if _NUMBERISH.match(s):
        if len(s) <= _MAX_NUMBER_CHARS:
            if _INT.fullmatch(s):
                return int(s)
            if _FLOAT.fullmatch(s):
                if _TRAILING_ZERO.search(s):
                    raise _err(
                        f"plain value '{s}' would be read as the number {float(s)!r}, losing its "
                        "written form; quote it if it is a version or identifier",
                        event,
                    )
                number = float(s)
                if math.isfinite(number):
                    return number
        raise _err(
            f"ambiguous plain value '{_text(s)}': it looks like a number, date or version but is "
            "not a plain JSON-style number; quote it to keep it as text",
            event,
        )
    return s


class _Frame:
    __slots__ = ("value", "key", "key_lines")

    def __init__(self, value):
        self.value = value
        self.key = _NOKEY
        self.key_lines: dict[str, int] = {}


def _build(events):
    stack: list[_Frame] = []
    root = _NOKEY
    documents = 0

    def attach(value, event):
        nonlocal root
        if not stack:
            root = value
            return
        frame = stack[-1]
        if isinstance(frame.value, list):
            frame.value.append(value)
        elif frame.key is _NOKEY:  # this value is a mapping key
            if not isinstance(value, str):
                raise _err("mapping keys must be strings; quote the key", event)
            if value in frame.key_lines:
                first = frame.key_lines[value]
                raise _err(f"duplicate key '{_text(value)}' (first defined on line {first})", event)
            frame.key_lines[value] = event.start_mark.line + 1
            frame.key = value
        else:
            frame.value[frame.key] = value
            frame.key = _NOKEY

    for event in events:
        if isinstance(event, (yaml.StreamStartEvent, yaml.StreamEndEvent, yaml.DocumentEndEvent)):
            continue
        if isinstance(event, yaml.DocumentStartEvent):
            documents += 1
            if documents > 1:
                raise _err("multiple YAML documents are not allowed", event)
            if event.version or event.tags:
                raise _err("YAML directives (%YAML, %TAG) are not allowed", event)
            continue
        if isinstance(event, yaml.AliasEvent):
            raise _err("aliases (*name) are not allowed", event)
        if isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
            attach(stack.pop().value, event)
            continue
        if event.anchor is not None:
            raise _err("anchors (&name) are not allowed", event)
        if event.tag is not None:
            raise _err(f"explicit tags ('{_text(event.tag)}') are not allowed", event)
        if isinstance(event, yaml.ScalarEvent):
            attach(_scalar(event), event)
            continue
        # Mapping or sequence start.
        if stack and isinstance(stack[-1].value, dict) and stack[-1].key is _NOKEY:
            raise _err("complex mapping keys are not allowed; keys must be strings", event)
        if len(stack) >= MAX_DEPTH:
            raise _err(f"nesting deeper than {MAX_DEPTH} levels is not allowed", event)
        stack.append(_Frame({} if isinstance(event, yaml.MappingStartEvent) else []))

    if root is _NOKEY:
        raise ManifestError("the file contains no YAML document")
    return root


def load(data: bytes):
    """Parse manifest bytes under the restricted subset, or raise ManifestError."""
    if len(data) > MAX_BYTES:
        raise ManifestError(f"file is {len(data)} bytes; the limit is {MAX_BYTES}")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ManifestError(f"not valid UTF-8 (byte offset {exc.start})") from None
    try:
        return _build(yaml.parse(text, Loader=yaml.SafeLoader))
    except yaml.MarkedYAMLError as exc:
        # Build our own message: str(exc) would quote a snippet of the file.
        mark = exc.problem_mark or exc.context_mark
        problem = exc.problem or exc.context or "malformed YAML"
        if mark is None:
            raise ManifestError(f"YAML syntax error: {problem}") from None
        raise ManifestError(f"YAML syntax error: {problem}", mark.line + 1, mark.column + 1) from None
    except yaml.YAMLError:
        raise ManifestError("YAML could not be read (unsupported or non-printable characters)") from None
