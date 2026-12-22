"""Validation result model: closed status set, outcomes, exit codes, JSON envelope.

See docs/decisions/0003-result-statuses.md. Status (what a check found) is
independent of requirement (mandatory/advisory, i.e. obligation). Policy
(here: `decide`) maps both to an overall outcome and an exit code.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ecoscience import __version__

RESULT_FORMAT = "ecoscience.validation-result"
RESULT_FORMAT_VERSION = 1
SCOPE = (
    "Structural validation of method packages only. A package without blocking findings "
    "conforms to the EcoScience package contract as checked; this is not a scientific review "
    "and does not establish that any method is scientifically valid."
)
MAX_EVIDENCE = 50

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_ERROR, EXIT_UNRESOLVED = 0, 1, 2, 3, 4


class Status(StrEnum):
    PASS = "PASS"                      # completed; criterion met
    FAIL = "FAIL"                      # completed; criterion not met
    INCONCLUSIVE = "INCONCLUSIVE"      # evidence insufficient to establish the condition
    NOT_APPLICABLE = "NOT_APPLICABLE"  # justified inapplicability (rationale required)
    NOT_RUN = "NOT_RUN"                # not performed (rationale required)
    ERROR = "ERROR"                    # failed to execute or produced an invalid result


class Requirement(StrEnum):
    MANDATORY = "mandatory"
    ADVISORY = "advisory"


class Outcome(StrEnum):
    BLOCKED = "BLOCKED"
    UNRESOLVED = "UNRESOLVED"
    NO_BLOCKING_FINDINGS = "NO_BLOCKING_FINDINGS"
    NO_PACKAGES = "NO_PACKAGES"


def safe_text(value: object, limit: int | None = 80) -> str:
    """Printable rendering of untrusted text, truncated to `limit` characters unless it is None."""
    s = "".join(c if c.isprintable() else f"\\u{ord(c):04x}" for c in str(value))
    return s if limit is None or len(s) <= limit else s[: limit - 3] + "..."


def cap(items) -> tuple[str, ...]:
    items = list(items)
    if len(items) <= MAX_EVIDENCE:
        return tuple(items)
    return tuple(items[:MAX_EVIDENCE]) + (f"... {len(items) - MAX_EVIDENCE} more not shown",)


@dataclass(frozen=True)
class Subject:
    kind: str  # "registry" or "package"
    path: str  # POSIX path relative to the registry root
    method_id: str | None = None


@dataclass(frozen=True)
class CheckResult:
    check_id: str
    check_version: str
    phase: str
    subject: Subject
    status: Status
    requirement: Requirement
    rationale: str
    evidence: tuple[str, ...] = ()
    remediation: str | None = None
    requires_human_review: bool = False

    def __post_init__(self):
        # An invalid result must never pass silently; the caller turns this into ERROR.
        if not isinstance(self.status, Status):
            raise ValueError(f"invalid status {self.status!r}")
        if not isinstance(self.requirement, Requirement):
            raise ValueError(f"invalid requirement {self.requirement!r}")
        if not isinstance(self.rationale, str) or not self.rationale.strip():
            raise ValueError("a rationale is required for every result")

    @property
    def blocking(self) -> bool:
        if self.status is Status.ERROR:  # blocking even for advisory checks (pending policy review)
            return True
        return self.requirement is Requirement.MANDATORY and self.status in (
            Status.FAIL, Status.INCONCLUSIVE, Status.NOT_RUN,
        )

    def to_dict(self) -> dict:
        return {
            "check_id": self.check_id,
            "check_version": self.check_version,
            "phase": self.phase,
            "subject": {
                "kind": self.subject.kind,
                "path": self.subject.path,
                "method_id": self.subject.method_id,
            },
            "status": str(self.status),
            "requirement": str(self.requirement),
            "rationale": self.rationale,
            "evidence": list(self.evidence),
            "remediation": self.remediation,
            "requires_human_review": self.requires_human_review,
        }


def blocking_outcome(results) -> tuple[Outcome, int] | None:
    """Precedence ERROR (3) > mandatory FAIL (1) > mandatory INCONCLUSIVE or NOT_RUN (4), or None.

    Takes any results with `status` and `requirement`, so other result types share this policy.
    """
    mandatory = [r for r in results if r.requirement is Requirement.MANDATORY]
    if any(r.status is Status.ERROR for r in results):
        return Outcome.BLOCKED, EXIT_ERROR
    if any(r.status is Status.FAIL for r in mandatory):
        return Outcome.BLOCKED, EXIT_FAIL
    if any(r.status in (Status.INCONCLUSIVE, Status.NOT_RUN) for r in mandatory):
        return Outcome.UNRESOLVED, EXIT_UNRESOLVED
    return None


def decide(results: list[CheckResult], package_count: int, command: str) -> tuple[Outcome, int]:
    """Overall outcome and exit code. Precedence: ERROR (3) > FAIL (1) > unresolved (4) > 0.

    A readable registry with no packages is NO_PACKAGES: exit 0 for `list`, which listed
    everything there is, and exit 4 for `validate-packages`, which validated nothing.
    """
    blocking = blocking_outcome(results)
    if blocking:
        return blocking
    if package_count == 0:
        return Outcome.NO_PACKAGES, EXIT_OK if command == "list" else EXIT_UNRESOLVED
    return Outcome.NO_BLOCKING_FINDINGS, EXIT_OK


@dataclass
class Report:
    command: str
    packages: list[dict]
    results: list[CheckResult]

    def __post_init__(self):
        self.outcome, self.exit_code = decide(self.results, len(self.packages), self.command)

    def to_dict(self) -> dict:
        return {
            "format": RESULT_FORMAT,
            "format_version": RESULT_FORMAT_VERSION,
            "ecoscience_version": __version__,
            "command": self.command,
            "scope": SCOPE,
            "outcome": str(self.outcome),
            "exit_code": self.exit_code,
            "packages": self.packages,
            "counts": {str(s): sum(r.status is s for r in self.results) for s in Status},
            "results": [r.to_dict() for r in self.results],
        }
