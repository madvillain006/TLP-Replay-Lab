"""Regression cases adapted from TLP's December review, with invented inputs."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.review_sessions import walk_forward
from src.session_review import trade_summary, validation_evidence
from src.walk_forward_learner import _evaluate_day_under_policy, _fit_empirical_bayes_policy

ROOT = Path(__file__).resolve().parents[1]


def candidates():
    return json.loads((ROOT / "examples/sessions.json").read_text(encoding="utf-8"))


def replay(rows, policy=None):
    trace = []
    result = _evaluate_day_under_policy(rows, policy, trace=trace)
    return [r["decision_id"] for r in trace], result


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.sessions = candidates()
        self.rows = self.sessions[3]["candidates"]

    def test_backup_does_not_block_confirmed_pick(self):
        for policy in (None, {}):
            with self.subTest(policy=policy):
                self.assertEqual(replay(self.rows[:2], policy), (["D2"], (8, 7, 1)))
                self.assertEqual(replay(self.rows[:1], policy), ([], (0, 0, 0)))

    def test_exit_second_still_occupied(self):
        self.assertEqual(replay(self.rows)[0], ["D2", "D4"])
        self.rows[-1]["ts_utc"] = self.rows[1]["exit_ts_utc"]
        self.assertEqual(replay(self.rows)[0], ["D2"])

    def test_counterfactual_uses_own_exit_and_amounts(self):
        self.rows[1]["features"] = {
            "tp_grid_exit_utc": {"1.33": "2026-12-10T15:05:00Z"},
            "tp_grid_raw_pnl": {"1.33": 12},
            "tp_grid_slip_pnl": {"1.33": 10},
        }
        policy = {"tp1_mult_by_bucket": {"SINGLE_OR_SECTOR|POS_GEX": 1.33}}
        self.assertEqual(replay(self.rows, policy), (["D2"], (12, 10, 1)))
        self.assertEqual(replay(self.rows), (["D2", "D4"], (6, 4, 2)))

    def test_ungraded_leader_cannot_unlock_backup(self):
        pair = self.sessions[-1]["candidates"]
        pair[0]["slip_pnl_usd"] = None
        self.assertEqual(replay(pair, {})[0], [])

    def test_zero_raw_value_is_preserved(self):
        row = dict(self.rows[1], raw_pnl_usd=0, slip_pnl_usd=-2)
        buckets, _, _ = _fit_empirical_bayes_policy([row])
        self.assertEqual(next(iter(buckets.values()))["sample_mean_raw_usd"], 0)

    def test_every_partial_is_a_trade(self):
        summary = trade_summary(self.sessions[3]["exits"])
        self.assertEqual((summary["trades"], summary["wins"], summary["losses"],
                          summary["realized"]), (3, 2, 1, 3))

    def test_first_day_has_no_training_data(self):
        last = self.sessions[-1]
        isolated = next(walk_forward([last], last["date"], last["date"]))
        trained = next(walk_forward(self.sessions[::-1], last["date"], last["date"]))
        self.assertEqual(isolated["alternatives"][0]["decision_id"], "E1")
        self.assertEqual(trained["alternatives"][0]["decision_id"], "E2")

    def test_future_outcomes_do_not_change_previous_choices(self):
        changed = deepcopy(self.sessions)
        for row in changed[-1]["candidates"]:
            row["slip_pnl_usd"] *= -1000
        def choices(sessions):
            return [[r["decision_id"] for r in day["alternatives"]]
                    for day in walk_forward(sessions, "2026-12-07", "2026-12-11")]
        self.assertEqual(choices(self.sessions), choices(changed))

    def test_duplicate_and_malformed_records_are_rejected(self):
        self.rows.append(dict(self.rows[0]))
        with self.assertRaisesRegex(ValueError, "duplicate decision"):
            list(walk_forward(self.sessions, "2026-12-07", "2026-12-11"))
        self.rows.pop()
        self.rows[0]["ts_utc"] = "yesterday"
        with self.assertRaises(ValueError):
            list(walk_forward(self.sessions, "2026-12-07", "2026-12-11"))

    def test_best_day_is_removed_per_policy(self):
        evidence = validation_evidence(list(walk_forward(self.sessions, "2026-12-07", "2026-12-11")))
        self.assertEqual((evidence["different_pnl_days"], evidence["champion_ex_best"],
                          evidence["challenger_ex_best"]), (1, -3, -13))


class ReportTests(unittest.TestCase):
    def test_report_from_outside_repository(self):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/review_sessions.py"),
             "2026-12-07", "2026-12-11", "--root", str(ROOT / "examples")],
            cwd=ROOT.parent, capture_output=True, encoding="utf-8", check=True,
        )
        self.assertIn("| AAA-01 | +5.00, +1.00 | +6.00 | +7.00 | -1.00 |", result.stdout)
        self.assertIn("| AAA-01 | +0.00 | +0.00 | +6.00 | -6.00 |", result.stdout)
        self.assertIn("| BBB-01 | +4.00 | +4.00 | — | +4.00 |", result.stdout)
        self.assertEqual(result.stdout, (ROOT / "examples/report.md").read_text(encoding="utf-8"))
