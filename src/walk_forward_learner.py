"""Single-slot replay and policy fitting extracted from The Luke Project."""
import json
from datetime import datetime, timezone
from typing import Any

_CORE_ETFS = frozenset({"SPY", "QQQ", "IWM"})
_SECTOR_ETFS = frozenset({"SMH", "XLF"})
_UTC_ISO_CACHE: dict[str, datetime | None] = {}


def parse_utc_iso(iso_ts: str | None) -> datetime | None:
    if not iso_ts or not isinstance(iso_ts, str):
        return None
    if iso_ts in _UTC_ISO_CACHE:
        return _UTC_ISO_CACHE[iso_ts]
    s = iso_ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        res = None
    else:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        res = dt.astimezone(timezone.utc)
    if len(_UTC_ISO_CACHE) >= 32768:
        _UTC_ISO_CACHE.clear()
    _UTC_ISO_CACHE[iso_ts] = res
    return res


def classify_asset_tier(symbol: str) -> str:
    s = symbol.strip().upper()
    if s in ("SPXW", "SPX"):
        return "SPXW_INDEX"
    if s in _CORE_ETFS:
        return "CORE_ETF"
    if s in _SECTOR_ETFS:
        return "SECTOR_ETF"
    return "MAG7_SINGLE_STOCK"


def classify_tod_bucket(et_hhmm: str) -> str:
    hm = (et_hhmm or "10:00")[:5]
    if hm < "11:00":
        return "MORNING_DRIVE"
    if hm < "13:30":
        return "MIDDAY_STRUCTURAL"
    if hm < "15:35":
        return "AFTERNOON_TREND"
    return "LATE_MOC"


def _compute_tp1_from_mult(entry_ask: float, cand_mult: float) -> float:
    cand_tp = round(entry_ask * cand_mult, 2)
    if 1.22 <= entry_ask < 1.85 and 1.95 <= cand_tp <= 2.12:
        cand_tp = 1.92
    return cand_tp


def _bucket_key_for_row(row: dict[str, Any]) -> str:
    sym = str(row.get("symbol") or "").upper()
    tier = classify_asset_tier(sym)
    lane = str(row.get("lane") or "LANE_A")
    tod = classify_tod_bucket(str(row.get("et_hhmm") or "10:00"))
    return f"{tier}|{lane}|{tod}"


def _tp_gex_bucket_for_row(row: dict[str, Any]) -> str:
    tier = classify_asset_tier(str(row.get("symbol") or ""))
    grp = "SINGLE_OR_SECTOR" if tier in ("SECTOR_ETF", "MAG7_SINGLE_STOCK") else "CORE_ETF"
    gex_s = "NEG_GEX" if "NEG" in str(row.get("gex_regime") or "").upper() else "POS_GEX"
    return f"{grp}|{gex_s}"


def _parse_features_dict(row: dict[str, Any]) -> dict[str, Any]:
    if isinstance(row.get("features"), dict):
        return row["features"]
    raw = row.get("features_json")
    if isinstance(raw, str) and raw:
        try:
            d = json.loads(raw)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}
    return {}


def _is_folding_ribbon_counterfactual(row: dict[str, Any]) -> bool:
    feats = _parse_features_dict(row)
    rib = str(feats.get("ribbon_5m_bias") or "").upper()
    if rib == "FOLDING":
        return True
    r_head = str(feats.get("reason_head") or "").upper()
    return "IS FOLDING" in r_head


def _counterfactual_tp_pnl(row: dict[str, Any], cand_mult: float, *, use_slip: bool = True) -> float:
    feats = _parse_features_dict(row)
    grid = feats.get("tp_grid_slip_pnl" if use_slip else "tp_grid_raw_pnl")
    mk = f"{cand_mult:.2f}"
    if isinstance(grid, dict) and mk in grid and grid[mk] is not None:
        return float(grid[mk])

    entry_ask = float(row.get("entry_ask") or 0.0)
    mfe = float(row.get("mfe_bid") or 0.0)
    base_pnl = float(row.get("slip_pnl_usd" if use_slip else "raw_pnl_usd") or 0.0)
    if entry_ask <= 0 or mfe <= 0:
        return base_pnl
    in_px = float(row.get("slip_entry_px") or entry_ask) if use_slip else entry_ask
    cur_tp = float(row.get("tp1") or round(entry_ask * 1.38, 2))
    cand_tp = _compute_tp1_from_mult(entry_ask, cand_mult)
    if cand_tp <= cur_tp + 1e-6:
        if mfe >= cand_tp:
            return round((cand_tp - in_px) * 100.0, 2)
        return base_pnl
    # Upward TP candidate without pre-simulated grid: never inherit cur_tp profit when mfe < cand_tp!
    if mfe >= cand_tp:
        return round((cand_tp - in_px) * 100.0, 2)
    orig_rsn = str(row.get("slip_exit_reason" if use_slip else "raw_exit_reason") or "")
    if "TP_HIT" in orig_rsn:
        return 0.0
    return base_pnl


def _fit_empirical_bayes_policy(train_rows: list[dict[str, Any]], *, prior_kappa: float = 12.0) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """
    Estimate ranking adjustments on earlier sessions only.
    Returns `(bucket_posteriors, veto_value_added, policy)`.
    """
    setup_buckets: dict[str, list[float]] = {}
    raw_buckets: dict[str, list[float]] = {}
    room_buckets: dict[str, list[float]] = {}
    tp_rows_by_bucket: dict[str, list[dict[str, Any]]] = {}
    veto_buckets: dict[str, list[float]] = {}
    folding_ss_ribbon_vals: list[float] = []

    for r in train_rows:
        if r.get("slip_pnl_usd") is None:
            continue
        slip_v = float(r["slip_pnl_usd"])
        raw_v = float(r["raw_pnl_usd"] if r.get("raw_pnl_usd") is not None else slip_v)
        st = str(r.get("action_state") or "")
        if st in ("TAKEN_SETUP", "RANKED_BACKUP_SETUP"):
            bk = _bucket_key_for_row(r)
            setup_buckets.setdefault(bk, []).append(slip_v)
            raw_buckets.setdefault(bk, []).append(raw_v)
            rk = f"{r.get('room_source') or 'CHART'}|{r.get('room_alignment') or 'NEUTRAL'}"
            room_buckets.setdefault(rk, []).append(slip_v)
            if classify_asset_tier(str(r.get("symbol") or "")) != "SPXW_INDEX" and r.get("mfe_bid") is not None:
                tp_rows_by_bucket.setdefault(_tp_gex_bucket_for_row(r), []).append(r)
        elif st == "VETOED_GATE":
            vg = str(r.get("veto_gate") or "UNKNOWN")
            veto_buckets.setdefault(vg, []).append(slip_v)
            if vg == "SINGLE_STOCK_5M_RIBBON" and _is_folding_ribbon_counterfactual(r):
                folding_ss_ribbon_vals.append(slip_v)

    bucket_posteriors: dict[str, Any] = {}
    rank_bonus_by_bucket: dict[str, float] = {}
    min_score_boost_by_bucket: dict[str, float] = {}

    for bk, vals in sorted(setup_buckets.items()):
        n = len(vals)
        mean_slip = sum(vals) / n
        mean_raw = sum(raw_buckets[bk]) / n
        wins = sum(1 for x in vals if x > 0)
        shrunk = (n * mean_slip) / (n + prior_kappa)
        win_post = (wins + 3.0) / (n + 6.0)  # Beta(3, 3) neutral 50% prior
        bucket_posteriors[bk] = {
            "n": n,
            "wins_after_slip": wins,
            "posterior_win_prob": round(win_post, 4),
            "sample_mean_raw_usd": round(mean_raw, 2),
            "sample_mean_slip_usd": round(mean_slip, 2),
            "shrunk_expectancy_slip_usd": round(shrunk, 2),
        }
        rank_bonus_by_bucket[bk] = round(max(-1.5, min(1.5, shrunk / 25.0)), 4)
        if n >= 4 and shrunk < -6.0:
            min_score_boost_by_bucket[bk] = 0.025

    room_posteriors: dict[str, Any] = {}
    room_bonus_by_source: dict[str, float] = {}
    for rk, vals in sorted(room_buckets.items()):
        n = len(vals)
        mean_s = sum(vals) / n
        wins_r = sum(1 for x in vals if x > 0)
        shrunk_r = (n * mean_s) / (n + prior_kappa)
        room_posteriors[rk] = {
            "n": n,
            "wins_after_slip": wins_r,
            "posterior_win_prob": round((wins_r + 3.0) / (n + 6.0), 4),
            "sample_mean_slip_usd": round(mean_s, 2),
            "shrunk_expectancy_slip_usd": round(shrunk_r, 2),
        }
        room_bonus_by_source[rk] = round(max(-1.0, min(1.0, shrunk_r / 30.0)), 4)

    veto_value_added: dict[str, Any] = {}
    relax_vetoes: list[str] = []
    for vg, vals in sorted(veto_buckets.items()):
        n = len(vals)
        avoided_sum = -sum(vals)  # Positive = veto saved us from losing trades!
        shrunk_saved_per_hit = (n * (avoided_sum / n)) / (n + prior_kappa)
        would_win = sum(1 for x in vals if x > 0)
        status = "VALIDATED_PROTECTOR" if avoided_sum >= 0 else ("CHOKING_WINNERS_WATCH" if (n >= 10 and shrunk_saved_per_hit < -3.0) else "NEUTRAL_SAMPLE_GROWING")
        if vg == "SINGLE_STOCK_5M_RIBBON" and len(folding_ss_ribbon_vals) >= 15:
            nf = len(folding_ss_ribbon_vals)
            fold_avoided = -sum(folding_ss_ribbon_vals)
            fold_shrunk = (nf * (fold_avoided / nf)) / (nf + prior_kappa)
            if fold_shrunk < -1.50:
                relax_vetoes.append("SINGLE_STOCK_5M_RIBBON")
                status = "RELAXED_FOLDING_PULLBACK"
        elif vg == "CROSS_INDEX_BIAS_15M" and n >= 25 and shrunk_saved_per_hit < -1.50:
            relax_vetoes.append("CROSS_INDEX_BIAS_15M")
            status = "RELAXED_OWN_15M_CONFIRMED"
        veto_value_added[vg] = {
            "n_vetoed": n,
            "counterfactual_wins_blocked": would_win,
            "net_slip_loss_avoided_usd": round(avoided_sum, 2),
            "shrunk_value_saved_per_veto_usd": round(shrunk_saved_per_hit, 2),
            "verdict": status,
        }

    tp1_mult_by_bucket: dict[str, float] = {}
    for tbk, t_rows in sorted(tp_rows_by_bucket.items()):
        n_t = len(t_rows)
        if n_t < 5:
            continue
        base_mean = sum(float(x["slip_pnl_usd"]) for x in t_rows) / n_t
        best_gain = 0.0
        best_m: float | None = None
        for m_cand in (1.28, 1.33, 1.38, 1.44, 1.50):
            cand_mean = sum(_counterfactual_tp_pnl(x, m_cand, use_slip=True) for x in t_rows) / n_t
            shrunk_gain = (n_t * (cand_mean - base_mean)) / (n_t + 8.0)
            if shrunk_gain >= 2.00 and shrunk_gain > best_gain:
                best_gain = shrunk_gain
                best_m = m_cand
        if best_m is not None:
            tp1_mult_by_bucket[tbk] = best_m

    policy = {
        "prior_kappa": prior_kappa,
        "rank_bonus_by_bucket": rank_bonus_by_bucket,
        "room_bonus_by_source": room_bonus_by_source,
        "room_posteriors": room_posteriors,
        "min_score_boost_by_bucket": min_score_boost_by_bucket,
        "relax_vetoes": sorted(set(relax_vetoes)),
        "tp1_mult_by_bucket": tp1_mult_by_bucket,
    }
    return bucket_posteriors, veto_value_added, policy


def _evaluate_day_under_policy(day_rows: list[dict[str, Any]], policy: dict[str, Any] | None, *, trace: list | None = None) -> tuple[float, float, int]:
    """
    Simulate causal single-slot selection across `day_rows` using exact `exit_ts_utc` occupancy:
      - Champion (`policy=None`): requires a scanner-selected `TAKEN_SETUP`.
      - Challenger (`policy` dict): applies `relax_vetoes`, `tp1_mult_by_bucket`, `min_score_boost_by_bucket`,
        `room_bonus_by_source`, and `rank_bonus_by_bucket`.
    Returns `(raw_pnl_usd, slip_pnl_usd, trades_taken)`.
    """
    relax_set = frozenset((policy or {}).get("relax_vetoes") or ())
    by_slot: dict[str, list[dict[str, Any]]] = {}
    for r in day_rows:
        if r.get("slip_pnl_usd") is None:
            continue
        st = str(r.get("action_state") or "")
        if st in ("TAKEN_SETUP", "RANKED_BACKUP_SETUP"):
            by_slot.setdefault(str(r["ts_utc"]), []).append(r)
        elif policy is not None and st == "VETOED_GATE":
            vg = str(r.get("veto_gate") or "")
            otype = str(r.get("option_type") or "call").lower()
            req_bias = "calls" if otype == "call" else "puts"
            if vg == "SINGLE_STOCK_5M_RIBBON" and "SINGLE_STOCK_5M_RIBBON" in relax_set:
                if _is_folding_ribbon_counterfactual(r) and str(r.get("day_bias_side") or "").lower() == req_bias:
                    by_slot.setdefault(str(r["ts_utc"]), []).append(r)
            elif vg == "CROSS_INDEX_BIAS_15M" and "CROSS_INDEX_BIAS_15M" in relax_set:
                if str(r.get("day_bias_side") or "").lower() == req_bias:
                    by_slot.setdefault(str(r["ts_utc"]), []).append(r)

    raw_tot = 0.0
    slip_tot = 0.0
    n_trades = 0
    busy_until_ep = 0.0
    tp_map = (policy or {}).get("tp1_mult_by_bucket") or {}

    for ts_k in sorted(by_slot.keys()):
        dt_s = parse_utc_iso(ts_k)
        ep_s = dt_s.timestamp() if dt_s is not None else 0.0
        if ep_s < busy_until_ep:
            continue
        cands = by_slot[ts_k]
        # A backup can be re-ranked only after the scanner has confirmed a leader.
        # Otherwise an armed but unconfirmed tick would occupy the replay slot.
        taken = [c for c in cands if c["action_state"] == "TAKEN_SETUP"]
        chosen: dict[str, Any] | None = None
        if policy is None:
            if not taken:
                continue
            chosen = taken[0]
        else:
            if not taken:
                cands = [c for c in cands if c["action_state"] != "RANKED_BACKUP_SETUP"]
            boosts = policy.get("min_score_boost_by_bucket") or {}
            bonuses = policy.get("rank_bonus_by_bucket") or {}
            r_bonuses = policy.get("room_bonus_by_source") or {}
            eligible = []
            for c in cands:
                bk = _bucket_key_for_row(c)
                req_boost = float(boosts.get(bk) or 0.0)
                base_min = 0.015 if classify_asset_tier(str(c["symbol"])) in ("SECTOR_ETF", "MAG7_SINGLE_STOCK") else 0.0
                if req_boost > 0.0 and float(c.get("orderflow_score") or 0.0) < (base_min + req_boost):
                    continue
                rk = f"{c.get('room_source') or 'CHART'}|{c.get('room_alignment') or 'NEUTRAL'}"
                base_rank = 1.0 if c["action_state"] == "TAKEN_SETUP" else (0.5 if c["action_state"] == "RANKED_BACKUP_SETUP" else 0.25)
                score_rank = base_rank + float(bonuses.get(bk) or 0.0) + float(r_bonuses.get(rk) or 0.0) + float(c.get("orderflow_score") or 0.0)
                eligible.append((score_rank, c))
            if eligible:
                eligible.sort(key=lambda it: it[0], reverse=True)
                chosen = eligible[0][1]

        if chosen is not None:
            if trace is not None:
                trace.append(chosen)
            exit_utc = chosen.get("exit_ts_utc")
            tbk_c = _tp_gex_bucket_for_row(chosen)
            if policy is not None and tbk_c in tp_map and classify_asset_tier(str(chosen["symbol"])) != "SPXW_INDEX":
                m_c = float(tp_map[tbk_c])
                # Legacy graded rows have no alternative exit timestamp.
                exits = _parse_features_dict(chosen).get("tp_grid_exit_utc") or {}
                exit_utc = exits.get(f"{m_c:.2f}") or exit_utc
                raw_tot += _counterfactual_tp_pnl(chosen, m_c, use_slip=False)
                slip_tot += _counterfactual_tp_pnl(chosen, m_c, use_slip=True)
            else:
                raw_tot += float(chosen.get("raw_pnl_usd") or 0.0)
                slip_tot += float(chosen.get("slip_pnl_usd") or 0.0)
            n_trades += 1
            dt_ex = parse_utc_iso(str(exit_utc or ""))
            if dt_ex is not None and dt_ex.timestamp() > ep_s:
                busy_until_ep = dt_ex.timestamp() + 1.0
            else:
                busy_until_ep = ep_s + (180.0 if str(chosen["symbol"]) in ("SPXW", "SPX") else 600.0)

    return round(raw_tot, 2), round(slip_tot, 2), n_trades
