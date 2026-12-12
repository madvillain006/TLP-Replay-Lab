# The Luke Project · Trading Bot Decision Engine

I'm building **The Luke Project (TLP)**, a Python options trading bot. Its decision engine decides which candidate to take, when to skip a signal and when an existing position blocks another entry. **Replay Lab** runs the selection logic offline so you can inspect those decisions without a brokerage account.

[Run the demo](#run-it-locally) · [Read the engine](src/walk_forward_learner.py#L253) · [See the five-session report](examples/report.md) · [Explore the design](docs/design.md)

## When should a backup be allowed to win?

A scanner can rank a backup before confirming a trade. An earlier replay treated that backup as permission to enter. It took the only open slot and blocked the confirmed pick 21 seconds later.

![D1 is a backup and gets skipped. D2 fills the slot, D3 arrives too early and D4 gets in after D2 exits.](docs/replay.svg)

The [four-event regression](tests/test_replay.py#L31) captures the rule. A backup can compete only if the scanner confirms a candidate **at that timestamp**. The earlier replay showed +$17 on these invented events. The corrected version shows +$4. I care about the difference because the extra $13 came from a trade that was never confirmed.

## How the engine makes a decision

The baseline follows the scanner's confirmed choice. The challenger learns from earlier sessions and can rank an eligible backup higher. Both policies enforce one open position at a time.

On the fifth synthetic day, the scanner confirms E1 and ranks E2 as a backup at the same instant. The challenger adds the base rank, order flow score and two adjustments learned from the first four days.

| Candidate | Base rank | Order flow | Group adjustment | Source adjustment | Score | Simulated result |
|---|---:|---:|---:|---:|---:|---:|
| E1 · confirmed | 1.00 | 0.00 | +0.0484 | +0.0909 | 1.1393 | +$8 |
| E2 · backup | 0.50 | 0.46 | +0.0987 | +0.0909 | **1.1496** | −$4 |

The challenger picks E2 by 0.0103 points and does worse. The last column is used to evaluate the decision after selection. [The time-ordering test](tests/test_replay.py#L74) changes the final day's outcomes and checks that the picks stay the same.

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

## What the demo covers

The [session runner](scripts/review_sessions.py) reads [five invented sessions](examples/sessions.json), fits the challenger on earlier days and sends both policies through the [same evaluator](src/walk_forward_learner.py). The [ledger summary](src/session_review.py) counts each partial exit separately. The [test suite](tests/test_replay.py) checks selection, exit timing, accounting and report output.

This is the offline decision and replay component of [madvillain006](https://github.com/madvillain006)'s ongoing options trading bot. It includes the December 2026 changes to candidate selection and exit timing. The full bot's scanner, private feeds, account connections and order routing stay outside this repository.

The examples demonstrate software behavior. They provide no evidence of trading profitability. Next I want to carry a source identifier from every scanner event through the replay so I can trace unexplained mismatches.
