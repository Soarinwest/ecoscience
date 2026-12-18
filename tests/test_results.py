"""Status model and outcome policy (docs/decisions/0003-result-statuses.md)."""

import pytest

from ecoscience.results import CheckResult, Outcome, Requirement, Status, Subject, decide, safe_text

S, M, A = Status, Requirement.MANDATORY, Requirement.ADVISORY


def result(status, requirement=M):
    return CheckResult("t.check", "1", "package-validation", Subject("package", "p"), status, requirement, "why")


@pytest.mark.parametrize("specs, packages, expected", [
    ([(S.PASS, M)], 1, (Outcome.NO_BLOCKING_FINDINGS, 0)),
    ([(S.PASS, M), (S.NOT_APPLICABLE, M)], 1, (Outcome.NO_BLOCKING_FINDINGS, 0)),
    ([(S.PASS, M)], 0, (Outcome.NO_PACKAGES, 0)),
    ([(S.FAIL, A)], 1, (Outcome.NO_BLOCKING_FINDINGS, 0)),       # advisory FAIL: warning only
    ([(S.INCONCLUSIVE, A)], 1, (Outcome.NO_BLOCKING_FINDINGS, 0)),
    ([(S.ERROR, A)], 1, (Outcome.BLOCKED, 3)),                    # ERROR blocks even when advisory
    ([(S.FAIL, M)], 1, (Outcome.BLOCKED, 1)),
    ([(S.FAIL, M)], 0, (Outcome.BLOCKED, 1)),                     # a failure beats "empty"
    ([(S.INCONCLUSIVE, M)], 1, (Outcome.UNRESOLVED, 4)),
    ([(S.NOT_RUN, M)], 1, (Outcome.UNRESOLVED, 4)),
    ([(S.INCONCLUSIVE, M), (S.FAIL, M)], 1, (Outcome.BLOCKED, 1)),   # 1 > 4
    ([(S.FAIL, M), (S.ERROR, M), (S.INCONCLUSIVE, M)], 1, (Outcome.BLOCKED, 3)),  # 3 > 1 > 4
])
def test_decide(specs, packages, expected):
    assert decide([result(s, r) for s, r in specs], packages) == expected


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
