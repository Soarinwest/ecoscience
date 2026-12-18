# ADR 0001: Core principles

- **Status:** Accepted
- **Approved by:** Soren (project owner), through the EcoScience master brief and work package ECO-P1-001
- **Date recorded:** 2026-12-18

## Decision

1. **One scientific core.** A single Python package (`src/ecoscience`) is the only
   place where validation logic lives. The CLI, documentation, future agent skills,
   and any future MCP adapter call it. None of them get their own scientific
   implementation.
2. **Model-independent and offline.** The core does not depend on an AI provider,
   embedding service, hosted database, paid API or network connection. AI
   integration is an interface to the framework, never its authority.
3. **Ordinary, open files.** Method packages are directories of plain files:
   YAML manifests, Markdown documents, and JSON Schema contracts.
4. **Structural ≠ scientific.** Passing checks, successful execution or a
   confident model never establish scientific validity. Outputs say what was
   checked and what was not. Review states require recorded review evidence, and
   software never treats such a record as proof that a review happened.
5. **Report, never hide.** Failed, unexecuted, inapplicable, inconclusive and
   crashed checks are reported distinctly (ADR 0003). Invalid packages are never
   silently dropped.
6. **No code from packages runs.** Manifests are data, parsed by a restricted
   loader (ADR 0002). Files referenced by a package are never imported, executed or
   evaluated. Any future execution model for contributed code needs its own design,
   review and sandbox.
7. **Smallest working increment.** Infrastructure is added only when an approved
   work package needs it.

## Consequences

Interfaces (CLI now; skills and MCP later) stay thin, and drift between them is
prevented by deriving them from the core. Scientific claims enter the project only
through reviewed method packages, not through code defaults.
