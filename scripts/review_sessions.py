"""Compare two replay policies and reconcile booked exits against baseline picks."""
import argparse
from collections import Counter
from datetime import date, datetime
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.session_review import trade_summary, validation_evidence
from src.walk_forward_learner import _evaluate_day_under_policy, _fit_empirical_bayes_policy


def timestamp(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def validate(sessions):
    """Keep replay ordering unambiguous and keep invalid amounts out of totals."""
    seen = set()
    for session in sessions:
        day = session["date"]
        if date.fromisoformat(day).isoformat() != day or day in seen:
            raise ValueError(f"invalid or duplicate day {day}")
        seen.add(day)
        ids = set()
        for row in session["candidates"]:
            key = row["decision_id"]
            if key in ids or not re.fullmatch(r"[\w-]+", key):
                raise ValueError(f"invalid or duplicate decision {key}")
            ids.add(key)
            if row["action_state"] not in {"TAKEN_SETUP", "RANKED_BACKUP_SETUP", "VETOED_GATE"}:
                raise ValueError(f"unknown state for {key}")
            entry = timestamp(row["ts_utc"])
            if entry.strftime("%Y-%m-%dT%H:%M:%SZ") != row["ts_utc"] or entry.date().isoformat() != day:
                raise ValueError(f"bad timestamp for {key}")
            if row.get("exit_ts_utc") and timestamp(row["exit_ts_utc"]) <= entry:
                raise ValueError(f"invalid exit for {key}")
            if not row["symbol"] or not row["contract"]:
                raise ValueError(f"missing instrument for {key}")
            for field in ("raw_pnl_usd", "slip_pnl_usd", "orderflow_score"):
                if row.get(field) is not None and not math.isfinite(row[field]):
                    raise ValueError(f"invalid {field} for {key}")
        for trade in session["exits"]:
            if not trade["contract"] or not math.isfinite(trade["pnl_usd"]):
                raise ValueError("invalid exit amount or contract")


def walk_forward(sessions, start, end):
    """Use a rolling training prefix, including any sessions before the report window."""
    validate(sessions)
    history = []
    for session in sorted(sessions, key=lambda s: s["date"]):
        day = session["date"]
        if day > end:
            break
        rows = sorted(session["candidates"], key=lambda r: (r["ts_utc"], r["decision_id"]))
        if day >= start:
            _, _, policy = _fit_empirical_bayes_policy(history)
            picks, alternatives = [], []
            _, base, count = _evaluate_day_under_policy(rows, None, trace=picks)
            _, alt, other = _evaluate_day_under_policy(rows, policy, trace=alternatives)
            yield dict(date=day, exits=session["exits"], picks=picks, alternatives=alternatives,
                       champion_slip_pnl_usd=base, challenger_slip_pnl_usd=alt,
                       champion_trades=count, challenger_trades=other)
        history.extend(rows)


def names(rows):
    return ", ".join(r["decision_id"] for r in rows) or "none"


def dollars(amount):
    return f"{amount:+.2f}"


def report(root, start, end):
    sessions = json.loads((root / "sessions.json").read_text(encoding="utf-8"))
    days = list(walk_forward(sessions, start, end))
    if not days:
        raise ValueError("no sessions in this range")
    lines = [f"# Session review | {start} to {end}", "",
             "Offline simulation · USD after modeled slippage · one slot at a time", "",
             "| Day | Baseline picks | Challenger picks | Baseline $ | Challenger $ |",
             "|---|---|---|---:|---:|"]
    detail = []
    for day in days:
        trades, chosen = day["exits"], day["picks"]
        slip = day["champion_slip_pnl_usd"]
        b = trade_summary(trades)
        lines.append(f"| {day['date']} | {names(chosen)} | {names(day['alternatives'])} | "
                     f"{slip:+.2f} | {day['challenger_slip_pnl_usd']:+.2f} |")
        actual, simulated = Counter(), Counter()
        for t in trades:
            actual[t["contract"]] += t["pnl_usd"]
        for t in chosen:
            simulated[t["contract"]] += t["slip_pnl_usd"]
        detail.extend(["", f"### {day['date']}", "",
                       "| Contract | Booked exits $ | Booked $ | Baseline $ | Difference $ |",
                       "|---|---|---:|---:|---:|"])
        for key in sorted(actual.keys() | simulated.keys()):
            fills = ", ".join(dollars(t["pnl_usd"]) for t in trades if t["contract"] == key)
            booked = dollars(actual[key]) if key in actual else "—"
            replay = dollars(simulated[key]) if key in simulated else "—"
            detail.append(f"| {key} | {fills or '—'} | {booked} | {replay} | "
                          f"{actual[key]-simulated[key]:+.2f} |")
        unit = "trade" if b["trades"] == 1 else "trades"
        detail.append(f"| **Total** | **{b['trades']} {unit}** | **{b['realized']:+.2f}** | "
                      f"**{slip:+.2f}** | **{b['realized']-slip:+.2f}** |")
    ev = validation_evidence(days)
    lines.extend(["", "## Sensitivity", "",
                  f"Daily results differ on {ev['different_pnl_days']} of {ev['test_days']} days. "
                  f"Removing each policy's best day leaves {ev['champion_ex_best']:+.2f} USD "
                  f"for the baseline and {ev['challenger_ex_best']:+.2f} USD for the challenger.",
                  "", "## Booked exits minus baseline replay", "",
                  "Each partial exit counts as a trade. A dash means no matching record. "
                  "The difference uses zero for the missing side."])
    return "\n".join(lines + detail) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", nargs="?", type=date.fromisoformat, default=date(2026, 12, 7))
    parser.add_argument("end", nargs="?", type=date.fromisoformat, default=date(2026, 12, 11))
    parser.add_argument("--root", type=Path, default=ROOT / "examples", help="folder with sessions.json")
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("start must be on or before end")
    try:
        output = report(args.root, args.start.isoformat(), args.end.isoformat())
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(f"invalid session data ({exc})")
    sys.stdout.reconfigure(encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
