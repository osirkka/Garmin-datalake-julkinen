import datetime as dt
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import sync  # noqa: E402
from garmin_api import GarminError, _find_token  # noqa: E402
from test_transform import make_fit, zipped  # noqa: E402


class FakeGarmin:
    def __init__(self, acts, fit=None, fail_day=None):
        self.acts, self.fit, self.fail_day, self.calls = acts, fit, fail_day, 0

    def user_summary(self, iso):
        if iso == self.fail_day:
            raise GarminError(500, "palvelinvirhe")
        return {"totalSteps": 1000, "restingHeartRate": 45}

    def heart_rates(self, iso):
        return {"heartRateValues": [[1797033600000, 60]]}

    def hrv(self, iso):
        return None

    def sleep(self, iso):
        return None

    def body_battery(self, iso):
        return []

    def activities(self, start=0, limit=50, start_date=None, end_date=None):
        return self.acts[start:start + limit]

    def activity_fit(self, aid):
        if isinstance(self.fit, int):
            raise GarminError(self.fit, "virhe")
        return self.fit


def act(aid, day, sport="running"):
    return {"activityId": aid, "activityType": {"typeKey": sport}, "startTimeLocal": f"{day} 17:00:00",
            "startTimeGMT": f"{day} 15:00:00"}


def test_fetch_days_skips_failed_day_but_continues():
    g = FakeGarmin([], fail_day="2026-12-11")
    out = sync.fetch_days(g, [dt.date(2026, 12, 10), dt.date(2026, 12, 11), dt.date(2026, 12, 12)])
    assert [r["calendar_date"] for r in out["daily"]] == ["2026-12-10", "2026-12-12"]
    assert len(out["hr"]) == 2 and out["failed"] == [dt.date(2026, 12, 11)]


def collect():
    batches = []
    return batches, batches.append


def test_fetch_activities_filters_known_and_window_and_survives_missing_fit():
    acts = [act(3, "2026-12-12"), act(2, "2026-12-11"), act(1, "2026-12-01")]
    batches, flush = collect()
    kinds, skipped = sync.fetch_activities(FakeGarmin(acts, fit=404), dt.date(2026, 12, 10),
                                           dt.date(2026, 12, 12), {2}, flush)
    rows = [r for b in batches for r in b]
    assert [r["garmin_activity_id"] for r in rows] == [3] and rows[0]["laps"] == [] and skipped == 0
    assert kinds == {"running"}


def test_transient_fit_error_skips_activity_for_next_run():
    batches, flush = collect()
    known = set()
    kinds, skipped = sync.fetch_activities(FakeGarmin([act(5, "2026-12-12")], fit=503), dt.date(2026, 12, 12),
                                           dt.date(2026, 12, 12), known, flush)
    assert batches == [] and skipped == 1 and 5 not in known


def test_fetch_activities_with_fit_paging_and_batches():
    acts = [act(1000 + i, "2026-12-12") for i in range(55)]                  # yli yhden sivun (50)
    batches, flush = collect()
    sync.fetch_activities(FakeGarmin(acts, fit=zipped(make_fit())), dt.date(2026, 12, 12),
                          dt.date(2026, 12, 12), set(), flush)
    assert [len(b) for b in batches] == [5] * 11                               # tallennus 5 kerrallaan
    assert sum(len(lp["trackpoints"]) for lp in batches[0][0]["laps"]) == 20


def test_token_parsing_variants():
    tok = "a" * 40
    assert _find_token(tok.encode()) == tok
    assert _find_token(f'"{tok}"'.encode()) == tok
    assert _find_token(f'{{"access_token": "{tok}", "token_type": "Bearer"}}'.encode()) == tok
    assert _find_token(b'{"error": "x"}') is None


def test_sql_files_use_placeholders_only():
    sql_dir = os.path.join(ROOT, "sql")
    for f in os.listdir(sql_dir):
        s = open(os.path.join(sql_dir, f), encoding="utf-8").read()
        refs = re.findall(r"`([^`]+)`", s)
        assert refs and all(r.startswith("{project}.{raw}.") or r.startswith("{project}.{processed}.")
                            for r in refs), f
