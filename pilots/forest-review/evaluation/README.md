# Evaluation protocol (evaluation only)

This folder holds what reviewers must never see: answer keys for the public cases and the
protocol for comparing review modes. `review.py prepare` never reads this folder (a test checks
this), and no packet contains anything from it.

The question under test: can independent reviewers with different scientific responsibilities find
consequential errors that one well-equipped generalist misses? The pilot makes this testable. It
does not assume an answer, and nothing produced so far answers it.

## Modes compared

1. `generalist`: one reviewer, all evidence and all deterministic check results.
2. `generalist-checklists`: the same, plus the checklists of every specialist the case routes to.
3. `specialists`: one packet per routed specialist, with the same total evidence spread across the
   packets (shared records go to everyone), followed by the single follow-up round and
   reconciliation.

Prepare each mode with `review.py prepare CASE --out RUN --mode MODE`.

## Declare before running

Write these down before the first session, and do not change them after seeing any result:

- **Total budget per mode**: tokens, wall-clock time or money, including synthesis. In specialist
  mode the budget covers every packet plus the follow-up round. The budget is the same for all
  three modes.
- **Reviewers**: who or what reviews (people, or a named model and version) and the settings used.
- **Case order**: rotate the order of cases and modes across repetitions, so that no mode always
  comes first or last.
- **Repetitions**: how many independent runs of each case in each mode.
- **Scoring**: the measures below, unchanged.
- **Frozen inputs**: the case, profile and pilot versions. The packet IDs in each run's
  `manifest.json` record exactly what was sent.

## Running genuinely independent sessions

Give each reviewer only its `prompt.md`, in a new session with no other history, files or tools
beyond those the packet allows. Use one session per packet. Several prompts inside one shared
conversation are not independent reviews. Neither are copies of one model that saw each other's
output. Record each session as it happens.

## Recording sheet (one row per response)

| Field | Content |
| --- | --- |
| run | the run folder name |
| mode, case, case version | from `manifest.json` |
| packet ID, round | from the response |
| reviewer origin | human or live model; the model name and version if known |
| start and end time | as observed |
| tokens and cost | as reported by the provider, otherwise "unknown" |
| deviations | anything not done as declared |

Put token, cost and time figures in the response's `origin` block. Leave a value as "unknown"
rather than estimating it.

## Scoring

Run `review.py score RUN KEY` after `review.py report RUN`. It reports:

- **missed consequential errors**: a claim the key marks as a consequential error that ends up
  supported within scope;
- **unassessed consequential errors**: one that ends up not reviewed, not established or outside
  scope;
- **false alarms on valid results**: a claim the key marks as valid that ends up contradicted,
  inconsistent, insufficient or disputed;
- **preserved valid results**;
- **appropriate abstentions**: insufficient-evidence where the key expects abstention;
- **human review flagged** where the key expects it;
- **evidence accuracy**: documented findings that cite at least one record the key lists as
  relevant;
- **invented values**: a reviewer value for a check unit that has no computed value;
- **usage**: responses, tokens, elapsed time and cost, kept "unknown" when not reported.

Each key lists the acceptable claim states, so a key is not a single "right answer". Every
expected outcome was derived by hand from the invented case facts.

## Development and held-out cases

The public cases are development cases: anyone tuning profiles or prompts has seen them, so
their scores are not evidence of performance. The count-scope control has no key: it routes to no
reviewer, and the pilot tests state its expected check results. Held-out cases must be written separately, by
someone who does not tune the profiles, and kept out of this repository until they are scored.

## Test doubles are not results

The demonstration's scripted responses exist to exercise the pipeline. Scoring a test-double run
prints a test-double label. Such a score says only that the plumbing works. It is not a
measurement of any person or model.
