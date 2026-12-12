"""Summaries of booked exits and paired out-of-sample sessions."""
from collections import Counter


def trade_summary(rows):
    """Each ledger exit is a trade, including every partial. Never rescale booked P&L."""
    rows = list(rows)
    modes = Counter()
    for row in rows:
        modes[row.get("mode") or row.get("exec_mode") or "unknown"] += float(row["pnl_usd"])
    return dict(trades=len(rows), wins=sum(float(r["pnl_usd"]) > 0 for r in rows),
                losses=sum(float(r["pnl_usd"]) < 0 for r in rows),
                flat=sum(float(r["pnl_usd"]) == 0 for r in rows),
                realized=round(sum(modes.values()), 2),
                by_mode={k: round(v, 2) for k, v in modes.items()})


def validation_evidence(days):
    """Leave-one-day-out sensitivity of the reported OOS returns, without refitting."""
    base = [d["champion_slip_pnl_usd"] for d in days]
    alt = [d["challenger_slip_pnl_usd"] for d in days]
    delta = [a-b for a, b in zip(alt, base)]
    return dict(test_days=len(days), champion_trades=sum(d["champion_trades"] for d in days),
                challenger_trades=sum(d["challenger_trades"] for d in days),
                different_pnl_days=sum(abs(x) >= .005 for x in delta),
                champion_ex_best=round(sum(base)-max(base, default=0), 2),
                challenger_ex_best=round(sum(alt)-max(alt, default=0), 2),
                advantage_ex_best_delta=round(sum(delta)-max(delta, default=0), 2))
