"""Restricted YAML subset. Expected values are written by hand from the documented rules."""

import pytest

from ecoscience.safe_yaml import MAX_BYTES, MAX_DEPTH, ManifestError, load


def parse(text):
    return load(text.encode("utf-8"))


def test_json_model_values():
    doc = parse(
        'a: "text"\nb: plain words\nc: 12\nd: -3\ne: 1.5\nf: 1.0\ng: 2.5e3\n'
        'h: true\ni: false\nj: null\nk: [1, "x"]\nl: {m: "n"}\n'
    )
    assert doc == {
        "a": "text", "b": "plain words", "c": 12, "d": -3, "e": 1.5, "f": 1.0, "g": 2500.0,
        "h": True, "i": False, "j": None, "k": [1, "x"], "l": {"m": "n"},
    }
    assert type(doc["c"]) is int and type(doc["f"]) is float and type(doc["h"]) is bool


@pytest.mark.parametrize("text, expected", [
    ('v: "0012"', "0012"),
    ("v: '1.10'", "1.10"),
    ('v: "yes"', "yes"),
    ('v: "2026-12-18"', "2026-12-18"),
    ('v: "1.0.0"', "1.0.0"),
    ('v: "null"', "null"),
    ('v: ""', ""),
    ("v: |\n  yes\n", "yes\n"),
])
def test_quoted_and_block_scalars_are_always_text(text, expected):
    assert parse(text)["v"] == expected


def test_utf8_bom_is_accepted():
    assert load(b"\xef\xbb\xbfa: 1\n") == {"a": 1}


REJECTED = [
    pytest.param("a: 1\na: 2\n", "duplicate key (first defined on line 1)", id="duplicate-key"),
    pytest.param("a: {b: 1, b: 2}\n", "duplicate key (first defined on line 1)", id="duplicate-key-flow"),
    pytest.param('a: &x "v"\n', "anchors", id="anchor"),
    pytest.param("b: *x\n", "aliases", id="alias"),
    pytest.param('base: {k: "v"}\nchild:\n  <<: *base\n', "aliases", id="merge-key"),
    pytest.param("a: !!str 12\n", "explicit tags", id="standard-tag"),
    pytest.param("a: !custom x\n", "explicit tags", id="custom-tag"),
    pytest.param('a: !!python/object/apply:os.system ["echo hi"]\n', "explicit tags", id="python-tag"),
    pytest.param('a: !!map {k: "v"}\n', "explicit tags", id="collection-tag"),
    pytest.param("a: 1\n---\nb: 2\n", "multiple YAML documents", id="multiple-documents"),
    pytest.param("%YAML 1.1\n---\na: 1\n", "directives", id="yaml-directive"),
    pytest.param('1: "x"\n', "mapping keys must be strings", id="integer-key"),
    pytest.param('true: "x"\n', "mapping keys must be strings", id="boolean-key"),
    pytest.param('null: "x"\n', "mapping keys must be strings", id="null-key"),
    pytest.param('? [a, b]\n: "x"\n', "complex mapping keys", id="complex-key"),
    pytest.param("a:\n", "empty value", id="empty-value"),
    pytest.param("a: ~\n", "YAML 1.1", id="tilde-null"),
    *[pytest.param(f"a: {word}\n", "YAML 1.1", id=f"yaml11-word-{word}")
      for word in ["yes", "No", "ON", "off", "y", "N", "True", "FALSE", "Null"]],
    *[pytest.param(f"a: {value}\n", "quote it", id=f"number-like-{value}")
      for value in ["0012", "007.5", "1.0.0", "2026-12-18", "0x1F", "0o17", "1_000", "1:20",
                    "+1", ".5", ".inf", "-.Inf", ".NaN", "1e999", "3rd-visit"]],
    pytest.param("version: 1.10\n", "would be read as a number", id="version-1.10"),
    pytest.param("a: 2.50\n", "would be read as a number", id="trailing-fraction-zero"),
    pytest.param("", "contains no YAML document", id="empty-file"),
    pytest.param("# only a comment\n", "contains no YAML document", id="comment-only"),
]


@pytest.mark.parametrize("text, fragment", REJECTED)
def test_rejected(text, fragment):
    with pytest.raises(ManifestError) as info:
        parse(text)
    assert fragment in str(info.value)


def test_python_tag_is_never_constructed(tmp_path):
    marker = tmp_path / "marker.txt"
    text = f'a: !!python/object/apply:builtins.open ["{marker.as_posix()}", "w"]\n'
    with pytest.raises(ManifestError, match="explicit tags"):
        parse(text)
    assert not marker.exists()


def test_errors_report_line_and_column_without_quoting_the_file():
    with pytest.raises(ManifestError) as info:
        parse("ok: 1\nbad: [unclosed-secret-value\n")
    err = info.value
    assert err.line is not None and err.column is not None
    assert "unclosed-secret-value" not in str(err)


# Distinctive synthetic marker: if it reaches a message, the message quotes the file.
CANARY = "CANARY9f3e"


@pytest.mark.parametrize("text", [
    pytest.param("a: yes\n", id="yaml11-word"),
    pytest.param(f"a: 0012{CANARY}\n", id="number-like"),
    pytest.param("a: 4448.8000\n", id="trailing-zeros"),
    pytest.param(f"{CANARY}: 1\n{CANARY}: 2\n", id="duplicate-key"),
    pytest.param(f"a: !{CANARY} x\n", id="tag"),
    pytest.param(f'a: !{CANARY}!x "v"\n', id="undefined-tag-handle"),
    pytest.param(f"a: [{CANARY}\n", id="unclosed-flow"),
    pytest.param(f"a: '{CANARY}\n", id="unclosed-quote"),
])
def test_messages_never_quote_the_file(text):
    with pytest.raises(ManifestError) as info:
        parse(text)
    message = str(info.value)
    assert CANARY not in message and "4448.8" not in message and "'yes'" not in message
    assert info.value.line is not None  # the position is the pointer instead


def test_fixed_parser_phrases_are_kept():
    with pytest.raises(ManifestError) as info:
        parse("a: b: c\n")
    assert str(info.value) == "line 1, column 5: YAML syntax error: mapping values are not allowed here"


# PyYAML's context phrases ("while scanning a simple key") are fixed text, and some of its
# problem phrases quote only fixed tokens (':' or '<stream end>'). Those are kept, with the
# position of the context. A problem phrase that quotes a character of the file is dropped.
@pytest.mark.parametrize("text, message", [
    pytest.param(f'a: 1\nb "{CANARY}"\nc: 2\n',
                 "line 3, column 1: YAML syntax error: could not find expected ':' "
                 "(while scanning a simple key at line 2, column 1)", id="missing-colon"),
    pytest.param(f"a: [1, {CANARY}\n",
                 "line 2, column 1: YAML syntax error: expected ',' or ']', but got '<stream end>' "
                 "(while parsing a flow sequence at line 1, column 4)", id="unclosed-flow-sequence"),
    pytest.param(f"a: @{CANARY}\n",
                 "line 1, column 4: YAML syntax error (while scanning for the next token)", id="file-character"),
])
def test_syntax_errors_keep_pyyaml_fixed_wording_and_positions(text, message):
    with pytest.raises(ManifestError) as info:
        parse(text)
    assert str(info.value) == message


def test_size_limit():
    with pytest.raises(ManifestError, match="limit"):
        load(b"a: 1\n#" + b"x" * MAX_BYTES)


def test_depth_limit():
    assert parse("[" * MAX_DEPTH + "]" * MAX_DEPTH) is not None
    with pytest.raises(ManifestError, match="nesting deeper"):
        parse("[" * (MAX_DEPTH + 1) + "]" * (MAX_DEPTH + 1))


def test_invalid_utf8():
    with pytest.raises(ManifestError, match="not valid UTF-8"):
        load(b'a: "\xff"\n')


@pytest.mark.parametrize("text, where", [
    pytest.param('a: 1\nb: "x\x07"\n', "line 2, column 6", id="lf"),
    pytest.param('a: 1\r\nb: "\x07"\n', "line 2, column 5", id="crlf"),
    pytest.param('a: 1\rb: "\x07"\n', "line 2, column 5", id="cr"),  # PyYAML counts a lone CR as a line break
])
def test_non_printable_characters_are_located(text, where):
    with pytest.raises(ManifestError) as info:
        parse(text)
    assert str(info.value) == f"{where}: YAML could not be read (unsupported or non-printable characters)"


@pytest.mark.parametrize("text", [
    pytest.param('a: "\\UFFFFFFFF"\n', id="escape-out-of-range"),
    pytest.param("%YAML " + "1" * 5000 + ".1\n---\na: 1\n", id="overlong-directive-number"),
])
def test_values_pyyaml_cannot_convert_are_rejected_not_crashes(text):
    # PyYAML raises a plain ValueError for these; it must become a ManifestError (a finding).
    with pytest.raises(ManifestError, match="YAML could not be read"):
        parse(text)
