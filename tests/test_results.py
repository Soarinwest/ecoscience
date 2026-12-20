"""Status model and outcome policy (docs/decisions/0003-result-statuses.md)."""

import pytest

from ecoscience.results import CheckResult, Outcome, Requirement, Status, Subject, decide, safe_text

S, M, A = Status, Requirement.MANDATORY, Requirement.ADVISORY
V, L = "validate-packages", "list"


def result(status, requirement=M):
    return CheckResult("t.check", "1", "package-validation", Subject("package", "p"), status, requirement, "why")


@pytest.mark.parametrize("specs, packages, command, expected", [
    ([(S.PASS, M)], 1, V, (Outcome.NO_BLOCKING_FINDINGS, 0)),
    ([(S.PASS, M), (S.NOT_APPLICABLE, M)], 1, V, (Outcome.NO_BLOCKING_FINDINGS, 0)),
    ([(S.PASS, M)], 0, L, (Outcome.NO_PACKAGES, 0)),                 # listing an empty registry is complete
    ([(S.PASS, M)], 0, V, (Outcome.NO_PACKAGES, 4)),                 # validating it validated nothing
    ([(S.FAIL, A)], 1, V, (Outcome.NO_BLOCKING_FINDINGS, 0)),        # advisory FAIL: warning only
    ([(S.INCONCLUSIVE, A)], 1, V, (Outcome.NO_BLOCKING_FINDINGS, 0)),
    ([(S.ERROR, A)], 1, V, (Outcome.BLOCKED, 3)),                     # ERROR blocks even when advisory
    ([(S.FAIL, M)], 1, V, (Outcome.BLOCKED, 1)),
    ([(S.FAIL, M)], 0, V, (Outcome.BLOCKED, 1)),                      # a failure beats "empty"
    ([(S.FAIL, M)], 0, L, (Outcome.BLOCKED, 1)),
    ([(S.ERROR, M)], 0, V, (Outcome.BLOCKED, 3)),
    ([(S.INCONCLUSIVE, M)], 0, L, (Outcome.UNRESOLVED, 4)),          # an unreadable root is not "empty"
    ([(S.INCONCLUSIVE, M)], 1, V, (Outcome.UNRESOLVED, 4)),
    ([(S.NOT_RUN, M)], 1, V, (Outcome.UNRESOLVED, 4)),
    ([(S.INCONCLUSIVE, M), (S.FAIL, M)], 1, V, (Outcome.BLOCKED, 1)),   # 1 > 4
    ([(S.FAIL, M), (S.ERROR, M), (S.INCONCLUSIVE, M)], 1, V, (Outcome.BLOCKED, 3)),  # 3 > 1 > 4
    # Advisory and mandatory results together: advisory results never decide, except ERROR.
    ([(S.FAIL, A), (S.INCONCLUSIVE, M)], 1, V, (Outcome.UNRESOLVED, 4)),
    ([(S.FAIL, A), (S.NOT_RUN, A), (S.PASS, M)], 1, V, (Outcome.NO_BLOCKING_FINDINGS, 0)),
    ([(S.INCONCLUSIVE, A), (S.FAIL, M)], 1, V, (Outcome.BLOCKED, 1)),
    ([(S.ERROR, A), (S.FAIL, M)], 1, V, (Outcome.BLOCKED, 3)),
])
def test_decide(specs, packages, command, expected):
    assert decide([result(s, r) for s, r in specs], packages, command) == expected


@pytest.mark.parametrize("rationale", ["", "   "])
def test_rationale_is_required(rationale):
    with pytest.raises(ValueError):
        CheckResult("t", "1", "package-validation", Subject("package", "p"), S.NOT_RUN, M, rationale)


def test_status_must_be_from_the_closed_set():
    with pytest.raises(ValueError):
        CheckResult("t", "1", "package-validation", Subject("package", "p"), "WARNING", M, "why")
    assert [s.value for s in Status] == ["PASS", "FAIL", "INCONCLUSIVE", "NOT_APPLICABLE", "NOT_RUN", "ERROR"]


def test_safe_text_escapes_and_truncates():
    assert safe_text("a\x1b[31mb\n") == "a\\u001b[31mb\\u000a"
    assert safe_text("x" * 100, limit=10) == "xxxxxxx..."


def test_safe_text_can_escape_without_truncating():
    assert safe_text("p\x1b" + "x" * 100, limit=None) == "p\\u001b" + "x" * 100
