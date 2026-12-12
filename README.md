# TLP Replay Lab

**Can an offline replay choose a trade the scanner never confirmed?** An earlier version of The Luke Project could. A backup arrived first, took the only available slot and blocked the actual selection. This repository isolates the fix and makes it possible to reproduce the failure with four invented events.

![D1 is a backup and gets skipped. D2 fills the slot, D3 arrives too early and D4 gets in after D2 exits.](docs/replay.svg)

[View the generated report](examples/report.md) · [Inspect the fixture](examples/sessions.json) · [Read the design notes](docs/design.md)

## Run it locally

From the repository root, use Python 3.10 or newer. The demo uses only the standard library. It reads five synthetic sessions, prints Markdown, and requires no credentials, services or market data.

```sh
python scripts/review_sessions.py
python -m unittest discover -s tests -v
```

To inspect the four decisions in the diagram, run the original date-range command for one day.

```sh
python scripts/review_sessions.py 2026-12-10 2026-12-10
```

Both policies should select **D2 and D4**. The first position closes in two parts. Each partial exit counts as a trade, so the synthetic ledger records three trades across two selections.

| Contract | Booked exits | Booked | Replay | Difference |
|---|---:|---:|---:|---:|
| AAA-01 | +5, +1 | +6 | +7 | −1 |
| CCC-01 | −3 | −3 | −3 | 0 |
| **Total USD** | **3 trades** | **+3** | **+4** | **−1** |

A report that compares totals alone would hide the source of that one-dollar difference. Grouping by contract shows exactly where to investigate. A missing entry appears as a dash so an unmatched record stays distinct from a flat exit.

## How to review the fix

1. Open [the focused regression](tests/test_replay.py) and find `test_backup_does_not_block_confirmed_pick`. The backup carries a larger simulated payoff. That information must never determine whether it gets selected.
2. In [the evaluator](src/walk_forward_learner.py), follow `_evaluate_day_under_policy`. A backup can compete for a slot only when a leader was confirmed at that same timestamp.
3. Run the [five-session report](examples/report.md). On the last day, the challenger selects E2 instead of E1 and loses four synthetic dollars while the baseline gains eight. The comparison exposes a worse decision even though both policies pass the timing checks.

## Where this fits

This is the offline replay and reconciliation portion of **The Luke Project**, an ongoing project by [madvillain006](https://github.com/madvillain006). It includes the December 2026 working changes to candidate selection, scenario-specific exit timing and ledger accounting. The portfolio version replaces the private storage adapters with a small, inspectable JSON file. It has no order routing, account integration or feed capture.

The fixtures test software behavior. They cannot establish trading performance or resolve discrepancies in historical sessions with missing evidence. The next step is to carry source identifiers through every replay so a reviewer can trace an unexplained difference back to the originating event.
