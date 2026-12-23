"""Data behind the /admin/dash dashboard: one JSON-serialisable dict per window.

Everything is computed from the local mirror; nothing here touches the network.
Rules that shape the numbers:

- The window is ``days`` calendar days ending today if today has a weight
  reading, otherwise yesterday. Today's diary is "in_progress": never counted
  as logged, flagged or missing.
- Weight fits use one point per day (mean of that day's readings), x = days
  since the window start, and skip every day inside a disruption period.
- The intake average uses every complete, logged day outside disruption
  periods, flagged or not. Unlogged days are missing data, never zero. A
  second figure without the "probably incomplete" days is a sensitivity check.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone

import numpy as np

from . import db, queries, stats
from .queries import QueryError

WINDOWS = (14, 30, 90)
MIN_READINGS = 8             # fewest days with a reading for a trend fit
MIN_INTAKE_DAYS = 7          # fewest usable diary days for implied maintenance
MIN_MEAN_DAYS = 5            # fewest logged days in a 7-day intake mean
KCAL_PER_LB = 3500           # energy density assumed for weight change
Z80 = 0.8416212335729143     # one-sided z for 80% power
STALE_AFTER = timedelta(hours=36)
MAX_DISRUPTIONS = 100
MAX_LABEL = 60

# Logging-quality checks (see day_flags).
LOW_ENTRIES = 5              # fewer entries than this is a "low entry count"
INCOMPLETE_KCAL_FRACTION = 0.6   # ...and below this share of the day's goal it is "probably incomplete"


# How to read window(): sent with the MCP tool so the numbers are not quoted without their basis.
NOTES = [
    "The window ends today if today has a weight reading, otherwise yesterday. Today's diary is 'in_progress' "
    "and is not counted as logged, flagged or missing.",
    "Fits use one point per day, skip disruption periods and need at least 8 readings. `trend.detectable` is "
    "whether the OLS rate is at least `mde_per_week` (the smallest rate detectable at 80% power).",
    "Intake averages cover every complete logged day outside disruption periods, flagged or not. "
    "`intake.without_incomplete` drops only 'probably incomplete' days and is a sensitivity check.",
    "Implied maintenance = average intake - weekly rate / 7 x 3,500 kcal/lb. Its range covers rate uncertainty "
    "only, not logging error.",
    "`sync.stale` uses the dashboard's 36-hour limit; `freshness.stale` uses the 26-hour limit of the other tools.",
]


# -- disruption periods ------------------------------------------------------

def list_disruptions(conn: sqlite3.Connection) -> list[dict]:
    return [
        {"id": r["id"], "from": r["start_date"], "to": r["end_date"], "label": r["label"]}
        for r in conn.execute("SELECT * FROM disruptions ORDER BY start_date, id")
    ]


def _clean_label(label: str) -> str:
    label = " ".join(str(label).split())
    if not label:
        raise QueryError("label is required")
    if len(label) > MAX_LABEL:
        raise QueryError(f"label is too long (max {MAX_LABEL} characters)")
    return label


def add_disruption(conn: sqlite3.Connection, start: str, end: str, label: str) -> dict:
    s, e = queries.parse_range(start, end, max_days=366)
    label = _clean_label(label)
    if conn.execute("SELECT COUNT(*) FROM disruptions").fetchone()[0] >= MAX_DISRUPTIONS:
        raise QueryError("too many disruption periods; remove one first")
    cur = conn.execute(
        "INSERT INTO disruptions (start_date, end_date, label, created_at) VALUES (?, ?, ?, ?)",
        (s.isoformat(), e.isoformat(), label, db.utcnow()),
    )
    return {"id": cur.lastrowid, "from": s.isoformat(), "to": e.isoformat(), "label": label}


def update_disruption(conn: sqlite3.Connection, disruption_id: int, start: str | None = None,
                      end: str | None = None, label: str | None = None) -> dict:
    """Change any of a period's dates or label; omitted fields keep their value."""
    row = conn.execute("SELECT * FROM disruptions WHERE id = ?", (disruption_id,)).fetchone()
    if row is None:
        raise QueryError(f"no disruption period with id {disruption_id}")
    if start is None and end is None and label is None:
        raise QueryError("nothing to change: give from_date, to_date or label")
    s, e = queries.parse_range(start or row["start_date"], end or row["end_date"], max_days=366)
    label = row["label"] if label is None else _clean_label(label)
    conn.execute("UPDATE disruptions SET start_date = ?, end_date = ?, label = ? WHERE id = ?",
                 (s.isoformat(), e.isoformat(), label, disruption_id))
    return {"id": disruption_id, "from": s.isoformat(), "to": e.isoformat(), "label": label}


def remove_disruption(conn: sqlite3.Connection, disruption_id: int) -> bool:
    return conn.execute("DELETE FROM disruptions WHERE id = ?", (disruption_id,)).rowcount > 0


def parse_seed(raw: str | None) -> list[tuple[str, str, str]]:
    """``"2026-12-23..2027-01-02 Christmas; 2027-02-10..2027-02-14 Trip"`` → [(from, to, label)]."""
    out = []
    for part in (raw or "").split(";"):
        part = part.strip()
        if not part:
            continue
        span, _, label = part.partition(" ")
        start, sep, end = span.partition("..")
        if not sep or not label.strip():
            raise ValueError(f"bad disruption seed {part!r}: expected 'YYYY-MM-DD..YYYY-MM-DD Label'")
        date.fromisoformat(start), date.fromisoformat(end)
        out.append((start, end, label.strip()))
    return out


def seed_disruptions(conn: sqlite3.Connection, seed: list[tuple[str, str, str]]) -> int:
    """Insert the configured periods once. Later removals are not undone by a restart."""
    if not seed or conn.execute("SELECT 1 FROM meta WHERE key = 'disruptions_seeded'").fetchone():
        return 0
    for start, end, label in seed:
        add_disruption(conn, start, end, label)
    conn.execute("INSERT INTO meta (key, value) VALUES ('disruptions_seeded', ?)", (db.utcnow(),))
    return len(seed)


# -- per-day checks ----------------------------------------------------------

def day_flags(t, goal_kcal: float | None) -> list[dict]:
    """Checks a logged day tripped. ``t`` is a daily_totals row.

    - incomplete: few entries AND kcal well under goal -> "probably incomplete";
      the only kind left out of the sensitivity average.
    - coarse: few entries but kcal normal or high (or no goal to compare with)
      -> "coarsely logged"; flagged, never excluded.
    - quick_add: any Quick Add -> "nutrients incomplete" (kcal are still counted).
    """
    out = []
    n, kcal = t["entry_count"], t["kcal"]
    if n < LOW_ENTRIES:
        count = f"{n} entr{'y' if n == 1 else 'ies'}"
        if goal_kcal and kcal is not None and kcal < INCOMPLETE_KCAL_FRACTION * goal_kcal:
            out.append({"kind": "incomplete", "verdict": "probably incomplete",
                        "text": f"{count}, {kcal:,.0f} kcal is {100 * kcal / goal_kcal:.0f}% of goal"})
        else:
            out.append({"kind": "coarse", "verdict": "coarsely logged",
                        "text": count + ("" if goal_kcal else ", no goal to compare with")})
    if t["quick_add_count"]:
        q = t["quick_add_count"]
        out.append({"kind": "quick_add", "verdict": "nutrients incomplete",
                    "text": f"{q} quick-add{'s' if q != 1 else ''}"})
    return out


def _r(v, nd=1):
    return None if v is None else round(float(v), nd)


def _mean(vals: list[float]) -> float | None:
    return sum(vals) / len(vals) if vals else None


# -- the window --------------------------------------------------------------

def _sync(conn: sqlite3.Connection, now: datetime) -> dict:
    fr = queries.freshness(conn, now)
    good = fr["last_successful_sync"]
    age = (now - datetime.fromisoformat(good)).total_seconds() / 3600 if good else None
    last = fr["last_attempt"] or {}
    return {
        "last_successful_sync": good,
        "age_hours": _r(age),
        "stale": age is None or age > STALE_AFTER.total_seconds() / 3600,
        "stale_after_hours": int(STALE_AFTER.total_seconds() // 3600),
        "last_attempt_failed": bool(last) and not last.get("ok"),
        "last_attempt_at": last.get("at"),
        "last_error_kind": last.get("error_kind"),
    }


def _trend(points: list[tuple[int, float]]) -> dict:
    """Fits over (day index, weight). Caller guarantees len(points) >= MIN_READINGS."""
    x = np.array([p[0] for p in points], dtype=float)
    y = np.array([p[1] for p in points], dtype=float)
    ols = stats.weekly(stats.ols_hac(x, y))
    ts = stats.weekly(stats.theil_sen(x, y))
    mk = stats.mann_kendall(y)
    mde = (stats.Z975 + Z80) * ols["se_per_week"]
    signs = [int(np.sign(ols["slope_per_day"])), int(np.sign(ts["slope_per_day"])), int(np.sign(mk["s"]))]
    mean_w = float(y.mean())
    return {
        "n": len(points),
        "first_index": points[0][0],
        "last_index": points[-1][0],
        "span_days": points[-1][0] - points[0][0],
        "mean_weight_lb": _r(mean_w, 2),
        "ols": {
            "intercept": _r(ols["intercept"], 3),  # at day index 0 (window start)
            "slope_per_day": _r(ols["slope_per_day"], 4),
            "slope_per_week": _r(ols["slope_per_week"], 3),
            "se_per_day": _r(ols["se_per_day"], 4),
            "se_per_week": _r(ols["se_per_week"], 3),
            "ci95_per_week": [_r(v, 3) for v in ols["ci95_per_week"]],
            "p_value": _r(ols["p_value"], 4),
            "r_squared": _r(ols["r_squared"], 3),
            "residual_sd": _r(ols["residual_sd"], 3),
            "hac_lag": ols["hac_lag"],
        },
        "theil_sen": {
            "slope_per_day": _r(ts["slope_per_day"], 4),
            "slope_per_week": _r(ts["slope_per_week"], 3),
            "ci95_per_week": [_r(v, 3) for v in ts["ci95_per_week"]],
        },
        "mann_kendall": {
            "s": mk["s"], "var_s": _r(mk["var_s"], 2), "z": _r(mk["z"], 3),
            "tau": _r(mk["tau"], 3), "p_value": _r(mk["p_value"], 4),
        },
        "pct_bw_per_week": _r(100 * ols["slope_per_week"] / mean_w, 3),
        "mde_per_week": _r(mde, 3),
        "mde_power": 0.8,
        "detectable": abs(ols["slope_per_week"]) >= mde,
        "directions_agree": signs[0] != 0 and len(set(signs)) == 1,
        "directions": dict(zip(("ols", "theil_sen", "mann_kendall"), signs)),
    }


def window(conn: sqlite3.Connection, days: int, today: date, now: datetime | None = None) -> dict:
    if days not in WINDOWS:
        raise QueryError(f"days must be one of {', '.join(map(str, WINDOWS))}")
    now = now or datetime.now(timezone.utc)
    ends_today = conn.execute("SELECT 1 FROM weights WHERE date = ?", (today.isoformat(),)).fetchone() is not None
    end = today if ends_today else today - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    lo = min(start - timedelta(days=6), end - timedelta(days=34))  # rolling means and the 28-day comparison

    weights = {
        date.fromisoformat(r[0]): (r[1], r[2]) for r in conn.execute(
            "SELECT date, AVG(weight_lb), COUNT(*) FROM weights WHERE date BETWEEN ? AND ? GROUP BY date",
            (lo.isoformat(), end.isoformat()))
    }
    totals = {
        date.fromisoformat(r["date"]): r for r in conn.execute(
            "SELECT * FROM daily_totals WHERE date BETWEEN ? AND ?", (lo.isoformat(), end.isoformat()))
    }
    goals = {r["day_of_week"]: r["kcal"] for r in conn.execute("SELECT day_of_week, kcal FROM goals")}
    disruptions = list_disruptions(conn)
    spans = [(date.fromisoformat(d["from"]), date.fromisoformat(d["to"]), d) for d in disruptions]

    def disruption_of(d: date) -> dict | None:
        return next((x for s, e, x in spans if s <= d <= e), None)

    def mean7(d: date) -> tuple[float | None, int]:
        vals = [weights[k][0] for k in (d - timedelta(days=i) for i in range(7)) if k in weights]
        return _mean(vals), len(vals)

    def goal_of(d: date) -> float | None:
        return goals.get(queries.WEEKDAYS[d.weekday()])

    # Diary state for every day we may need (the window plus 6 days of lead-in).
    diary: dict[date, dict] = {}
    d = start - timedelta(days=6)
    while d <= end:
        t = totals.get(d)
        if t is None:
            info = {"status": "not_synced", "flags": []}
        elif d == today:
            info = {"status": "in_progress", "flags": []}
        elif t["entry_count"] == 0:
            info = {"status": "unlogged", "flags": []}
        else:
            info = {"status": "logged", "flags": day_flags(t, goal_of(d))}
        info["t"] = t
        info["disrupted"] = disruption_of(d) is not None
        info["logged_kcal"] = t["kcal"] if info["status"] == "logged" else None
        info["incomplete"] = any(f["kind"] == "incomplete" for f in info["flags"])
        # in the intake average: every complete logged day outside a disruption, flagged or not
        info["usable"] = info["logged_kcal"] is not None and not info["disrupted"]
        diary[d] = info
        d += timedelta(days=1)

    out_days, fit_points, flagged = [], [], []
    for i in range(days):
        d = start + timedelta(days=i)
        info, t, dis = diary[d], diary[d]["t"], disruption_of(d)
        w = weights.get(d)
        m, m_n = mean7(d) if w else (None, 0)
        recent = [diary[k]["logged_kcal"] for k in (d - timedelta(days=j) for j in range(7))
                  if diary[k]["logged_kcal"] is not None]
        has_entries = t is not None and t["entry_count"] > 0
        day = {
            "date": d.isoformat(),
            "weight_lb": _r(w[0], 2) if w else None,
            "readings": w[1] if w else 0,
            "mean7_lb": _r(m, 2),
            "mean7_days": m_n,
            "diary": info["status"],
            "entry_count": t["entry_count"] if t is not None else None,
            "quick_adds": t["quick_add_count"] if t is not None else None,
            **{k: (_r(t[k]) if has_entries else None)
               for k in ("kcal", "protein", "carbs", "fat", "fibre", "sodium")},
            # trailing 7-day mean of all logged days; absent when too few of the 7 are logged
            "kcal_mean7": _r(_mean(recent)) if len(recent) >= MIN_MEAN_DAYS else None,
            "kcal_mean7_days": len(recent),
            "goal_kcal": goal_of(d),
            "flags": [f["text"] for f in info["flags"]],
            "probably_incomplete": info["incomplete"],
            "disruption": dis["label"] if dis else None,
            "in_intake_average": info["usable"],
            "in_fit": bool(w) and dis is None,
        }
        out_days.append(day)
        if day["in_fit"]:
            fit_points.append((i, w[0]))
        if info["flags"]:
            flagged.append({
                "date": day["date"], "kcal": day["kcal"], "entry_count": day["entry_count"],
                "reasons": day["flags"], "verdicts": list(dict.fromkeys(f["verdict"] for f in info["flags"])),
                "probably_incomplete": info["incomplete"], "in_disruption": dis is not None,
            })

    # -- coverage
    complete = [x for x in out_days if x["diary"] != "in_progress"]
    n_weighed = sum(1 for x in out_days if x["weight_lb"] is not None)
    n_disrupted = sum(1 for x in out_days if x["disruption"])
    coverage = {
        "days": days,
        "weighed": n_weighed,
        "diary_days": len(complete),
        "logged": sum(1 for x in complete if x["diary"] == "logged"),
        "flagged": len(flagged),
        "unlogged": sum(1 for x in complete if x["diary"] == "unlogged"),
        "not_synced": sum(1 for x in complete if x["diary"] == "not_synced"),
        "in_progress": days - len(complete),
        "disrupted": n_disrupted,
        "fit_readings": len(fit_points),
    }

    # -- 7-day mean tile
    end_mean, end_n = mean7(end)

    def versus(back: int) -> dict:
        m, n = mean7(end - timedelta(days=back))
        return {"days_back": back, "mean_lb": _r(m, 2), "days": n,
                "delta_lb": _r(end_mean - m, 2) if m is not None and end_mean is not None else None}

    mean_tile = {"mean_lb": _r(end_mean, 2), "days": end_n, "as_of": end.isoformat(),
                 "vs": [versus(7), versus(28)]}

    # -- trend
    trend, trend_unavailable = None, None
    if len(fit_points) >= MIN_READINGS:
        trend = _trend(fit_points)
    else:
        trend_unavailable = {
            "reason": "all_disrupted" if n_disrupted == days else
                      "disruption" if n_weighed >= MIN_READINGS else "too_few",
            "weighed": n_weighed, "usable": len(fit_points), "needed": MIN_READINGS,
        }

    # -- intake: all logged days lead; the figure without "probably incomplete" days is a sensitivity check
    def intake_over(sel: list[dict]) -> dict:
        goal_days = [x["goal_kcal"] for x in sel if x["goal_kcal"] is not None]
        avg = _mean([x["kcal"] for x in sel])
        goal_avg = _mean(goal_days) if sel and len(goal_days) == len(sel) else None
        return {"avg_kcal": _r(avg, 0), "days": len(sel), "goal_kcal": _r(goal_avg, 0),
                "goal_varies": len(set(goal_days)) > 1,
                "gap_kcal": _r(avg - goal_avg, 0) if avg is not None and goal_avg is not None else None}

    usable = [x for x in out_days if x["in_intake_average"]]
    avg = _mean([x["kcal"] for x in usable])
    n_incomplete = sum(1 for x in usable if x["probably_incomplete"])
    intake = {
        **intake_over(usable),
        "flagged_days": sum(1 for x in usable if x["flags"]),
        "incomplete_days": n_incomplete,
        "without_incomplete": intake_over([x for x in usable if not x["probably_incomplete"]]) if n_incomplete else None,
        "disrupted_excluded": sum(1 for x in out_days if x["diary"] == "logged" and x["disruption"]),
    }

    # -- implied maintenance: intake minus the energy in the fitted weight change
    maintenance = None
    if trend and avg is not None and len(usable) >= MIN_INTAKE_DAYS:
        per_day = lambda wk: avg - wk / 7 * KCAL_PER_LB  # noqa: E731
        lo_wk, hi_wk = trend["ols"]["ci95_per_week"]
        maintenance = {
            "kcal": _r(per_day(trend["ols"]["slope_per_week"]), 0),
            "range_kcal": sorted([_r(per_day(lo_wk), 0), _r(per_day(hi_wk), 0)]),
            "kcal_per_lb": KCAL_PER_LB,
            "intake_days": len(usable),
        }

    for dsp in disruptions:
        dsp["overlaps_window"] = dsp["from"] <= end.isoformat() and dsp["to"] >= start.isoformat()

    return {
        "window": {"days": days, "from": start.isoformat(), "to": end.isoformat(),
                   "today": today.isoformat(), "ends_today": ends_today},
        "sync": _sync(conn, now),
        "days": out_days,
        "coverage": coverage,
        "mean7": mean_tile,
        "trend": trend,
        "trend_unavailable": trend_unavailable,
        "intake": intake,
        "maintenance": maintenance,
        "maintenance_needs_days": MIN_INTAKE_DAYS,
        "flagged": sorted(flagged, key=lambda f: f["date"], reverse=True),
        "flag_rules": {"low_entries": LOW_ENTRIES, "incomplete_kcal_pct": round(100 * INCOMPLETE_KCAL_FRACTION)},
        "disruptions": disruptions,
    }
