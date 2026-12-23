from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from starlette.testclient import TestClient

from mfp_connector import dash, db, server
from mfp_connector.config import ConfigError, Settings
from mfp_connector.queries import QueryError
from mfp_connector.server import build_asgi, make_session, valid_session

TODAY = date(2026, 3, 31)
NOW = datetime(2026, 3, 31, 9, 0, tzinfo=timezone.utc)
TOKEN, ADMIN = "t" * 40, "a" * 40


def add_weight(conn, d: date, lb: float):
    conn.execute("INSERT INTO weights VALUES (?, ?, ?, 'test', NULL, 'x')", (f"w{d}-{lb}", d.isoformat(), lb))


def add_day(conn, d: date, kcal=None, entries=12, sodium=2000.0, fibre=25.0, quick=0):
    """A fetched diary day; kcal=None means synced but nothing logged."""
    n = entries if kcal is not None else 0
    conn.execute("INSERT INTO diary_days VALUES (?, ?, 'x')", (d.isoformat(), n))
    for i in range(n):
        conn.execute(
            "INSERT INTO diary_entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"{d}-{i}", d.isoformat(), "Lunch", 1, "food", None, 1, "1 x", kcal / n, 5, 10, 3,
             fibre / n if fibre is not None else None, sodium / n if sodium is not None else None, 1,
             int(i < quick), None, None, "{}", "x"))


def fill(conn, days=14, end=TODAY - timedelta(days=1), slope=-0.2, kcal=1700):
    for i in range(days):
        d = end - timedelta(days=days - 1 - i)
        add_weight(conn, d, 300 + slope * i + (0.3 if i % 2 else -0.3))
        add_day(conn, d, kcal)
    conn.executemany("INSERT INTO goals (day_of_week, kcal, fetched_at) VALUES (?, 1900, 'x')",
                     [(w,) for w in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")])
    run = db.start_run(conn, "nightly", (NOW - timedelta(hours=5)).isoformat())
    db.finish_run(conn, run, True)


def test_window_ends_yesterday_until_today_is_weighed(conn):
    fill(conn)
    w = dash.window(conn, 14, TODAY, NOW)
    assert w["window"] == {"days": 14, "from": "2026-03-17", "to": "2026-03-30", "today": "2026-03-31",
                           "ends_today": False}
    add_weight(conn, TODAY, 297.0)
    add_day(conn, TODAY, 400, entries=2)
    w = dash.window(conn, 14, TODAY, NOW)
    assert w["window"]["to"] == "2026-03-31" and w["days"][-1]["diary"] == "in_progress"
    # today's partial diary is neither flagged nor averaged nor counted as a diary day
    assert w["days"][-1]["flags"] == [] and not w["days"][-1]["in_intake_average"]
    assert w["coverage"]["diary_days"] == 13 and w["coverage"]["in_progress"] == 1


def test_trend_tiles_and_detection_floor(conn):
    fill(conn)
    w = dash.window(conn, 14, TODAY, NOW)
    t = w["trend"]
    assert w["coverage"]["weighed"] == 14 and t["n"] == 14 and w["trend_unavailable"] is None
    assert t["ols"]["slope_per_week"] == pytest.approx(7 * t["ols"]["slope_per_day"], abs=2e-3) and t["ols"]["slope_per_week"] < 0
    assert t["mde_per_week"] == pytest.approx((1.959964 + 0.841621) * t["ols"]["se_per_week"], abs=2e-3)
    assert t["detectable"] == (abs(t["ols"]["slope_per_week"]) >= t["mde_per_week"])
    assert t["directions_agree"] and set(t["directions"].values()) == {-1}
    assert w["intake"] == {"avg_kcal": 1700, "days": 14, "goal_kcal": 1900, "goal_varies": False, "gap_kcal": -200,
                           "flagged_excluded": 0, "avg_kcal_with_flagged": 1700, "days_with_flagged": 14,
                           "disrupted_excluded": 0}
    m = w["maintenance"]
    assert m["kcal"] == pytest.approx(1700 - t["ols"]["slope_per_week"] / 7 * 3500, abs=1)
    assert m["range_kcal"][0] <= m["kcal"] <= m["range_kcal"][1] and m["intake_days"] == 14
    assert not w["sync"]["stale"] and not w["sync"]["last_attempt_failed"]


def test_mean_tile_reports_basis_and_missing_comparisons(conn):
    fill(conn)
    m = dash.window(conn, 14, TODAY, NOW)["mean7"]
    assert m["days"] == 7 and m["as_of"] == "2026-03-30"
    assert m["vs"][0]["days"] == 7 and m["vs"][0]["delta_lb"] == pytest.approx(-1.4, abs=0.3)
    assert m["vs"][1] == {"days_back": 28, "mean_lb": None, "days": 0, "delta_lb": None}


def test_too_few_readings_suppresses_trend_and_maintenance(conn):
    fill(conn)
    conn.execute("DELETE FROM weights WHERE date < '2026-03-26'")
    w = dash.window(conn, 14, TODAY, NOW)
    assert w["trend"] is None and w["maintenance"] is None
    assert w["trend_unavailable"] == {"reason": "too_few", "weighed": 5, "usable": 5, "needed": 8}


def test_rolling_mean_exists_only_on_reading_days(conn):
    fill(conn)
    conn.execute("DELETE FROM weights WHERE date = '2026-03-25'")
    days = {d["date"]: d for d in dash.window(conn, 14, TODAY, NOW)["days"]}
    assert days["2026-03-25"]["weight_lb"] is None and days["2026-03-25"]["mean7_lb"] is None
    assert days["2026-03-26"]["mean7_days"] == 6


def test_unlogged_and_unsynced_days_are_missing_not_zero(conn):
    fill(conn)
    conn.execute("DELETE FROM diary_entries WHERE date = '2026-03-20'")
    conn.execute("UPDATE diary_days SET entry_count = 0 WHERE date = '2026-03-20'")
    conn.execute("DELETE FROM diary_entries WHERE date = '2026-03-21'")
    conn.execute("DELETE FROM diary_days WHERE date = '2026-03-21'")
    w = dash.window(conn, 14, TODAY, NOW)
    days = {d["date"]: d for d in w["days"]}
    assert days["2026-03-20"]["diary"] == "unlogged" and days["2026-03-20"]["kcal"] is None
    assert days["2026-03-21"]["diary"] == "not_synced" and days["2026-03-21"]["kcal"] is None
    assert w["intake"]["avg_kcal"] == 1700 and w["intake"]["days"] == 12
    assert (w["coverage"]["logged"], w["coverage"]["unlogged"], w["coverage"]["not_synced"]) == (12, 1, 1)


@pytest.mark.parametrize("kwargs,reason,verdict", [
    ({"entries": 9}, "9 entries", "probably under-logged"),
    ({"sodium": 66.0}, "66 mg sodium", "probably under-logged"),
    ({"fibre": 9.6}, "9.6 g fibre", "probably under-logged"),  # never rounded up to the limit
    ({"fibre": None}, "no fibre recorded", "probably under-logged"),
    ({"quick": 1}, "1 quick-add", "nutrients incomplete"),
])
def test_flag_rules(conn, kwargs, reason, verdict):
    fill(conn)
    bad = date(2026, 3, 19)
    conn.execute("DELETE FROM diary_entries WHERE date = ?", (bad.isoformat(),))
    conn.execute("DELETE FROM diary_days WHERE date = ?", (bad.isoformat(),))
    add_day(conn, bad, 900, **kwargs)
    w = dash.window(conn, 14, TODAY, NOW)
    assert w["flagged"] == [{"date": "2026-03-19", "kcal": 900, "entry_count": kwargs.get("entries", 12),
                             "reasons": [reason], "verdict": verdict, "in_disruption": False}]
    it = w["intake"]
    assert (it["avg_kcal"], it["days"], it["flagged_excluded"]) == (1700, 13, 1)
    assert it["avg_kcal_with_flagged"] == round((13 * 1700 + 900) / 14) and it["days_with_flagged"] == 14


def test_disruption_excludes_days_from_fits_and_intake(conn):
    fill(conn)
    base = dash.window(conn, 14, TODAY, NOW)["trend"]
    for d in ("2026-03-28", "2026-03-29", "2026-03-30"):
        conn.execute("UPDATE weights SET weight_lb = weight_lb + 6 WHERE date = ?", (d,))
    dash.add_disruption(conn, "2026-03-28", "2026-04-02", "Holiday")
    w = dash.window(conn, 14, TODAY, NOW)
    assert w["trend"]["n"] == 11 and w["trend"]["last_index"] == 10
    assert w["trend"]["ols"]["slope_per_week"] == pytest.approx(base["ols"]["slope_per_week"], abs=0.5)
    assert [d["in_fit"] for d in w["days"][-3:]] == [False] * 3 and w["days"][-1]["disruption"] == "Holiday"
    assert w["intake"]["days"] == 11 and w["intake"]["disrupted_excluded"] == 3
    assert w["disruptions"][0]["overlaps_window"] and w["coverage"]["disrupted"] == 3


def test_window_inside_disruption_suppresses_all_fits(conn):
    fill(conn)
    dash.add_disruption(conn, "2026-03-01", "2026-04-05", "Away")
    w = dash.window(conn, 14, TODAY, NOW)
    assert w["trend"] is None and w["maintenance"] is None and w["intake"]["avg_kcal"] is None
    assert w["trend_unavailable"]["reason"] == "all_disrupted" and w["coverage"]["weighed"] == 14


def test_stale_and_failed_sync_are_reported(conn):
    fill(conn)
    run = db.start_run(conn, "nightly", (NOW - timedelta(hours=1)).isoformat())
    db.finish_run(conn, run, False, error_kind="auth_expired", error="x")
    s = dash.window(conn, 14, TODAY, NOW)["sync"]
    assert s["last_attempt_failed"] and s["last_error_kind"] == "auth_expired" and not s["stale"]
    s = dash.window(conn, 14, TODAY, NOW + timedelta(hours=40))["sync"]
    assert s["stale"] and s["age_hours"] == 45.0


def test_empty_database_and_bad_window(conn):
    w = dash.window(conn, 30, TODAY, NOW)
    assert w["trend"] is None and w["mean7"]["mean_lb"] is None and w["sync"]["stale"]
    assert all(d["diary"] == "not_synced" for d in w["days"]) and len(w["days"]) == 30
    with pytest.raises(QueryError):
        dash.window(conn, 15, TODAY, NOW)


def test_disruption_crud_and_seed(conn):
    with pytest.raises(QueryError):
        dash.add_disruption(conn, "2026-03-05", "2026-03-01", "x")
    with pytest.raises(QueryError):
        dash.add_disruption(conn, "2026-03-01", "2026-03-05", "   ")
    seed = dash.parse_seed("2026-12-23..2027-01-02 Christmas break; ")
    assert seed == [("2026-12-23", "2027-01-02", "Christmas break")]
    assert dash.seed_disruptions(conn, seed) == 1
    only = dash.list_disruptions(conn)[0]
    assert (only["from"], only["to"], only["label"]) == ("2026-12-23", "2027-01-02", "Christmas break")
    assert dash.remove_disruption(conn, only["id"]) and not dash.remove_disruption(conn, only["id"])
    assert dash.seed_disruptions(conn, seed) == 0 and dash.list_disruptions(conn) == []  # a restart doesn't undo a removal
    with pytest.raises(ValueError):
        dash.parse_seed("2026-12-23 Christmas")


# -- routes ------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, monkeypatch):
    path = tmp_path / "mfp.db"
    conn = db.connect(path)
    fill(conn)
    conn.close()
    monkeypatch.setattr(server.App, "local_today", lambda self: TODAY)
    settings = Settings(username="someone", db_path=path, tz=ZoneInfo("UTC"),
                        disruption_seed="2026-03-29..2026-03-30 Seeded")
    with TestClient(build_asgi(settings, TOKEN, ["testserver"], admin_token=ADMIN)) as c:
        yield c


def sign_in(c):
    r = c.post("/admin/dash/login", data={"admin_token": ADMIN}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/dash"
    return r


def test_dash_requires_sign_in(web):
    r = web.get("/admin/dash")
    assert r.status_code == 200 and "Admin token" in r.text and "Coverage" not in r.text
    assert web.get("/admin/dash/data").status_code == 401
    assert web.post("/admin/dash/disruptions", json={"action": "add"}).status_code == 401
    assert web.get("/admin/dash/other").status_code == 401  # still behind the MCP secret


def test_dash_rejects_wrong_token_and_locks(web):
    for _ in range(5):
        assert web.post("/admin/dash/login", data={"admin_token": TOKEN}).status_code == 403  # MCP token isn't enough
    assert web.post("/admin/dash/login", data={"admin_token": ADMIN}).status_code == 429
    assert web.get("/admin/dash/data").status_code == 401


def test_dash_session_cookie_and_page(web):
    r = sign_in(web)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/admin/dash" in cookie
    page = web.get("/admin/dash")
    assert "Weight &amp; intake" in page.text and "Flagged days" in page.text and ADMIN not in page.text
    nonce = page.headers["content-security-policy"].split("'nonce-")[1].split("'")[0]
    assert f'<script nonce="{nonce}">' in page.text and "default-src 'none'" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-store"
    web.post("/admin/dash/logout")
    assert web.get("/admin/dash/data").status_code == 401


def test_dash_data_and_disruption_api(web):
    sign_in(web)
    data = web.get("/admin/dash/data?days=14").json()
    assert data["window"]["to"] == "2026-03-30" and len(data["days"]) == 14
    assert [d["label"] for d in data["disruptions"]] == ["Seeded"] and data["trend"]["n"] == 12
    assert web.get("/admin/dash/data?days=7").status_code == 400
    assert web.get("/admin/dash/data?days=abc").status_code == 400
    r = web.post("/admin/dash/disruptions", json={"action": "add", "from": "2026-03-17", "to": "2026-03-18", "label": "Ill"})
    assert r.status_code == 200 and r.json()["ok"]
    assert web.get("/admin/dash/data?days=14").json()["trend"]["n"] == 10
    assert web.post("/admin/dash/disruptions", json={"action": "remove", "id": r.json()["id"]}).json()["removed"]
    assert web.post("/admin/dash/disruptions", json={"action": "add", "from": "x", "to": "y", "label": "z"}).status_code == 400
    assert web.post("/admin/dash/disruptions", data={"action": "remove", "id": "1"}).status_code == 415
    cross = web.post("/admin/dash/disruptions", json={"action": "remove", "id": 1}, headers={"origin": "https://evil.example"})
    assert cross.status_code == 401


def test_session_values():
    v = make_session(ADMIN, now=1000)
    assert valid_session(ADMIN, v, now=1000 + server.DASH_SESSION_TTL - 1)
    assert not valid_session(ADMIN, v, now=1000 + server.DASH_SESSION_TTL + 1)  # expired
    assert not valid_session("b" * 40, v, now=1000)                              # token rotated
    exp, sig = v.split(".")
    assert not valid_session(ADMIN, f"{int(exp) + 1}.{sig}", now=1000)           # expiry tampered
    assert not valid_session(ADMIN, "", now=1000) and not valid_session(None, v, now=1000)


def test_dash_disabled_without_admin_token_and_bad_seed(tmp_path):
    s = Settings(username="x", db_path=tmp_path / "x.db", tz=ZoneInfo("UTC"))
    with TestClient(build_asgi(s, TOKEN, ["testserver"])) as c:
        assert c.get("/admin/dash").status_code == 404
        assert c.get("/admin/dash/data").status_code == 401
    bad = Settings(username="x", db_path=tmp_path / "y.db", tz=ZoneInfo("UTC"), disruption_seed="nonsense")
    with pytest.raises(ConfigError):
        build_asgi(bad, TOKEN, ["testserver"], admin_token=ADMIN)
