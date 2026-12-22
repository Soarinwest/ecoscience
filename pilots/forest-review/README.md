# Multidisciplinary forest review pilot (ECO-AG-001, corrected in ECO-AG-001A)

A small, local, file-based pilot for one question: **can independent reviewers with different
scientific responsibilities find consequential errors that one well-equipped generalist misses?**
The pilot makes that question testable. It does not assume an answer, and nothing in it answers
the question yet.

The reviewer profiles describe areas of inquiry. They confer no professional credentials, they are
not peer review, and they do not speak for any agency, industry or stakeholder. Every case,
record and response here is invented.

The pilot is separate from the EcoScience core. It reads the core's result statuses, exit codes,
text sanitizer and restricted YAML loader. It changes nothing in `src/`, the main CLI, the method
registry or method review states. It does not use the remeasurement pairing work (ECO-P2-001).

## Try it: one command

From this folder (`pilots/forest-review`), in PowerShell:

```powershell
..\..\.venv\Scripts\python.exe review.py demo --out runs\demo
```

This prepares the main case in all three modes. It then completes the specialist run with
**scripted test doubles**: collect, one follow-up round, collect again, report. Every output marks
these responses as test doubles. They exercise the plumbing and say nothing about how any person or
model would review. The output folder must not exist yet, or must be empty. `runs/` is git-ignored.

Read `runs\demo\specialists\report.md` first. The packets are at:

- specialists: `runs\demo\specialists\packets\<reviewer>\prompt.md`
- generalist: `runs\demo\generalist\packets\generalist\prompt.md`
- generalist with checklists: `runs\demo\generalist-checklists\packets\generalist\prompt.md`

The two generalist runs are prepared but not completed, because no test double stands in for a
generalist.

## Step by step, with real reviewers

Write no Python. Every command runs from this folder.

```powershell
$py = "..\..\.venv\Scripts\python.exe"
& $py review.py route cases\seedling-network.yaml                    # who would review, and why
& $py review.py prepare cases\seedling-network.yaml --out runs\r1    # add --mode generalist or generalist-checklists
& $py review.py show runs\r1                                         # reviewers and their instruction files
& $py review.py show runs\r1 statistician                            # print one reviewer's instructions
# Give each reviewer its prompt.md in a clean session (see below). Save each reply as a JSON file.
& $py review.py collect runs\r1 replies\statistician.json replies\tree-biologist.json
& $py review.py followup runs\r1                                     # at most one round, only if needed
& $py review.py show runs\r1 tree-biologist --round follow-up        # a follow-up request, if one was issued
& $py review.py collect runs\r1 replies\tree-biologist-follow-up.json
& $py review.py report runs\r1                                       # writes report.md and report.json
& $py review.py score runs\r1 evaluation\seedling-network.answers.yaml   # evaluation only
```

Each packet folder also holds `packet.json` (exactly what was issued) and `response-template.json`.
`collect` keeps every submitted file byte for byte under `responses/received/` and records the
outcome in `responses/ledger.json`, rejected, replayed and conflicting files included.

Exit codes follow ADR 0003: 0 done, 1 a response or input was rejected or set aside, 2 usage problem (for
example, an output folder that is not empty), 3 internal error or a check that could not run,
4 the review is unresolved or incomplete.

## Running genuinely independent reviews

File separation is not a sandbox, and several prompts in one shared conversation are not
independent reviews. Give each reviewer only its own `prompt.md`, in a new session with no other
history, files or tools. Use one session per packet. No reviewer needs access to this repository.
The prompt is self-contained: the question, the claims, the shared context, that reviewer's task
and evidence, the check results, what was withheld or is unavailable, the response format, and a
minimal example that uses unrelated placeholder IDs. A local model, a hosted model or a person can
answer it in the same format. Record the origin truthfully (`human`, `live-model` or `test-double`).
Leave a model name, token count, cost or time as `unknown` if it was not reported.
[evaluation/README.md](evaluation/README.md) gives the protocol for comparing modes: what to
declare in advance, the recording sheet and the scoring.

## Modes

| Mode | Reviewers | Evidence |
| --- | --- | --- |
| `specialists` | one packet per routed profile | shared records go to everyone; other records by category |
| `generalist` | one reviewer, every claim | every record given to any specialist |
| `generalist-checklists` | as `generalist` | the same, plus the checklists of every routed profile |

All three modes get the same check results. The second mode separates what specialized instructions
add from what separate workers add.

## Files

| Path | What it is |
| --- | --- |
| `review.py` | the command line |
| `forest_review/checks.py` | the only computations: the deterministic checks |
| `forest_review/pipeline.py` | case validation, routing, packets, prompts |
| `forest_review/responses.py` | response validation and the ledger |
| `forest_review/synthesis.py` | the follow-up round, reconciliation, reports, scoring |
| `profiles/` | six versioned reviewer profiles |
| `cases/` | the main case and four controls (format `forest-review-case/1`) |
| `schemas/` | JSON Schemas for cases, profiles and responses |
| `doubles/` | scripted responses for the demonstration only |
| `evaluation/` | answer keys and the comparison protocol; never read by `prepare` |
| `tests/` | the pilot's tests |

### Cases

A case has a research question, an intended population, a study design, time periods, a decision
context, limitations, claims with stable IDs and tags, and evidence records. Each record has an ID,
a category (which decides the packets that receive it), a kind (`empirical`, `operational` or
`stakeholder-preference`), a `source_id`, provenance and content. Records from one source share a
`source_id`, so repeated use of one source is not counted as independent support. Provenance must
be `invented` in this pilot. `facts` hold the aggregate values that the checks use. `partitions`
and `comparisons` say what to compute. `unavailable_evidence` lists what is known to be missing, by
category.

A claim says which checks bear on it through explicit links only. `states` gives the relative changes
it states, by comparison. `partitions` names the partitions whose balance it relies on. `counts` gives
the values it states for recorded facts. Claim text is never read for scope. A case is refused if a
claim names an unknown partition, or if it states a count that a partition includes without naming
that partition, because the scope would then be ambiguous.

| Case | What it tests |
| --- | --- |
| `seedling-network` | the main case: a narrow descriptive claim kept alongside five overclaims |
| `control-insufficient` | no comparable means: a magnitude must not be invented |
| `control-retabulation` | a hypothetical common-threshold retabulation of the 20 changed plots: it resolves the threshold change for them, and nothing else |
| `control-source-conflict` | records disagree on the threshold, one of them a transcription of another |
| `control-count-scope` | two unrelated partitions, one that balances and one that does not: each count claim takes only the checks it names (no reviewer is routed, and there is no answer key) |

### Routing

Routing is a fixed mapping from claim tags to profile triggers. Claim text is never read. Each
selected profile shows the tags that selected it. Each omitted profile shows why it was left out.
A tag that no profile or check covers is a coverage gap. A claim tagged only `count` or
`arithmetic` goes to the deterministic checks and to no reviewer, and only the check units its links
name bear on it.

### Checks

`forest_review/checks.py` runs four checks on the aggregate values in the records. Statuses are the
core's (`PASS`, `FAIL`, `INCONCLUSIVE`, `NOT_RUN`, `ERROR`, `NOT_APPLICABLE`).

- `fact-agreement`: records that state the same fact agree. A disagreement names the values, the
  records and the number of independent sources.
- `count-partition`: parts add up to the whole. Each share is shown with its denominator. A
  mismatch shows that the counts are inconsistent, not which one is wrong.
- `relative-change`: (follow-up − baseline) / baseline, showing the formula and the denominator. A
  zero baseline is `NOT_APPLICABLE`, never infinite. A missing value is `INCONCLUSIVE` and nothing
  is estimated. Groups not measured alike (for example, a different threshold) fail as not like for
  like.
- `stated-values`: a change stated in a claim matches the computed value, and a count stated in a
  claim matches the records, at the claim's precision.

These checks cannot establish survival, population representativeness or treatment feasibility,
and they cannot show that a record is correct.

### Responses

Format `forest-review-response/1` (`schemas/response.schema.json`). A response gives the case and
packet, the reviewer and profile version, its origin, the tools actually executed, the checks
recommended, and findings. Each finding gives a claim, an assessment (`supported-within-scope`,
`contradicted`, `insufficient-evidence`, `outside-scope`), a consequence, evidence IDs, an optional
calculation or method reference, a short justification, missing evidence and a suggested action.

`collect` first checks each file on its own and rejects:

- malformed files, repeated keys or non-finite numbers;
- a wrong case, or a stale or unknown packet;
- a response whose reviewer, profile, profile version or round does not match the packet it names,
  such as a copy of one reviewer's response sent under another reviewer's name;
- unknown claims;
- evidence IDs outside that reviewer's packet;
- calculations that name no check unit;
- a field, or a whole value, that asserts a review state or a completed human review.

It then decides all the valid submissions to one packet together, so the order in which files
arrive decides nothing. A packet ID names one reviewer and one round.

- Identical copies count once. Each extra copy is a replay, rejected as extra input.
- Differing responses to one packet cannot be attributed, so none is used. They are kept with the
  status `conflict`. The reviewer counts as missing for that round, and their claims go to human
  review.
- Identical findings from different reviewers, each bound to their own packet, are all kept.
  Matching text proves neither independence nor copying: the report notes it, and support is still
  counted by source.

A follow-up response answers its own request ID, so it is a separate round, not a replay. Reviewer
prose is kept as that reviewer's words. It is never classified, and it never changes a state.

An assigned claim left unassessed gives a warning. A missing response is reported, never treated as
a clean review.

### Reconciliation

- Findings are grouped by claim. Reviewer IDs, cited records, dissent and remedies are kept.
- A finding decides a claim only when an assigned reviewer cites evidence that can bear on it:
  - empirical records for an empirical claim;
  - empirical and operational records to support a recommendation.
  - Operational material cannot settle an ecological claim. Ecological records alone cannot show
    that a treatment is feasible. A stakeholder preference alone decides nothing.
- There is no voting and no confidence averaging. Documented support against a documented rejection
  is `disputed`. Otherwise `contradicted` outranks `insufficient-evidence`, which outranks
  `supported-within-scope`.
- Support is described by independent sources (`source_id`), not by the number of reviewers.
  Several assessments from one model are noted as not independent.
- Check statuses are copied unchanged:
  - a reviewer value that disagrees with a computed value is reported, and the check keeps its
    status;
  - a failing check turns support into `disputed`.
- A claim that no reviewer is routed to takes its state from the checks linked to it:
  - `supported-within-scope` only when every linked unit passes;
  - `inconsistent` when a linked balance fails or linked records disagree, because the checks
    cannot say which value is wrong;
  - `contradicted` only when records that are not in question state a different value from one
    the claim states;
  - `not-established` when no check is linked;
  - otherwise `insufficient-evidence`.
  - A failed check that the claim does not link stays visible for the whole case: in the checks
    table and among the questions for the researcher.
- A claim goes to human review in these cases:
  - documented assessments differ;
  - an undocumented assessment disagrees with the documented one;
  - records conflict, or counts do not balance;
  - required expertise is missing;
  - conflicting submissions;
  - a coverage gap;
  - a claim routed to the checks but linked to none of them;
  - a recommendation that exceeds the available evidence;
  - a check that could not run;
  - a contradicted calculation;
  - a check that fails or is inconclusive under a supported or inconsistent claim.
- Reviewer prose (justifications, missing evidence and suggested actions) is attributed to its
  reviewer and marked unverified wherever it appears. Nothing a reviewer writes changes a state or
  records a human review. Only the pilot's rules set `human_review_required`, and nothing in the
  pilot records that a human review took place.
- There is one follow-up round. It covers only claims where documented assessments differ or
  records conflict, and goes only to the assigned reviewers who answered in the first pass. It
  carries the conflicting records and that reviewer's own first-pass findings, and never a peer's
  answer. A follow-up supersedes the first pass, and both are kept.
- The report opens with what is supported, what is unresolved and what to inspect next. It
  continues with a claim-by-claim table, reviewers assigned and missing, checks, evidence and
  provenance, limitations, questions for the researcher, and what remains unsupported.
  `report.json` holds the same content, and `report.md` is rendered from it. No output certifies
  the study or awards a review state.

## What is deterministic, simulated or needs a live reviewer

- **Deterministic:** case validation, routing, packets and packet IDs, the checks, response
  validation, the decision on replays and conflicts, choosing who gets a follow-up, reconciliation,
  reports and scoring. None of them depends on the order in which responses arrive.
- **Simulated:** the demonstration's responses (`doubles/seedling-network.yaml`). They are labeled
  as test doubles wherever they appear, and a score of them measures nothing.
- **Needs a live reviewer:** every real assessment, both generalist runs, and any comparison of
  modes.

## Relation to the core and to ECO-P2-001

- **Exception for this pilot (ECO-AG-001A).** The project owner authorized a narrow exception, for
  this experimental pilot only, to the schema placement rule and to principle 1 of ADR 0001. Two
  things may live in this folder, outside `src/ecoscience/`:
  - three pilot-only JSON Schemas: `schemas/case.schema.json`, `schemas/profile.schema.json` and
    `schemas/response.schema.json`;
  - the offline checks for invented review exercises, in `forest_review/checks.py`.

  The ADR and the project instructions are unchanged. Production validation and scientific methods
  stay in the core only. No production code may depend on this pilot, and a pilot test checks that
  no Python file under `src/` names it. `tests/test_packaging.py` lists the three schemas
  explicitly, apart from the core's. The built package ships only the core's schemas.
- **Retirement condition.** The exception ends when the pilot is retired, and in any case before any
  production use. Production use needs its own design review and the migration of the authoritative
  logic into the core. Retiring the pilot means deleting this folder and removing its three schema
  paths from `tests/test_packaging.py`.
- **The remeasurement audit (ECO-P2-001).** The audit has no stable output interface yet, so no
  mapping is defined. The cases describe invented aggregates. They are not audit output, and the
  pilot neither imports nor reproduces the pairing method. Once the audit's output is stable, its
  findings could enter a case as `empirical` records, with a `source_id` per audit run.

## Tests

From this folder: `..\..\.venv\Scripts\python.exe -m pytest tests`. From the repository root:
`.\.venv\Scripts\python.exe -m pytest pilots\forest-review\tests`. The root suite's default
`pytest` run does not collect these tests. The tests block network access in-process and keep
temporary files under the git-ignored `.tmp/`.

## Limitations

- The public cases are development cases. Anyone tuning profiles or prompts has seen them, so
  scores on them are not evidence of performance. Held-out cases must come later and from someone
  else.
- A valid evidence reference shows only that the record exists, not that it supports the finding.
- Responses are bound to packets by packet ID, not by identity. The pilot cannot tell who submitted
  a file, so an unchanged copy of a response under its own packet cannot be told apart from the
  original.
- When a claim's checks show both an inconsistency and a value that the records contradict, the
  claim is reported as `inconsistent`. The failed stated value stays listed as a human-review
  reason.
- Independence depends on how packets reach reviewers. The pilot cannot check that.
