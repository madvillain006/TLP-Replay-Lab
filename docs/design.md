# Design notes

## From one session to one row of evidence

| Stage | Input → output | Invariant |
|---|---|---|
| [Session reader](../scripts/review_sessions.py) | JSON → sorted sessions | Each day is unique. Each decision ID is unique within a day. |
| [Policy fit](../src/walk_forward_learner.py) | Prior sessions → ranking adjustments | Every training date precedes the day under test. |
| [Replay](../src/walk_forward_learner.py) | Graded candidates → selected IDs and totals | At most one position occupies the slot. |
| [Ledger review](../src/session_review.py) | Individual exits → totals by mode | Each partial exit contributes its booked amount exactly once. |
| [Report](../examples/report.md) | Paired traces and ledger rows → Markdown | Missing records and zero amounts remain distinguishable. |

The command takes an inclusive date range. A report that starts midweek can still train on earlier sessions in the same file. With no history the challenger uses the default ranking. A small sample has limited influence because the ranking adjustment shrinks the estimated average toward zero.

## Three clocks that matter

**Confirmation.** The baseline takes the first graded confirmed candidate at a timestamp. Ties are ordered by decision ID. The challenger can re-rank same-time backups. It may separately reconsider a rule-based veto if an earlier training window enabled that exception. A backup on its own never occupies the slot.

**Occupancy.** An entry holds the slot through its exit second. For alternative targets, the evaluator looks up the scenario's own exit in `features.tp_grid_exit_utc`. Older records fall back to the baseline exit. When an exit is absent, the original evaluator assumes a three-minute hold for SPX/SPXW and ten minutes otherwise. That assumption limits the accuracy of incomplete records.

**Learning.** Each day is evaluated before adding its rows to the training set. The results compare two selections over pregraded data. This does not test how the upstream grades were produced. The sensitivity calculation removes each policy's best day separately without fitting a new policy.

## Reproduce the defect

```sh
python -m unittest tests.test_replay.ReplayTests.test_backup_does_not_block_confirmed_pick -v
```

In the [example data](../examples/sessions.json), D1 appears 21 seconds before D2. Treating D1 as an entry would block D2 through 15:04:00. The test checks both the selected identity and the amount. It also checks that a file containing just D1 yields zero selections under both the baseline and an empty challenger policy.

I compared the earlier selection function with the December working version using the same four invented candidates. The helpers and inputs were held fixed. Both the baseline and the empty challenger gave these results.

| Inputs | Earlier selection, USD after slippage | Corrected selection, USD after slippage |
|---|---:|---:|
| D1 alone | +20 | 0 |
| D1 and D2 | +20 | +7 |
| All four | +17 | +4 |

The correction lowers this example’s return. Accepting the more profitable sequence would give credit for an entry that the scanner never confirmed.

## Input contract

Use `--root examples` to name the directory containing `sessions.json`. For experiments, copy the example into a new folder and pass that folder instead. Each object contains an ISO date, candidates and exits. Timestamps use UTC at whole-second precision. The optional `et_hhmm` field supplies the local time bucket used for training.

Candidates contain an ID, state, symbol, contract, time, and precomputed raw and slippage-adjusted amounts in USD. A missing slippage-adjusted amount marks an ungraded row. An exit contains a contract, mode and signed booked USD amount. The example uses invented amounts throughout. Comparing contract totals does not prove a one-to-one fill match. A single-day sensitivity figure is zero by construction.

## Provenance and limits

Conor's December 11 working tree for The Luke Project supplied the policy fit and evaluator in `walk_forward_learner.py`, the timestamp parser from `tomorrow_watchdog.py`, the summary functions in `session_review.py`, and the contract reconciliation approach in `review_sessions.py`. The code was developed and reviewed with AI assistance. The original repository and its private history stay separate.

This edition narrows the imports, generalizes source labels, preserves an explicit raw value of zero during fitting, and adds a JSON adapter, a chronological training loop, synthetic fixtures and tests. The command retains the original name and date arguments. The portfolio suite covers this extract only. The broader review recorded two open failures in speech parsing and sparse option-chain analysis. Neither subsystem runs here.
