# ADR 0005: One package per method ID per registry root (MVP)

- **Status:** Accepted (ECO-P1-001)
- **Date recorded:** 2026-12-18

## Decision

A logical method ID identifies a method; the pair (method ID, method version)
identifies a release. In Phase 1, a registry root may contain at most **one**
package for a given method ID, whatever its version or review state.

If two or more packages declare the same ID, every one of them fails
`package.unique-id`, and each finding lists all the conflicting manifest locations
and versions. No version is selected automatically: not the newest, not the first
found, not the reviewed one. References to a duplicated ID fail as ambiguous.

## Rationale

Selecting a version silently would make method resolution depend on undocumented
precedence rules, and those rules have scientific consequences: which definition of
a method an analysis actually used.

## Consequences and future work

- Parallel versions (for example, a deprecated 1.x alongside 2.x) cannot coexist in
  one root. Keep them in separate roots for now.
- A future version-aware registry would need:
  - version-qualified references (`id@version` or a range);
  - an explicit resolution policy;
  - a rule for which versions count as active.

  That needs its own decision record and approval.
