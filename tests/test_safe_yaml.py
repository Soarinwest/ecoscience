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
    pytest.param("a: 1\na: 2\n", "duplicate key 'a' (first defined on line 1)", id="duplicate-key"),
    pytest.param("a: {b: 1, b: 2}\n", "duplicate key 'b'", id="duplicate-key-flow"),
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
    pytest.param("version: 1.10\n", "would be read as the number 1.1", id="version-1.10"),
    pytest.param("a: 2.50\n", "would be read as the number 2.5", id="trailing-fraction-zero"),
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


def test_non_printable_characters():
    with pytest.raises(ManifestError, match="could not be read"):
        parse('a: "\x07"\n')
